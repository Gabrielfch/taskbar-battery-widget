"""2.4 GHz / USB-dongle devices (Logitech HID++, Razer, headsets, ...) with a short-lived per-device cache."""
from __future__ import annotations

import copy
import logging
import sys
import threading
import time
from dataclasses import dataclass

from .hid_win import GuardedCall
from .models import Device

log = logging.getLogger(__name__)

CACHE_TTL_S = 120.0
CORE_VENDOR_IDS = (0x046D, 0x1532, 0x0951, 0x054C)   # always-on readers (verified on hardware)
EXTRA_VENDOR_IDS = (            # enumerated by their own guarded call: never delays the core readers
    0x1038,                     # SteelSeries
    0x03F0,                     # HP / HyperX Cloud II/Alpha Wireless
    0x1B1C,                     # Corsair
    0x3329,                     # Audeze
    0x0B0E,                     # Jabra
    0x17EF, 0x3837, 0x291D,     # Lenovo, MCHOSE
    0x05AC,                     # AULA F108 Pro 2.4 GHz dongle (05AC:024F, product-filtered)
    0x2DC8,                     # 8BitDo
    0x3554,                     # Compx keyboard receiver (FA09), LAMZU and Scyrox mice (beta), PID-filtered
    0x25A7,                     # Areson 2.4 GHz mouse receivers (25A7:FA07/FA08, beta, PID-filtered)
    0x373B,                     # ATK / VXE NearLink mouse receiver (373B:1216, PID-filtered)
    0x0DB0,                     # MSI FORGE TKL W 2.4 GHz dongle (0DB0:0CA0, beta, PID-filtered)
)
VENDOR_IDS = CORE_VENDOR_IDS + EXTRA_VENDOR_IDS
# Sony PULSE 3D / INZONE Buds push reports only on change: their last value must outlive the grace
PUSH_ONLY_IDS = frozenset({"sony:0d5e", "sony:0ec2"})
# ids that stay the same when the device is read over its cable: that PID also keeps the entry alive
_CABLE_KEYS = {"razert3:0a5b": "1532:0a54"}
ENUM_BUDGET_S = 1.2         # HID enumeration (synchronous HidD_* calls) must finish within this
ENUM_RETRY_BUDGET_S = 0.5   # the "dongles vanished?" re-enumeration is capped lower than the first
VENDOR_BUDGET_S = 2.6       # Logitech / Razer scans run in parallel under this budget
# Hard ceiling for one whole scan_wireless() call (enumeration + retry + readers). The readers get
# whatever is left of it, so a slow enumeration shortens them instead of extending the scan.
# Callers that wait for the scan (monitor) add their own margin on top of this value.
TOTAL_BUDGET_S = 3.5

_cache: dict[str, tuple[Device, float]] = {}
_lock = threading.Lock()                # guards _cache / _last_present (short critical sections)
@dataclass(frozen=True)
class ReaderOutcome:
    """How one reader ended in the latest scan (device report)."""
    status: str                         # "ok" | "timeout" | "error" | "hung" (previous call still stuck)
    devices: tuple[Device, ...] = ()    # what it read, before the cache and the link filter
    absorbed: tuple[str, ...] = ()      # ids of cable entries it merged into the entry of their receiver


_last_scan: tuple[float, dict[str, ReaderOutcome]] | None = None    # (monotonic end, reader -> outcome)
_scan_gate = threading.Lock()           # serialises scans; a busy gate means "use the cache"
_last_present: set[str] = set()         # dongles seen by the last conclusive enumeration
_last_present_ts = 0.0
_inflight: dict[str, GuardedCall] = {}  # name -> possibly hung call; never start a second one
RETURN_MARGIN_S = 0.15      # Logitech / Razer must return this early, or the whole result is dropped
_dualsense_bt_extended = True           # allow the one-off feature read enabling BT battery reports
_hid_enabled = True                     # "2.4 GHz and USB" source: dongle and wired readers
_bluetooth = True                       # Bluetooth source: gates the BT-transport readers' output
_beta = False                           # opt-in: readers for the least certain protocols
_razer_wake = False                     # opt-in: Razer's own activation frame for the 0555 dongle
IDLE_GRACE_DEFAULT_S = 30 * 60.0
_idle_grace_s = IDLE_GRACE_DEFAULT_S    # how long a silent device stays listed as idle


def set_sources(dongles: bool, bluetooth: bool) -> None:
    """Enable the "2.4 GHz and USB" source (`dongles`) and the Bluetooth source.

    Turning the dongles off also stops the Compx listener threads (they hold their receiver open);
    the next scan with the source on starts them again.
    """
    global _hid_enabled, _bluetooth, _last_scan
    _hid_enabled = bool(dongles)
    _bluetooth = bool(bluetooth)
    if not (_hid_enabled or _bluetooth):    # nothing is scanned from now on: the last results are history
        with _lock:
            _last_scan = None
    if not _hid_enabled:
        compx = sys.modules.get(f"{__package__}.compx")
        if compx is not None:           # never imported: no listener to stop
            compx.stop_all()


def link_enabled(link: str) -> bool:
    """Is the source that carries a device with this `link` enabled? (bluetooth vs 2.4 GHz / USB)"""
    return _bluetooth if link == "bluetooth" else _hid_enabled


def set_beta_readers(enabled: bool) -> None:
    global _beta
    _beta = bool(enabled)
    if not _beta:
        with _lock:
            _purge_beta()


_BETA_PREFIXES = frozenset({"logi", "corsair", "steelseries", "hyperx", "sony", "eightbitdo", "areson",
                           "razert3", "lamzu", "msi"})


def is_beta_device(dev: Device) -> bool:
    """True for a device that only a beta reader produces (per-model flag, see the reader tables)."""
    if str(dev.id).split(":")[0] not in _BETA_PREFIXES:
        return False
    if str(dev.id).startswith(("razert3:", "lamzu:", "msi:")):
        return True
    key = dongle_key(dev.id)
    if key is None:
        return False
    try:
        vid_s, pid_s = key.split(":")[:2]
        vid, pid = int(vid_s, 16), int(pid_s, 16)
    except ValueError:
        return False
    if vid == 0x046D:
        from . import logitech_headsets
        m = logitech_headsets._BY_PID.get(pid)
        return bool(m and m.beta)
    if vid == 0x1B1C:
        from . import corsair
        m = corsair.MODELS.get(pid)
        return bool(m and m.beta)
    if vid == 0x1038:
        from . import steelseries
        f = steelseries._BY_PID.get(pid)
        return bool(f and f.beta)
    if vid in (0x03F0, 0x0951):
        from . import hyperx
        return any(m.beta and m.vid == vid and pid in m.pids for m in hyperx.MODELS)
    if vid == 0x054C:
        from . import sony
        return getattr(dev, "link", "") == "bluetooth" and (
            pid in sony.DS4_PIDS or pid == sony.DS4_DONGLE_PID)
    if vid == 0x2DC8:
        from . import eightbitdo
        return pid in eightbitdo.BETA_PIDS
    if vid == 0x25A7:
        from . import areson
        return pid in areson.PIDS
    return False


def _purge_beta() -> None:
    """Forget cached beta devices, PUSH_ONLY ones included (caller holds _lock)."""
    for dev_id in [k for k, (d, _ts) in _cache.items() if is_beta_device(d)]:
        del _cache[dev_id]


def set_razer_dongle_wake(enabled: bool) -> None:
    global _razer_wake
    _razer_wake = bool(enabled)


def set_dualsense_bt_extended(enabled: bool) -> None:
    global _dualsense_bt_extended
    _dualsense_bt_extended = bool(enabled)


def set_idle_grace_min(minutes: float) -> None:
    global _idle_grace_s
    _idle_grace_s = max(0.0, float(minutes)) * 60.0


def _misc_vid(prefix: str, pid: int) -> int | None:
    from . import misc_headsets
    for (vid, p), m in misc_headsets.MODELS.items():
        if p == pid and m.vendor == prefix:
            return vid
    return None


def dongle_key(device_id: str) -> str | None:
    """Device id -> the HID 'vid:pid' it came from ('logi:c539:01' -> '046d:c539'); None = no dongle.

    XInput controllers have no dongle: they are never carried by dongle presence.
    """
    parts = device_id.split(":")
    prefix = parts[0]
    if prefix == "xinput":
        return None
    if prefix == "logi" and len(parts) >= 2:
        return f"046d:{parts[1]}"
    if prefix == "hyperx" and len(parts) == 2:
        try:
            pid = int(parts[1], 16)
        except ValueError:
            return device_id
        from . import hyperx
        vid = next((m.vid for m in hyperx.MODELS if pid in m.pids), hyperx.HYPERX_VID)
        return f"{vid:04x}:{parts[1]}"
    if prefix == "razer" and len(parts) == 2:           # direct ODESSA headset ('razer:1390')
        from .razer_odessa import ODESSA_DONGLES
        for pid, (_name, hs) in ODESSA_DONGLES.items():
            if parts[1] == str(hs):
                return f"1532:{pid:04x}"
    if prefix == "razer" and len(parts) >= 2:
        return f"1532:{parts[1]}"
    fixed = {"sony": 0x054C, "steelseries": 0x1038, "corsair": 0x1B1C, "audeze": 0x3329,
             "jabra": 0x0B0E, "aula": 0x05AC, "eightbitdo": 0x2DC8, "compx": 0x3554,
             "areson": 0x25A7, "atk": 0x373B, "lamzu": 0x3554, "razert3": 0x1532, "msi": 0x0DB0}
    if prefix in fixed and (len(parts) == 2 or (prefix in ("sony", "aula", "eightbitdo", "compx", "areson", "msi")
                                                 and len(parts) == 3)):
        return f"{fixed[prefix]:04x}:{parts[1]}"
    if prefix in ("lenovo", "mchose") and len(parts) == 2:
        try:
            vid = _misc_vid(prefix, int(parts[1], 16))
        except ValueError:
            vid = None
        if vid is not None:
            return f"{vid:04x}:{parts[1]}"
    return device_id


def apply_cache(cache: dict, fresh: list[Device], present: set[str], now: float,
                ttl: float = CACHE_TTL_S, grace: float = 0.0) -> list[Device]:
    """Update `cache` with fresh readings; re-use recent values of devices that did not answer.

    A fresh reading without a battery keeps the cached battery (and its original age) while that
    is younger than max(ttl, grace). A cached device is dropped when its dongle is no longer
    enumerated or it is older than max(ttl, grace). Carried values older than ttl (seconds) are
    flagged `idle` (asleep) with `updated` set to when they were really read.
    """
    seen = set()
    out: list[Device] = []
    keep = max(ttl, grace)
    for d in fresh:
        d = copy.copy(d)
        stamp = now
        old = cache.get(d.id)
        carried_age = None
        if d.battery is None and old is not None and old[0].battery is not None \
                and now - old[1] <= keep:
            d.battery = old[0].battery          # charging / connected stay as freshly read
            d.updated = old[0].updated
            stamp = old[1]                  # the carried value keeps its original age
            carried_age = now - old[1]
        cache[d.id] = (copy.copy(d), stamp)
        if carried_age is not None and carried_age > ttl:
            d.idle = True
            d.updated = time.time() - carried_age
        seen.add(d.id)
        out.append(d)
    for dev_id in list(cache):
        if dev_id in seen:
            continue
        dev, ts = cache[dev_id]
        age = now - ts
        key = dongle_key(dev_id)
        gone = key not in present and _CABLE_KEYS.get(dev_id) not in present
        if key is None or gone or (age > keep and dev_id not in PUSH_ONLY_IDS):
            del cache[dev_id]
            continue
        dev = copy.copy(dev)
        if age > ttl:
            dev.idle = True
            dev.updated = time.time() - age         # when the carried value was really read
        out.append(dev)
    return out


def _norm(name: str) -> str:
    return " ".join((name or "").lower().split())


_GENERIC_PAD_NAME = "wireless controller"         # Windows' Bluetooth name of a DualShock 4
_DS4_ID_PREFIXES = ("sony:05c4", "sony:09cc")


def _same_device(a: Device, b: Device) -> bool:
    """Is `b` (wireless reading) the same device as `a` (Bluetooth entry)?"""
    if a.kind != b.kind:
        return False
    na, nb = _norm(a.name), _norm(b.name)
    if not (na and nb):
        return False
    ds4 = b.id.startswith(_DS4_ID_PREFIXES)
    if na == _GENERIC_PAD_NAME:
        # says nothing about the model: only a DualShock 4 on Bluetooth is known to be it. No substring
        # match ("Xbox Wireless Controller" is another pad), and a cabled pad is not a connected BT one.
        if b.link == "bluetooth":
            return ds4 or na == nb
        return na == nb and not a.connected
    if ds4 and nb == _GENERIC_PAD_NAME:             # a DualShock 4 is no "... Wireless Controller"
        return False
    if na == nb:
        return True
    return (na in nb or nb in na) and (a.battery is None or b.battery is None)


def merge_devices(primary: list[Device], extra: list[Device]) -> list[Device]:
    """Combine Bluetooth (primary) and wireless (extra) lists.

    A wireless device is the same as a Bluetooth one when the kinds match and the normalised names
    are equal, or one contains the other while at least one of them has no battery reading (two
    readings mean two real devices: "MX Master 3" vs "MX Master 3S"). The one with a battery
    reading wins (ties keep the primary one, in its position). Wireless devices are never merged with each other (two identical mice stay).
    """
    xin = [d for d in extra if d.id.startswith("xinput:")]
    if xin:
        from .xinput import drop_bluetooth_duplicates
        keep_xin = {id(d) for d in drop_bluetooth_duplicates(xin, list(primary))}
        extra = [d for d in extra if not d.id.startswith("xinput:") or id(d) in keep_xin]
    result = list(primary)
    n_primary = len(result)
    taken: set[int] = set()
    for d in extra:
        match = next((i for i in range(n_primary) if i not in taken and _same_device(result[i], d)),
                     None)
        if match is None:
            result.append(d)
            continue
        taken.add(match)
        cur = result[match]
        if (cur.battery is None or not cur.connected) and d.battery is not None and d.connected:
            result[match] = d
    return result


def _guarded(name: str, fn, cancel: threading.Event) -> GuardedCall | None:
    """Start fn in a daemon thread unless the previous call of the same name is still hung."""
    prev = _inflight.get(name)
    if prev is not None and not prev.done.is_set():
        log.warning("%s scan still hung from a previous cycle; skipping", name)
        return None
    call = GuardedCall(fn, f"wireless-{name}")
    _inflight[name] = call
    return call


def dedupe_logitech(devices: list[Device]) -> list[Device]:
    """Drop a 'logi:<pid>' headset-base device when the generic scanner lists the same dongle.

    Pair (generic 'logi:<pid>:<idx>', headset 'logi:<pid>') on the same dongle: keep the one with a
    battery reading, the generic one on a tie. Prevents a flapping duplicate entry.
    """
    generic: dict[str, list[Device]] = {}
    for d in devices:
        parts = d.id.split(":")
        if parts[0] == "logi" and len(parts) >= 3:
            generic.setdefault(parts[1], []).append(d)
    if not generic:
        return devices
    headset_wins = {k for k, peers in generic.items() if all(p.battery is None for p in peers)
                    and any(d.id == f"logi:{k}" and d.battery is not None for d in devices)}
    out: list[Device] = []
    for d in devices:
        parts = d.id.split(":")
        if parts[0] == "logi" and len(parts) == 2 and parts[1] in generic                 and parts[1] not in headset_wins:
            continue
        if parts[0] == "logi" and len(parts) >= 3 and parts[1] in headset_wins:
            continue
        out.append(d)
    return out


def _filter_links(devices: list[Device]) -> list[Device]:
    """Keep only devices whose source (Bluetooth / 2.4 GHz and USB) is enabled."""
    return [d for d in devices if link_enabled(d.link)]


def _snapshot(now: float, present: set[str] | None = None) -> list[Device]:
    with _lock:
        if not _beta:
            _purge_beta()
        pres = present if present is not None else set(_last_present)
        out = dedupe_logitech(apply_cache(_cache, [], pres, now, grace=_idle_grace_s))
        return _filter_links(out)


def last_scan() -> tuple[float, dict[str, ReaderOutcome]] | None:
    """(age in seconds, reader name -> outcome) of the latest complete scan; None before the first. No I/O."""
    with _lock:
        if _last_scan is None:
            return None
        ts, outcomes = _last_scan
        return max(0.0, time.monotonic() - ts), dict(outcomes)


def cached_devices() -> list[Device]:
    """Recent cached wireless devices (used when a scan cannot run or overran)."""
    return _snapshot(time.monotonic())


def _start_enum(name: str, vids, cancel: threading.Event):
    from . import hid_win
    return _guarded(name, lambda: hid_win.enumerate_hid(vids), cancel)


def _enum_result(call, name: str, until: float):
    """Wait for an enumeration call until the absolute `until`; None = hung / failed (inconclusive)."""
    if call is None or not call.wait(until - time.monotonic()):
        log.warning("HID enumeration (%s) overran %.1f s", name, ENUM_BUDGET_S)
        return None
    if call.error is not None:
        log.error("HID enumeration (%s) failed: %r", name, call.error)
        return None
    return call.value or []


def _enumerate(cancel: threading.Event, vids=None, name: str = "enum", budget: float | None = None):
    """Enumerate HID interfaces of `vids` (default: the core vendors) within `budget` seconds."""
    call = _start_enum(name, CORE_VENDOR_IDS if vids is None else vids, cancel)
    return _enum_result(call, name, time.monotonic() + (ENUM_BUDGET_S if budget is None else budget))


def _forget_vanished(infos, modules: tuple[str, ...]) -> None:
    """Drop the readers' once-per-connection marks of HID paths that are gone (no device I/O).

    A reader is not called when nothing of its kind is enumerated, so it cannot always do this itself:
    a device that reconnects must be asked for its extended reports again.
    """
    paths = {getattr(i, "path", "") for i in infos}
    for name in modules:
        module = sys.modules.get(f"{__package__}.{name}")
        if module is not None:          # never imported: nothing was marked
            module._triggered.intersection_update(paths)


def _vendor_of(key: str) -> int:
    return int(key.split(":")[0], 16)


def _headsets_runner(core: GuardedCall, logi_infos, t_end: float, cancel: threading.Event,
                     beta: bool = False):
    """Logitech headset reader: starts once the core Logitech scan is done, on its own cancel token."""
    def run(_sel):
        if not core.wait(t_end - time.monotonic()) or core.error is not None:
            return []                       # core hung/failed: do not touch the same collections
        taken = set()
        for d in core.value or []:
            p = d.id.split(":")
            if p[0] == "logi" and len(p) >= 3:
                try:
                    taken.add(int(p[1], 16))
                except ValueError:
                    pass
        sel = [i for i in logi_infos if i.pid not in taken]
        if not sel or time.monotonic() >= t_end:
            return []
        from . import logitech_headsets
        return logitech_headsets.read(sel, t_end, cancel, beta=beta)
    return run


def _scan_locked() -> list[Device]:
    global _last_present, _last_present_ts, _last_scan
    cancel = threading.Event()
    beta = _beta
    dongles, bluetooth = _hid_enabled, _bluetooth
    if not beta:
        with _lock:
            _purge_beta()
    t_start = time.monotonic()
    t_hard = t_start + TOTAL_BUDGET_S
    t_enum = t_start + ENUM_BUDGET_S
    # core and extra vendors are enumerated by separate guarded calls with their own budget
    core_call = _start_enum("enum", CORE_VENDOR_IDS, cancel)
    exp_call = _start_enum("enum-exp", EXTRA_VENDOR_IDS, cancel) if dongles else None
    infos = _enum_result(core_call, "enum", t_enum)
    now = time.monotonic()
    if infos is None:                       # hung or failed: inconclusive
        return _snapshot(now)
    with _lock:
        prev_present, prev_ts = set(_last_present), _last_present_ts
    prev_core = {k for k in prev_present if _vendor_of(k) in CORE_VENDOR_IDS}
    if not infos and prev_core:             # dongles vanished? retry once before believing it
        infos = _enumerate(cancel, budget=min(ENUM_RETRY_BUDGET_S, max(0.0, t_hard - now)))
        now = time.monotonic()
        if infos is None:
            return _snapshot(now)
    _forget_vanished(infos, ("dualsense", "sony"))
    core_present = {f"{i.vid:04x}:{i.pid:04x}" for i in infos}
    carried = False
    if not core_present and prev_core and now - prev_ts <= CACHE_TTL_S:
        core_present, carried = prev_core, True      # still empty: keep cached values until their TTL
    if not (dongles or bluetooth):          # every source off
        with _lock:
            _last_scan = None
        return []

    bt_ext = _dualsense_bt_extended
    razer_wake = _razer_wake
    # one absolute deadline for every reader of this cycle, never past the scan's hard ceiling
    t_end = min(now + VENDOR_BUDGET_S, t_hard)
    calls: list[tuple[GuardedCall, threading.Event]] = []
    named: dict[str, GuardedCall] = {}
    outcomes: dict[str, ReaderOutcome] = {}

    def add(name, vids, fn, source, own_cancel=None):
        """Start fn(matching infos) guarded when at least one HID matches `vids` (None: always)."""
        try:
            sel = list(source) if vids is None else [i for i in source if i.vid in vids]
            if vids is not None and not sel:
                return
            ev = own_cancel or cancel
            c = _guarded(name, lambda: fn(sel), ev)
            if c:
                calls.append((c, ev))
                named[name] = c
            else:
                outcomes[name] = ReaderOutcome("hung")
        except Exception:
            log.exception("%s scan failed", name)

    def lazy(module, **kw):
        def run(sel):
            import importlib
            m = importlib.import_module(f".{module}", __package__)
            return m.read(sel, t_end, cancel, **kw)
        return run

    def hyperx_read(sel):
        from .hyperx import read_hyperx
        return read_hyperx(sel, t_end, cancel, beta=beta) if sel else []

    def gate(sel, transport_of):
        """Drop HID infos of a disabled source BEFORE any device I/O (unknown transport: readers skip it)."""
        out = []
        for i in sel:
            try:
                tr = transport_of(i)
            except Exception:
                tr = None
            if tr == "bluetooth" and not bluetooth or tr not in (None, "bluetooth") and not dongles:
                continue
            out.append(i)
        return out

    def xinput(_sel):
        if not dongles:                     # XInput = USB / wireless dongle: "2.4 GHz and USB"
            return []
        from . import xinput as xi
        devs = xi.read([], t_end, cancel)
        return [d for d in devs if not (d.battery is None and d.link == "usb")]

    def odessa(sel):
        from .razer_odessa import read_odessa
        return read_odessa(sel, t_end, cancel, wake=razer_wake)

    def razer_t3_read(sel):
        if not beta:
            return []
        from . import razer_t3
        return razer_t3.read(sel, t_end, cancel)

    def razer(sel):
        from .razer import scan_razer
        return scan_razer(sel, cancel=cancel, deadline=t_end - RETURN_MARGIN_S)

    logi_cancel = threading.Event()         # scan_logitech sets it on a hung group: not the shared one

    def logitech(sel):
        from .hidpp import scan_logitech
        return list(scan_logitech(sel, cancel=logi_cancel, deadline=t_end - RETURN_MARGIN_S) or [])

    def dualsense(sel):
        from .dualsense import _transport, read_dualsense
        sel = gate(sel, _transport)
        return read_dualsense(sel, t_end, cancel, enable_bt_extended=bt_ext) if sel else []

    def sony_read(sel):
        from .sony import _transport, read as read_sony
        sel = gate(sel, _transport)
        return read_sony(sel, t_end, cancel, enable_bt_extended=bt_ext, beta=beta) if sel else []

    if dongles:
        add("logitech", None, logitech, infos, logi_cancel)
        add("razer", None, razer, infos)
        add("odessa", None, odessa, infos)
        add("razer-t3", (0x1532,), razer_t3_read, infos)
        add("hyperx", (0x0951,), hyperx_read, infos)
    # readers with a Bluetooth transport run for either source; infos of a disabled source are
    # dropped before reading (no device I/O), and the output is filtered by link as a safety net
    add("dualsense", None, dualsense, infos)
    add("sony", (0x054C,), sony_read, infos)
    add("xinput", None, xinput, infos)

    exp_present: set[str] = set()
    if dongles:
        # the core readers above are already running: a slow extra-vendor enumeration only delays
        # (or skips) the extra readers
        prev_exp = prev_present - prev_core
        exp_infos = _enum_result(exp_call, "enum-exp", t_enum)
        if exp_infos is not None and not exp_infos and prev_exp:
            exp_infos = _enumerate(cancel, EXTRA_VENDOR_IDS, "enum-exp",
                                   budget=min(ENUM_RETRY_BUDGET_S, max(0.0, t_end - time.monotonic())))
        if exp_infos is None:
            exp_present = prev_exp          # inconclusive: keep what was cached
        else:
            _forget_vanished(exp_infos, ("eightbitdo",))
            exp_present = {f"{i.vid:04x}:{i.pid:04x}" for i in exp_infos}
            add("hyperx-extra", (0x03F0,), hyperx_read, exp_infos)
            add("steelseries", (0x1038,), lazy("steelseries", beta=beta), exp_infos)
            add("corsair", (0x1B1C,), lazy("corsair", beta=beta), exp_infos)
            add("audeze", (0x3329,), lazy("audeze"), exp_infos)
            add("jabra", (0x0B0E,), lazy("jabra"), exp_infos)
            add("misc", (0x17EF, 0x3837, 0x291D), lazy("misc_headsets"), exp_infos)
            add("aula", (0x05AC,), lazy("aula"), exp_infos)
            add("eightbitdo", (0x2DC8,), lazy("eightbitdo", beta=beta), exp_infos)
            add("compx", (0x3554,), lazy("compx"), exp_infos)
            add("atk", (0x373B,), lazy("atk"), exp_infos)
            if beta:
                add("areson", (0x25A7,), lazy("areson"), exp_infos)
                from .lamzu import PIDS as LAMZU_PIDS       # the vendor id is shared with the keyboards
                add("lamzu", (0x3554,), lazy("lamzu"), [i for i in exp_infos if i.pid in LAMZU_PIDS])
                add("msi", (0x0DB0,), lazy("aula", msi=True), exp_infos)
        logi = [i for i in infos if i.vid == 0x046D]
        if logi and "logitech" in named:
            hs_cancel = threading.Event()       # never cancels the core Logitech readers
            add("logitech-headsets", None,
                _headsets_runner(named["logitech"], logi, t_end, hs_cancel, beta), logi, hs_cancel)

    present = core_present | exp_present
    with _lock:
        _last_present = set(present)
        if not carried:
            _last_present_ts = now

    fresh: list[Device] = []
    reader_of = {id(c): name for name, c in named.items()}
    for c, ev in calls:
        name = reader_of[id(c)]
        if not c.wait(t_end - time.monotonic()):
            ev.set()                        # drop the late result and stop its requests
            outcomes[name] = ReaderOutcome("timeout")
            log.warning("wireless vendor scan %s overran its %.1f s budget; result dropped",
                        getattr(getattr(c, "_thread", None), "name", "?"), t_end - now)
        elif c.error is not None:
            outcomes[name] = ReaderOutcome("error")
            log.error("wireless vendor scan failed: %r", c.error)
        else:
            got = list(c.value or [])
            outcomes[name] = ReaderOutcome("ok", tuple(copy.copy(d) for d in got))
            fresh += got
    def absorb(name: str, ids) -> None:
        for gone in ids:
            _cache.pop(gone, None)
        done = outcomes.get(name)
        if done is not None:
            outcomes[name] = ReaderOutcome(done.status, done.devices, tuple(ids))

    with _lock:
        if "logitech" in named:                 # a USB entry merged into its receiver entry must not
            from .hidpp import take_absorbed_ids    # linger as an idle ghost from the cache
            absorb("logitech", take_absorbed_ids())
        if "areson" in named:                   # same for a cable entry merged into its dongle entry
            from .areson import take_absorbed_ids as take_areson_ids
            absorb("areson", take_areson_ids())
        if "lamzu" in named:
            from .lamzu import take_absorbed_ids as take_lamzu_ids
            absorb("lamzu", take_lamzu_ids())
        _last_scan = (time.monotonic(), outcomes)
        out = apply_cache(_cache, fresh, present, time.monotonic(), grace=_idle_grace_s)
    return _filter_links(dedupe_logitech(out))


def scan_wireless() -> list[Device]:
    """Scan all dongles within a bounded time. Never raises; hung drivers cannot block the caller."""
    if not _scan_gate.acquire(timeout=0.2):
        return cached_devices()             # another scan is running
    try:
        return _scan_locked()
    except Exception:
        log.exception("wireless scan failed")
        return []
    finally:
        _scan_gate.release()


def reset_cache() -> None:
    global _last_present, _last_present_ts, _last_scan
    with _lock:
        _last_scan = None
        _cache.clear()
        _last_present = set()
        _last_present_ts = 0.0
