"""Low-battery alerts with per-device cooldown and hysteresis re-arm."""
from __future__ import annotations

from .config import DEVICE_THRESHOLD_RANGE
from .i18n import tr
from .models import visibility_key

REARM_MARGIN = 5
STEPS = (10, 5)                  # extra notices while discharging (only those below the effective threshold)
UNPLUG_RESET_S = 120             # not charging for this long ends a charge session (a flapping flag does not)
MUTE_HOUR_S = 3600
FULL_PCT = 100                   # at this level: charged
STOP_FULL_PCT = 99               # stopped charging at/above this: charged
NEAR_FULL_PCT = 95               # a reading below this ends the previous charge session
FULL_KEEP_S = 12 * 3600          # keep the full-charge state this long after the device was last listed
KEEP_STATE_S = 24 * 3600         # keep per-device state this long after it was last seen


def threshold_for(cfg, dev) -> int:
    """Effective low-battery threshold of a device: its own (config device_thresholds) or the global one.
    Used by the alerts, the pills, the panel and the tray icon so they all agree on what "low" means."""
    glob = 20
    try:
        glob = int(cfg.get("low_threshold"))
        own = cfg.get("device_thresholds")
        if isinstance(own, dict):
            v = own.get(visibility_key(dev.id))
            lo, hi = DEVICE_THRESHOLD_RANGE
            if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi:
                return v
    except Exception:  # noqa: BLE001 - a broken config must not break the colours
        pass
    return glob


def _mutes(cfg) -> dict:
    try:
        v = cfg.get("alert_mutes")
    except Exception:  # noqa: BLE001
        return {}
    return v if isinstance(v, dict) else {}


def muted_keys(cfg, now: float) -> set[str]:
    """Visibility keys whose low / step notices are muted right now."""
    out = set()
    for k, m in _mutes(cfg).items():
        until = m.get("until") if isinstance(m, dict) else None
        if isinstance(m, dict) and (until is None or now < until):
            out.add(k)
    return out


def set_mute(cfg, key: str, mode: str, now: float) -> None:
    """mode: "charged" (until the device is seen charging) | "hour" (one hour) | "off" (unmute)."""
    mutes = dict(_mutes(cfg))
    if mode == "charged":
        mutes[key] = {"until": None, "until_charged": True}
    elif mode == "hour":
        mutes[key] = {"until": float(now) + MUTE_HOUR_S, "until_charged": False}
    else:
        mutes.pop(key, None)
    cfg.set("alert_mutes", mutes)


class AlertManager:
    def __init__(self, config):
        self._config = config
        # low-battery state: device id -> {step: time of its last notice}; step is "low" or one of STEPS
        self._last_notified: dict[str, dict] = {}
        self._last_seen: dict[str, float] = {}
        # full-charge state per device id (see _check_full)
        self._full: dict[str, dict] = {}
        # unplug-reminder state per device id (see _check_unplug), independent of the full-charge one
        self._unplug: dict[str, dict] = {}

    def _check_full(self, devices, enabled: bool, now: float) -> list[tuple[str, str]]:
        """One notice per charge session.

        A device is armed when seen charging below 100 % (unless it already got its notice) and fires when
        it reaches 100 %, or stops charging at >= 99 %. After the notice it stays quiet until a real
        discharge below 95 %; that state survives disconnections (FULL_KEEP_S). State always advances, so
        re-enabling a switch never replays an old charge.
        """
        out: list[tuple[str, str]] = []
        for d in devices:
            st = self._full.get(d.id)
            if st is None:
                st = self._full[d.id] = {"armed": False, "notified": False, "was": False, "seen": now}
            st["seen"] = now
            if not d.connected or d.battery is None:
                st["was"] = False                   # a reconnection is not a "stopped charging" edge
                continue
            if getattr(d, "stale", False) or getattr(d, "idle", False):
                continue
            b, charging = d.battery, bool(d.charging)
            if b < NEAR_FULL_PCT:
                st["notified"] = False
            if charging and b < FULL_PCT and not st["notified"]:
                st["armed"] = True
            done = b >= FULL_PCT or (st["was"] and not charging and b >= STOP_FULL_PCT)
            if st["armed"] and done:
                st["armed"] = False
                st["notified"] = True
                if enabled:
                    out.append((tr("full_title"), tr("full_body", name=d.name, pct=b)))
            elif b >= FULL_PCT:
                st["notified"] = True               # already full (e.g. at startup): nothing to announce
            st["was"] = charging
        for k in [k for k, v in self._full.items() if now - v["seen"] > FULL_KEEP_S]:
            del self._full[k]
        return out

    def _opt(self, key: str, default):
        try:
            return self._config.get(key)
        except Exception:  # noqa: BLE001 - a config without the newer keys keeps the defaults
            return default

    def _update_mutes(self, devices, now: float) -> set[str]:
        """Drop the mutes that ended (time passed, or the device was seen charging); return the active keys."""
        mutes = _mutes(self._config)
        if not mutes:
            return set()
        charging = {visibility_key(d.id) for d in devices
                    if d.connected and d.charging and d.battery is not None and not getattr(d, "stale", False)}
        keep = {}
        for k, m in mutes.items():
            until = m.get("until")
            if (until is not None and now >= until) or (m.get("until_charged") and k in charging):
                continue
            keep[k] = m
        if len(keep) != len(mutes):
            try:
                self._config.set("alert_mutes", keep)
            except ValueError:
                pass
        return set(keep)

    def check(self, devices, now: float) -> list[tuple[str, str]]:
        devices = list(devices)
        muted = self._update_mutes(devices, now)
        enabled = bool(self._config.get("notifications_enabled"))
        full = self._check_full(devices, enabled and bool(self._config.get("full_charge_alert")), now)
        unplug = self._check_unplug(devices, enabled, now)
        if not enabled:
            return []
        return full + self._check_low(devices, now, muted) + unplug

    def _check_unplug(self, devices, enabled: bool, now: float) -> list[tuple[str, str]]:
        """One "unplug now" notice per charge session: charging and at/above the chosen level. A session ends
        when the device has not been charging for UNPLUG_RESET_S."""
        pct = self._opt("unplug_reminder_pct", 0)
        out: list[tuple[str, str]] = []
        for d in devices:
            st = self._unplug.get(d.id)
            if st is None:
                st = self._unplug[d.id] = {"notified": False, "off_since": None, "seen": now}
            st["seen"] = now
            if not d.connected or d.battery is None or getattr(d, "stale", False) or getattr(d, "idle", False):
                continue
            if not d.charging:
                if st["off_since"] is None:
                    st["off_since"] = now
                elif now - st["off_since"] >= UNPLUG_RESET_S:
                    st["notified"] = False
                continue
            st["off_since"] = None
            if enabled and pct and d.battery >= pct and not st["notified"]:
                st["notified"] = True
                out.append((tr("al_unplug_title"), tr("al_unplug_body", name=d.name, pct=d.battery)))
        for k in [k for k, v in self._unplug.items() if now - v["seen"] > FULL_KEEP_S]:
            del self._unplug[k]
        return out

    def _steps_for(self, threshold: int) -> list:
        """Notice levels of a device, highest first: ("low", threshold) then the extra steps below it."""
        steps = [("low", threshold)]
        if self._opt("stepped_alerts", True):
            steps += [(s, s) for s in STEPS if s < threshold]
        return steps

    def _check_low(self, devices, now: float, muted=frozenset()) -> list[tuple[str, str]]:
        cooldown = self._config.get("notification_cooldown_min") * 60
        out: list[tuple[str, str]] = []
        devices = [d for d in devices if not getattr(d, "stale", False)]   # last known != reading
        seen = self._last_seen
        for d in devices:
            seen[d.id] = now
        for stale in [k for k in self._last_notified if now - seen.get(k, now) > KEEP_STATE_S]:
            del self._last_notified[stale]
            seen.pop(stale, None)
        for k in [k for k in seen if k not in self._last_notified and now - seen[k] > KEEP_STATE_S]:
            del seen[k]
        for d in devices:
            if d.battery is None or not d.connected:
                continue
            b = d.battery
            if b > threshold_for(self._config, d) + REARM_MARGIN:
                self._last_notified.pop(d.id, None)     # climbed well above the threshold: every step re-arms
                continue
            fired = self._last_notified.get(d.id)
            if d.charging or visibility_key(d.id) in muted:
                continue
            due = [(name, lvl) for name, lvl in self._steps_for(threshold_for(self._config, d)) if b <= lvl]
            if not due:
                continue
            if getattr(d, "idle", False) and fired:
                continue                    # asleep: never re-notify, whatever the cooldown
            fired = self._last_notified.setdefault(d.id, {})
            new = [name for name, _ in due if name not in fired]
            repeat = (not new and "low" in fired and now - fired["low"] >= cooldown)
            if not new and not repeat:
                continue
            for name in new:
                fired[name] = now
            if repeat:
                fired["low"] = now
            title = tr("al_step_title") if any(n != "low" for n in new) else tr("low_title")
            out.append((title, tr("low_body", name=d.name, level=b)))
        return out

