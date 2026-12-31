"""JSON settings stored in %APPDATA%\\TaskbarBatteryWidget\\config.json (missing => defaults).

An invalid file is copied to ``config.json.bad`` before the defaults replace it. A file that exists but cannot
be read is never overwritten: saving first reads it again and re-applies what changed in this session.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from .custom_icons import safe_name as _safe_icon_name
from .i18n import LANGUAGES as _i18n_languages
from .models import KINDS, is_visibility_key, visibility_key
from .naming import sanitize_name

log = logging.getLogger(__name__)

READ_ATTEMPTS = 3               # a locked file (antivirus, sync tool) is usually free again right away
READ_RETRY_S = 0.1

DEFAULTS = {
    "low_threshold": 20,
    "notifications_enabled": True,
    "notification_cooldown_min": 60,
    "full_charge_alert": True,      # notify once when a device finishes charging
    "device_thresholds": {},        # visibility key -> own low-battery threshold, 5-50 (see alerts.threshold_for)
    "stepped_alerts": True,         # extra notices at 10 % and 5 % while discharging
    "alert_mutes": {},              # visibility key -> {"until": ts | None, "until_charged": bool}
    "unplug_reminder_pct": 0,       # 0 = off, else one of UNPLUG_REMINDER_CHOICES: "unplug now" notice
    "show_disconnected": False,
    "show_when_empty": False,
    "start_with_windows": False,
    "wireless_enabled": True,
    "dualsense_bt_extended": True,  # one-off feature read for DualSense/DS4 BT battery (switches input mode)
    "beta_readers": False,          # opt-in: readers for the least certain protocols (see README)
    "razer_dongle_wake": False,     # opt-in: send Razer's own volatile activation frame (see reader-contract)
    "bluetooth_enabled": True,      # False: no Bluetooth scan at all
    "detail_log_enabled": False,    # per-device detailed CSV log (global switch)
    "detail_log_devices": [],       # visibility keys of the devices being logged
    "idle_grace_min": 30,           # minutes a silent (asleep) 2.4 GHz device stays listed
    "color_mode": "levels",         # "levels" | "mono"
    "color_palette": "classic",     # one of PALETTES ("mono" mirrors color_mode == "mono")
    "custom_colors": {"high": "#6EDC78", "medium": "#F5C842", "low": "#FF9999"},
    "icon_style": "outline",        # one of ICON_STYLES
    "device_aliases": {},           # visibility key -> user-chosen display name (see aliases.py)
    "custom_icons_kind": {},        # device kind -> imported image file name (see custom_icons.py)
    "custom_icons_device": {},      # visibility key -> imported image file name
    "animations": "system",         # "always" | "system" (follow Windows) | "off": animated icons and the pulses
    "app_theme": "auto",            # "auto" (follow Windows) | "light" | "dark": look of the panel and the app windows
    "stack_devices": False,         # floating at a corner: one device per row, in a column
    "pill_style": "transparent",   # "classic" | "soft" | "transparent" | "compact": look of the taskbar pills
    "pill_font_weight": "semibold", # one of PILL_FONT_WEIGHTS: weight of the pill text
    "pill_percent_sign": True,      # "80%" (True) or "80" (False)
    "pill_show_names": False,       # put the (short) device name before the level
    "pill_show_bar": True,          # thin charge bar under the level
    "pill_color_text": True,        # level colour on the text (False: neutral text, colour stays on bar / icon)
    "pill_separators": True,        # dividers between the pills of the "transparent" style
    "hidden_devices": [],           # visibility keys (models.visibility_key) hidden from the UI
    "forgotten_devices": [],        # visibility keys forgotten while disconnected: not listed until they connect
    "device_order": [],             # visibility keys in the order chosen by the user ([] = monitor order)
    "update_check_auto": False,     # opt-in: look for a new release at most once a day
    "update_last_check": 0,         # unix timestamp of the last automatic check (0 = never)
    "placement_mode": "taskbar",    # "taskbar" | "floating"
    "taskbar_anchor": "right",      # "right" | "left": side of the taskbar used in taskbar mode
    "placement_monitor": "primary", # "primary" or a monitor key (models-style key, see MONITOR_KEY_RE)
    "floating_positions": {},       # monitor key ("primary" or key) -> {"anchor", "dx", "dy"}
    "show_in_fullscreen": False,    # keep the widget visible over fullscreen windows
    "attach_to_taskbar": False,     # experimental: draw the pills inside the taskbar (slides with auto-hide)
    "fullscreen_placement": "same", # "same" | "floating" | one of FLOATING_ANCHORS: spot used over a fullscreen app
    "fullscreen_floating_positions": {},    # like floating_positions, used when fullscreen_placement is "floating"
    "panel_size": "normal",         # one of PANEL_SIZES: height of the device panel (share of the screen)
    "ui_scale": 100,                # one of UI_SCALES (percent): fonts, rows, buttons and pills
    "language": "auto",             # one of LANGUAGES: "auto" follows the system language
    "last_seen_version": "",        # "X.Y.Z" of the last version whose news were handled ("" = never)
    "tutorial_seen": False,         # the first-run tutorial was shown (finished or skipped)
    "razer_wake_hint_shown": False, # the one-time "Razer dongle not answering" notice was shown
    "overlay_hotkey_enabled": True,  # global hotkey that shows the battery overlay (see hotkey.py / overlay.py)
    "overlay_hotkey": "Ctrl+Alt+B", # one of OVERLAY_HOTKEYS
    "overlay_seconds": 5,           # one of OVERLAY_SECONDS: how long the overlay stays up
    "overlay_corner": "top-left",   # one of OVERLAY_CORNERS: corner of the monitor under the cursor
    "status_json_enabled": False,   # opt-in: write status.json for other programs (see integrations.py)
    "local_api_enabled": False,     # opt-in: local HTTP API on 127.0.0.1 only
    "local_api_port": 47210,        # TCP port of the local API (LOCAL_API_PORT_MIN..LOCAL_API_PORT_MAX)
}

LOCAL_API_PORT_MIN, LOCAL_API_PORT_MAX = 1024, 65535
MAX_HIDDEN = 200
MAX_ALIASES = 200
MAX_CUSTOM_ICONS = 200
MAX_ALIAS_LEN = 48
MAX_DETAIL_DEVICES = 50
DEVICE_THRESHOLD_RANGE = (5, 50)     # per-device low-battery threshold, percent
UNPLUG_REMINDER_CHOICES = (0, 80, 85, 90)   # 0 = off
MAX_TIMESTAMP = 4_102_444_800       # year 2100
COLOR_MODES = ("levels", "mono")
COLOR_PALETTES = ("classic", "colorblind", "pastel", "high_contrast", "mono", "custom")
ICON_STYLES = ("outline", "filled", "simple", "retro", "battery", "none")
CUSTOM_COLOR_KEYS = ("high", "medium", "low")
HEX_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}")
PANEL_SIZES = ("compact", "normal", "large")
ANIMATION_MODES = ("always", "system", "off")
APP_THEMES = ("auto", "light", "dark")
PILL_STYLES = ("classic", "soft", "transparent", "compact")
PILL_FONT_WEIGHTS = ("regular", "semibold", "bold")
PANEL_SIZE_FRACTION = {"compact": 0.40, "normal": 0.50, "large": 0.65}   # of the screen's available height
UI_SCALES = (90, 100, 115, 130)
LANGUAGES = ("auto",) + tuple(_i18n_languages)   # "auto" + every language registered in i18n.LANGUAGES
PLACEMENT_MODES = ("taskbar", "floating")
TASKBAR_ANCHORS = ("right", "left")
FLOATING_ANCHORS = ("top-left", "top-center", "top-right", "middle-left", "middle-right",
                    "bottom-left", "bottom-center", "bottom-right")
FULLSCREEN_PLACEMENTS = ("same", "floating") + FLOATING_ANCHORS
OVERLAY_HOTKEYS = ("Ctrl+Alt+B", "Ctrl+Shift+B", "Ctrl+Alt+F12", "Ctrl+Shift+Alt+B")
OVERLAY_SECONDS = (3, 5, 10)
OVERLAY_CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
MAX_FLOATING = 16                   # entries in floating_positions
MAX_OFFSET = 10000                  # |dx| and |dy| are clamped to this
MONITOR_KEY_RE = re.compile(r"[0-9a-f#]{1,40}")
VERSION_RE = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")


LEGACY_DIR = "BtBatteryBar"  # settings folder of the previous app name (migration only)


def _appdata() -> str:
    return os.environ.get("APPDATA") or str(Path.home())


def default_path() -> Path:
    return Path(_appdata()) / "TaskbarBatteryWidget" / "config.json"


def migrate_legacy_config(new_path: Path, legacy_path: Path | None = None) -> bool:
    """Copy the old-name config over if the new one is missing (the old file is kept)."""
    legacy = legacy_path or Path(_appdata()) / LEGACY_DIR / "config.json"
    try:
        if new_path.exists() or not legacy.is_file():
            return False
        new_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(legacy, new_path)
        return True
    except OSError:
        return False


def _valid_monitor_key(value) -> bool:
    return isinstance(value, str) and (value == "primary" or MONITOR_KEY_RE.fullmatch(value) is not None)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _floating_entry(mon_key, pos):
    """Return a clean {"anchor", "dx", "dy"} (offsets clamped) or None if the entry is malformed."""
    if not _valid_monitor_key(mon_key) or not isinstance(pos, dict):
        return None
    anchor, dx, dy = pos.get("anchor"), pos.get("dx"), pos.get("dy")
    if anchor not in FLOATING_ANCHORS or not _is_int(dx) or not _is_int(dy):
        return None
    return {"anchor": anchor,
            "dx": max(-MAX_OFFSET, min(MAX_OFFSET, dx)),
            "dy": max(-MAX_OFFSET, min(MAX_OFFSET, dy))}


def _clean_floating(value) -> dict:
    """Keep the well-formed entries (first MAX_FLOATING of them); malformed ones are dropped."""
    out = {}
    for mon_key, pos in value.items():
        entry = _floating_entry(mon_key, pos)
        if entry is not None and len(out) < MAX_FLOATING:
            out[mon_key] = entry
    return out


def _copy(value):
    return copy.deepcopy(value) if isinstance(value, (list, dict)) else value


def _valid(key, value) -> bool:
    if key not in DEFAULTS:
        return False
    default = DEFAULTS[key]
    if key == "color_mode":
        return isinstance(value, str) and value in COLOR_MODES
    if key == "color_palette":
        return isinstance(value, str) and value in COLOR_PALETTES
    if key == "icon_style":
        return isinstance(value, str) and value in ICON_STYLES
    if key == "custom_colors":
        return (isinstance(value, dict) and set(value) == set(CUSTOM_COLOR_KEYS)
                and all(isinstance(v, str) and HEX_COLOR_RE.fullmatch(v) for v in value.values()))
    if key == "panel_size":
        return isinstance(value, str) and value in PANEL_SIZES
    if key == "animations":
        return isinstance(value, str) and value in ANIMATION_MODES
    if key == "app_theme":
        return isinstance(value, str) and value in APP_THEMES
    if key == "pill_style":
        return isinstance(value, str) and value in PILL_STYLES
    if key == "pill_font_weight":
        return isinstance(value, str) and value in PILL_FONT_WEIGHTS
    if key == "language":
        return isinstance(value, str) and value in LANGUAGES
    if key == "last_seen_version":
        return isinstance(value, str) and (value == "" or VERSION_RE.fullmatch(value) is not None)
    if key == "ui_scale":
        return _is_int(value) and value in UI_SCALES
    if key == "placement_mode":
        return isinstance(value, str) and value in PLACEMENT_MODES
    if key == "taskbar_anchor":
        return isinstance(value, str) and value in TASKBAR_ANCHORS
    if key == "placement_monitor":
        return _valid_monitor_key(value)
    if key == "fullscreen_placement":
        return isinstance(value, str) and value in FULLSCREEN_PLACEMENTS
    if key in ("floating_positions", "fullscreen_floating_positions"):
        return (isinstance(value, dict) and len(value) <= MAX_FLOATING
                and all(_floating_entry(k, v) is not None for k, v in value.items()))
    if key == "overlay_hotkey":
        return isinstance(value, str) and value in OVERLAY_HOTKEYS
    if key == "overlay_corner":
        return isinstance(value, str) and value in OVERLAY_CORNERS
    if key == "overlay_seconds":
        return _is_int(value) and value in OVERLAY_SECONDS
    if key == "device_aliases":
        return (isinstance(value, dict) and len(value) <= MAX_ALIASES
                and all(is_visibility_key(k) and isinstance(v, str) and 0 < len(v) <= MAX_ALIAS_LEN
                        and v == sanitize_name(v, MAX_ALIAS_LEN) for k, v in value.items()))
    if key == "device_thresholds":
        return (isinstance(value, dict) and len(value) <= MAX_ALIASES
                and all(is_visibility_key(k) and _valid_threshold(v) for k, v in value.items()))
    if key == "alert_mutes":
        return (isinstance(value, dict) and len(value) <= MAX_ALIASES
                and all(is_visibility_key(k) and _mute_entry(v) is not None for k, v in value.items()))
    if key in ("custom_icons_kind", "custom_icons_device"):
        ok_key = (lambda k: k in KINDS) if key == "custom_icons_kind" else is_visibility_key
        return (isinstance(value, dict) and len(value) <= MAX_CUSTOM_ICONS
                and all(isinstance(k, str) and ok_key(k) and _safe_icon_name(v) for k, v in value.items()))
    if key in ("hidden_devices", "detail_log_devices", "device_order", "forgotten_devices"):
        limit = MAX_DETAIL_DEVICES if key == "detail_log_devices" else MAX_HIDDEN
        return (isinstance(value, list) and len(value) <= limit
                and all(isinstance(v, str) and 0 < len(v) <= 200 for v in value))
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    if key == "low_threshold":
        return 1 <= value <= 100
    if key == "local_api_port":
        return LOCAL_API_PORT_MIN <= value <= LOCAL_API_PORT_MAX
    if key == "unplug_reminder_pct":
        return value in UNPLUG_REMINDER_CHOICES
    if key == "idle_grace_min":
        return 1 <= value <= 1440
    if key == "update_last_check":
        return 0 <= value <= MAX_TIMESTAMP
    if key == "notification_cooldown_min":
        return value >= 1
    return value >= 0


def _valid_threshold(v) -> bool:
    lo, hi = DEVICE_THRESHOLD_RANGE
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _mute_entry(v):
    """Normalised alert_mutes entry, or None when malformed."""
    if not isinstance(v, dict):
        return None
    until, charged = v.get("until"), v.get("until_charged")
    if not isinstance(charged, bool):
        return None
    if until is not None and (isinstance(until, bool) or not isinstance(until, (int, float))
                              or not 0 <= until <= MAX_TIMESTAMP):
        return None
    if until is None and not charged:
        return None                         # a mute that never ends and never clears: meaningless
    return {"until": None if until is None else float(until), "until_charged": charged}


def clean_device_thresholds(value) -> dict:
    """Copy of device_thresholds with the bad keys / values dropped (they fall back to the global one)."""
    if not isinstance(value, dict):
        return {}
    out: dict = {}
    for k, v in value.items():
        if len(out) >= MAX_ALIASES:
            break
        if is_visibility_key(k) and _valid_threshold(v):
            out[k] = v
    return out


def clean_alert_mutes(value) -> dict:
    """Copy of alert_mutes with the malformed entries dropped."""
    if not isinstance(value, dict):
        return {}
    out: dict = {}
    for k, v in value.items():
        if len(out) >= MAX_ALIASES:
            break
        entry = _mute_entry(v) if is_visibility_key(k) else None
        if entry is not None:
            out[k] = entry
    return out


def clean_aliases(value) -> dict:
    """Sanitised copy of a device_aliases value: bad keys/values dropped, names cleaned (no control
    or markup characters, at most MAX_ALIAS_LEN chars), at most MAX_ALIASES entries kept."""
    if not isinstance(value, dict):
        return {}
    out: dict = {}
    for k, v in value.items():
        if len(out) >= MAX_ALIASES:
            break
        if not is_visibility_key(k) or not isinstance(v, str):
            continue
        alias = sanitize_name(v, MAX_ALIAS_LEN)
        if alias:
            out[k] = alias
    return out


def clean_custom_icons(value, by_kind: bool) -> dict:
    """Sanitised copy of custom_icons_kind / custom_icons_device: bad keys/file names dropped."""
    if not isinstance(value, dict):
        return {}
    out: dict = {}
    for k, v in value.items():
        if len(out) >= MAX_CUSTOM_ICONS:
            break
        if not isinstance(k, str) or not (k in KINDS if by_kind else is_visibility_key(k)):
            continue
        if _safe_icon_name(v):
            out[k] = v
    return out


class Config:
    def __init__(self, path=None):
        if path:
            self.path = Path(path)
        else:
            self.path = default_path()
            migrate_legacy_config(self.path)
        self.is_new = False             # True: no settings file yet, first run of the app
        self.unreadable = False         # True: the file exists but could not be read: do not overwrite it
        self._save_failed = False
        self._changed: set[str] = set()
        self._data = {k: _copy(v) for k, v in DEFAULTS.items()}
        self._load()

    def _read(self) -> dict | None:
        """Stored settings: None when there is no file, {} when it is invalid (and has been backed up).
        Raises OSError when it cannot be read, or the invalid file cannot be backed up."""
        for attempt in range(1, READ_ATTEMPTS + 1):
            try:
                data = self.path.read_bytes()
                break
            except (FileNotFoundError, NotADirectoryError):
                return None
            except OSError:
                if attempt == READ_ATTEMPTS:
                    raise
                time.sleep(READ_RETRY_S)
        try:
            raw = json.loads(data.decode("utf-8-sig"))       # tolerate the BOM some editors add
        except (ValueError, RecursionError):
            raw = None
        if isinstance(raw, dict):
            return raw
        self.path.with_name(self.path.name + ".bad").write_bytes(data)
        log.warning("config.json is not valid: kept a copy as config.json.bad and using the defaults")
        return {}

    def _load(self):
        try:
            raw = self._read()
        except OSError as e:
            self.unreadable = True
            log.warning("could not read config.json (%s): using the defaults without overwriting it",
                        type(e).__name__)
            return
        if raw is None:
            self.is_new = True
            return
        self._apply(raw)

    def _recover(self) -> bool:
        """The file could not be read before: read it now and re-apply what changed in this session."""
        mine = {k: self._data[k] for k in self._changed}
        try:
            raw = self._read()
        except OSError:
            return False
        self.unreadable = False
        self._data = {k: _copy(v) for k, v in DEFAULTS.items()}
        if raw is not None:
            self._apply(raw)
        for key, value in mine.items():
            # a list / dict changed meanwhile was built on the defaults: add its entries to the stored ones
            merged = value
            if isinstance(value, dict):
                merged = {**self._data[key], **value}
            elif isinstance(value, list):
                merged = value + [x for x in self._data[key] if x not in value]
            self._data[key] = merged if _valid(key, merged) else value
        return True

    def _apply(self, raw: dict):
        if isinstance(raw.get("detail_log_devices"), list):
            raw["detail_log_devices"] = raw["detail_log_devices"][:MAX_DETAIL_DEVICES]
        for key in DEFAULTS:
            if key == "device_aliases":
                self._data[key] = clean_aliases(raw.get(key))
            elif key in ("custom_icons_kind", "custom_icons_device"):
                self._data[key] = clean_custom_icons(raw.get(key), key == "custom_icons_kind")
            elif key == "device_thresholds":
                self._data[key] = clean_device_thresholds(raw.get(key))
            elif key == "alert_mutes":
                self._data[key] = clean_alert_mutes(raw.get(key))
            elif key in ("floating_positions", "fullscreen_floating_positions") and isinstance(raw.get(key), dict):
                self._data[key] = _clean_floating(raw[key])    # bad entries dropped, the rest kept
            elif key in raw and _valid(key, raw[key]):
                self._data[key] = raw[key]
        migrated_beta = False
        if not _valid("color_palette", raw.get("color_palette")) and self._data["color_mode"] == "mono":
            self._data["color_palette"] = "mono"        # pre-palette configs
            migrated_beta = True
        if self._data["color_palette"] != "mono" and self._data["color_mode"] == "mono":
            self._data["color_mode"] = "levels"         # keep both keys consistent
        elif self._data["color_palette"] == "mono":
            self._data["color_mode"] = "mono"
        if "beta_readers" not in raw and raw.get("experimental_readers") is True:
            self._data["beta_readers"] = True
            migrated_beta = True
        if "animations" not in raw and isinstance(raw.get("animations_enabled"), bool):
            self._data["animations"] = "system" if raw["animations_enabled"] else "off"
            migrated_beta = True
        if "animations_enabled" in raw:
            migrated_beta = True                # drop the obsolete key from the file
        if "experimental_readers" in raw:
            migrated_beta = True                # drop the obsolete key from the file
        for lkey in ("hidden_devices", "detail_log_devices"):
            items = self._data[lkey]
            if any(not is_visibility_key(v) for v in items):
                # migrate raw device ids (may contain MAC addresses) to hashed keys and scrub the file
                migrated = []
                for v in items:
                    k = v if is_visibility_key(v) else visibility_key(v)
                    if k not in migrated:
                        migrated.append(k)
                self._data[lkey] = migrated
                migrated_beta = True
        if migrated_beta:
            self.save()

    def get(self, key):
        return _copy(self._data.get(key, DEFAULTS.get(key)))

    def set(self, key, value):
        if key not in DEFAULTS:
            raise ValueError(f"unknown config key: {key!r}")
        if key == "detail_log_devices" and isinstance(value, list):
            value = value[:MAX_DETAIL_DEVICES]      # over the limit: truncate instead of raising into the UI
        if key == "device_aliases" and isinstance(value, dict) and len(value) <= MAX_ALIASES:
            value = clean_aliases(value)
        if key == "device_thresholds" and isinstance(value, dict) and len(value) <= MAX_ALIASES:
            value = clean_device_thresholds(value)
        if key == "alert_mutes" and isinstance(value, dict) and len(value) <= MAX_ALIASES:
            value = clean_alert_mutes(value)
        if key in ("custom_icons_kind", "custom_icons_device") and isinstance(value, dict) \
                and len(value) <= MAX_CUSTOM_ICONS:
            value = clean_custom_icons(value, key == "custom_icons_kind")
        if not _valid(key, value):
            if key in ("device_aliases", "custom_icons_kind", "custom_icons_device"):
                raise ValueError(f"invalid value for {key!r}")      # never echo personal data
            raise ValueError(f"invalid value for {key!r}: {value!r}")
        if key in ("floating_positions", "fullscreen_floating_positions"):
            value = _clean_floating(value)              # clamps dx/dy
        self._data[key] = _copy(value)
        self._changed.add(key)
        self.save()

    def save(self):
        if self.unreadable and not self._recover():
            return
        tmp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=self.path.stem + ".", suffix=".tmp",
                                       dir=str(self.path.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(self._data, indent=2))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            tmp = None
            self._save_failed = False
        except OSError as e:
            if not self._save_failed:               # once per failure streak; no path (it has the user name)
                log.warning("could not save config.json (%s)", type(e).__name__)
            self._save_failed = True
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
