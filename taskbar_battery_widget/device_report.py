"""Text report about the connected devices, for an issue when one is missing or shows a wrong value.

Read-only and private by construction (no Qt here, see device_report_dialog.py for the window):
- No request is sent to any device. The inventory only reads HID descriptors, the reader results are those
  of the app's latest ordinary scan, and the optional listening uses handles opened without write access.
- Never in the text: MAC addresses, serial numbers, HID paths, device ids, user or computer name. Bluetooth
  devices appear only by type. Error details are reduced to the exception type.
- Listening skips keyboard, mouse and every other standard collection. Some keyboards repeat the keys in a
  vendor collection too, so reports are kept without order or time and only while a report id shows a few
  different contents (a battery report does; typing does not): past that the contents are dropped.
- Everything runs in guarded threads with a time limit. The caller shows the text; nothing is sent.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field

from . import __version__, hid_win, reader_match, updater, wireless
from .hid_win import GuardedCall, HidInfo
from .naming import sanitize_name

log = logging.getLogger(__name__)

ENUM_BUDGET_S = 8.0
BT_BUDGET_S = 10.0
LISTEN_S = 25.0
LISTEN_MARGIN_S = 3.0           # opening and closing the handles, on top of LISTEN_S
TOTAL_BUDGET_S = max(ENUM_BUDGET_S, BT_BUDGET_S) + LISTEN_S + LISTEN_MARGIN_S

VENDOR_PAGE_MIN = 0xFF00
GENERIC_DESKTOP, USAGE_KEYBOARD = 0x0001, 0x0006
QMK_CONSOLE = (0xFF31, 0x0074)          # keyboard firmware debug text: may spell out the pressed keys
HIDPP_PAGES = (0xFF00, 0xFF43)          # Logitech HID++ replies may carry the unit id of the device
MAX_COLLECTIONS = 32
MAX_REPORT_IDS = 8                      # per collection
MAX_DISTINCT = 8                        # different contents kept per report id ...
MAX_DISTINCT_KEYBOARD = 3               # ... of a device that also is (or carries) a keyboard
MAX_BYTES = 64                          # shown per report
MIN_TEXT_RUN = 6                        # printable bytes in a row: a name or serial number, not a level

_BLE_HID_GUID = "{00001812-0000-1000-8000-00805f9b34fb}"
_MAC_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}(?![0-9a-f])|(?<![0-9a-z])[0-9a-f]{12}(?![0-9a-z])",
                     re.I)
# a serial number: ten or more letters and digits, at least four of them digits ("LogitechG502" is a model)
_LONG_ID_RE = re.compile(r"(?<![0-9a-z])(?=(?:[0-9a-z]*?\d){4})[0-9a-z]{10,}(?![0-9a-z])"
                         r"|(?<![0-9a-z])(?=(?:[0-9a-z-]*?\d){8})[0-9a-z]+(?:-[0-9a-z]+)+(?![0-9a-z])", re.I)
_MI_RE = re.compile(r"&mi_([0-9a-f]{2})", re.I)
_COL_RE = re.compile(r"&col(\d+)", re.I)
MASK = "[removed]"


@dataclass
class BtDevice:
    kind: str
    connected: bool
    has_battery: bool


@dataclass
class Capture:
    """What one collection sent while listening."""
    info: HidInfo
    status: str = "ok"                  # "ok" | "cannot open" | "read failed"
    total: int = 0
    keyboard: bool = False
    contents: dict = field(default_factory=dict)    # report id -> set[bytes] | None (too many: dropped)

    def add(self, data: bytes) -> None:
        self.total += 1
        if not data:
            return
        rid = data[0]
        if rid not in self.contents:
            if len(self.contents) >= MAX_REPORT_IDS:
                return
            self.contents[rid] = set()
        kept = self.contents[rid]
        if kept is None:
            return
        kept.add(bytes(data))           # whole: the masking must see text and addresses past MAX_BYTES
        if len(kept) > (MAX_DISTINCT_KEYBOARD if self.keyboard else MAX_DISTINCT):
            self.contents[rid] = None


# ------------------------------------------------------------------ privacy
def _personal_words() -> list[str]:
    words = {os.environ.get(k, "") for k in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    words.add(os.path.basename(os.environ.get("USERPROFILE", "").rstrip("\\/")))
    return sorted((w for w in words if len(w) >= 3), key=len, reverse=True)


def safe_product(product: str) -> str:
    """Product name of a USB device without anything that looks like an address, a serial or a user name."""
    s = sanitize_name(product, 200)
    s = _MAC_RE.sub(MASK, s)
    s = _LONG_ID_RE.sub(MASK, s)
    for w in _personal_words():
        s = re.sub(r"(?<![^\W_])" + re.escape(w) + r"(?![^\W_])", MASK, s, flags=re.I)
    return s[:64].rstrip()


def _mask_bytes(data: bytes, addresses: list[bytes]) -> str:
    """Hex of a report; known Bluetooth addresses and runs of text become '**'."""
    hidden = [False] * len(data)
    for addr in addresses:
        for needle in (addr, addr[::-1]):
            at = data.find(needle)
            while at >= 0:
                hidden[at:at + len(needle)] = [True] * len(needle)
                at = data.find(needle, at + 1)
    # text as single bytes, or as UTF-16 (every other byte zero)
    for m in re.finditer(rb"[ -~]{%d,}|(?:[ -~]\x00){%d,}" % (MIN_TEXT_RUN, MIN_TEXT_RUN), data):
        if len(set(m.group()) - {0}) > 1:       # a run of one repeated byte is padding
            hidden[m.start():m.end()] = [True] * (m.end() - m.start())
    shown = " ".join("**" if h else f"{b:02x}" for b, h in list(zip(data, hidden))[:MAX_BYTES])
    return shown + (f" ... ({len(data)} bytes)" if len(data) > MAX_BYTES else "")


# ------------------------------------------------------------------ collecting
def is_bluetooth(info: HidInfo) -> bool:
    return hid_win._is_bluetooth_path(info.path) or _BLE_HID_GUID in (info.path or "").lower()


def listenable(info: HidInfo) -> bool:
    """Vendor-defined collections with input reports only: never a keyboard, a mouse or a gamepad."""
    if info.usage_page < VENDOR_PAGE_MIN or info.in_len <= 0:
        return False
    if (info.usage_page, info.usage) == QMK_CONSOLE:
        return False
    return not (info.vid == 0x046D and info.usage_page in HIDPP_PAGES)


def _keyboard_keys(infos) -> set[tuple[int, int]]:
    return {(i.vid, i.pid) for i in infos if (i.usage_page, i.usage) == (GENERIC_DESKTOP, USAGE_KEYBOARD)}


def _stopped(cancel) -> bool:
    return cancel is not None and cancel.is_set()


def listen(infos, seconds: float, cancel: threading.Event | None = None, handle_factory=None,
           captures: list[Capture] | None = None) -> list[Capture]:
    """Collect the input reports the vendor collections of `infos` push for `seconds`. Never writes.

    `captures` is filled in place, so a caller that gives up on a hung driver keeps what was received.
    """
    if handle_factory is None:
        def handle_factory(path, in_len):
            return hid_win.HidHandle(path, in_len=in_len, listen_only=True)
    out = captures if captures is not None else []
    keyboards = _keyboard_keys(infos)
    until = time.monotonic() + seconds
    live: list[tuple[Capture, object]] = []
    try:
        for i in [x for x in infos if listenable(x)][:MAX_COLLECTIONS]:
            if _stopped(cancel) or time.monotonic() >= until:
                break
            cap = Capture(i, keyboard=(i.vid, i.pid) in keyboards)
            out.append(cap)
            try:
                live.append((cap, handle_factory(i.path, in_len=i.in_len)))
            except Exception:
                cap.status = "cannot open"
        while live and time.monotonic() < until and not _stopped(cancel):
            for cap, h in list(live):
                try:
                    for _ in range(64):             # what is queued now; a chatty device cannot hold the loop
                        data = h.read(0)
                        if data is None:
                            break
                        cap.add(data)
                except Exception:
                    cap.status = "read failed"      # unplugged
                    live.remove((cap, h))
                    _close(h)
            time.sleep(0.02)
    finally:
        for _cap, h in live:
            _close(h)
    return out


def _close(h) -> None:
    try:
        h.close()
    except Exception:
        log.debug("report: close failed", exc_info=True)


def scan_bluetooth() -> tuple[list[BtDevice], list[bytes]] | None:
    """Paired devices by type, plus their addresses (only used to mask captures). None: radio off."""
    from . import scanner

    async def go():
        if not await scanner.is_radio_on():
            return None
        return await scanner.scan()

    devices = asyncio.run(go())
    if devices is None:
        return None
    addresses = []
    for d in devices:
        raw = re.sub(r"[^0-9a-f]", "", (d.address or "").lower())
        if len(raw) == 12 and raw.strip("0"):
            addresses.append(bytes.fromhex(raw))
    return [BtDevice(d.kind, bool(d.connected), d.battery is not None) for d in devices], addresses


_inflight: dict[str, GuardedCall] = {}      # a hung call is never started a second time


def _guarded(name: str, fn) -> GuardedCall | None:
    prev = _inflight.get(name)
    if prev is not None and not prev.wait(0.5):     # a cancelled one needs a moment to stop
        return None
    call = _inflight[name] = GuardedCall(fn, f"report-{name}")
    return call


def _wait(call: GuardedCall | None, until: float, cancel) -> str:
    """"" when the call finished well, else why there is no result."""
    if call is None:
        return "still hung from an earlier report"
    while not call.wait(min(0.1, max(0.0, until - time.monotonic()))):
        if _stopped(cancel):
            return "cancelled"
        if time.monotonic() >= until:
            return "timed out"
    return "" if call.error is None else f"failed ({type(call.error).__name__})"


# ------------------------------------------------------------------ text
def _onoff(value) -> str:
    return "on" if value else "off"


def windows_version() -> str:
    try:
        v = sys.getwindowsversion()             # type: ignore[attr-defined]
        return f"{'11' if v.build >= 22000 else v.major} (build {v.build})"
    except AttributeError:
        return "?"


def _reading(d) -> str:
    level = "no battery level" if d.battery is None else f"{d.battery} %"
    return ", ".join([level, "charging" if d.charging else "not charging",
                      "connected" if d.connected else "not connected", d.link])


def _result(match, key: str, outcomes, beta: bool) -> str:
    if match.beta and not beta:
        return "not run (beta readers are off)"
    if outcomes is None:
        return "no scan yet"
    o = outcomes.get(match.reader)
    if o is None:
        return "not run"
    if o.status != "ok":
        return {"timeout": "timed out", "error": "failed", "hung": "still hung from an earlier scan"}[o.status]
    mine = [d for d in o.devices if key in (wireless.dongle_key(d.id), wireless._CABLE_KEYS.get(d.id))]
    return "; ".join(_reading(d) for d in mine) or "no answer"


def _where(path: str) -> str:
    """'interface 2, collection 1' (numbers only, nothing that identifies the unit)."""
    mi, col = _MI_RE.search(path or ""), _COL_RE.search(path or "")
    parts = [f"interface {int(mi.group(1), 16)}"] if mi else []
    parts += [f"collection {int(col.group(1))}"] if col else []
    return ", ".join(parts)


def _collection(i: HidInfo) -> str:
    where = _where(i.path)
    return f"{i.usage_page:04X}:{i.usage:04X}" + (f" ({where})" if where else "")


def _names(matches) -> str:
    return ", ".join(m.reader + (" (beta)" if m.beta else "") for m in matches)


def _hid_section(infos, outcomes, beta: bool) -> list[str]:
    groups: dict[tuple, list[HidInfo]] = {}
    for i in infos:
        groups.setdefault((i.vid, i.pid, is_bluetooth(i)), []).append(i)
    lines: list[str] = []
    for (vid, pid, bt), items in sorted(groups.items()):
        names = [] if bt else [n for n in dict.fromkeys(safe_product(i.product) for i in items) if n]
        title = "Bluetooth, name left out" if bt else " / ".join(names) or "no product name"
        lines.append(f"{vid:04X}:{pid:04X}  {title}")
        found: list = []
        for i in sorted(items, key=lambda x: (_MI_RE.findall(x.path or ""), _COL_RE.findall(x.path or ""),
                                              x.usage_page, x.usage)):
            matches = reader_match.matching_readers(i)
            found += [m for m in matches if m not in found]
            lines.append(f"  {_collection(i)}  in {i.in_len}  out {i.out_len}  feature {i.feat_len}"
                         f"  -> {_names(matches) or 'no reader'}")
        for m in found:
            lines.append(f"  result of {m.reader}: {_result(m, f'{vid:04x}:{pid:04x}', outcomes, beta)}")
        missing = [m for m in reader_match.known_readers(items[0])
                   if m.reader not in {f.reader for f in found}]
        if missing:
            lines.append(f"  known to {_names(missing)}, but no collection has the expected layout")
        lines.append("")
    return lines or ["none", ""]


def _capture_section(captures: list[Capture], addresses: list[bytes]) -> list[str]:
    lines = []
    for c in captures:
        head = f"{c.info.vid:04X}:{c.info.pid:04X}  {_collection(c.info)}"
        lines.append(f"{head}  {c.total} reports" + ("" if c.status == "ok" else f", {c.status}"))
        for rid, kept in sorted(c.contents.items()):
            if kept is None:
                lines.append(f"  report {rid:02x}: many different contents, left out for privacy")
                continue
            for data in sorted(kept):
                lines.append("  " + _mask_bytes(data, addresses))
    return lines or ["no vendor collection to listen to"]


def build_report(cfg, listen_too: bool = False, cancel: threading.Event | None = None, *,
                 enumerate_fn=None, bluetooth_fn=None, handle_factory=None, listen_s: float = LISTEN_S,
                 enum_s: float = ENUM_BUDGET_S, bt_s: float = BT_BUDGET_S, on_listening=None) -> str:
    """The whole report (English: it is meant for an issue). Blocks up to TOTAL_BUDGET_S: worker thread only."""
    dongles, bluetooth = bool(cfg.get("wireless_enabled")), bool(cfg.get("bluetooth_enabled"))
    beta = bool(cfg.get("beta_readers"))
    lines = ["Taskbar Battery Widget - device report",
             "Read it before sharing it: delete any line you do not want to publish.", "",
             "[App]",
             f"Version: {__version__} ({updater.install_mode()})",
             f"Windows: {windows_version()}",
             f"Date: {datetime.date.today().isoformat()}",
             f"Source 2.4 GHz and USB: {_onoff(dongles)}",
             f"Source Bluetooth: {_onoff(bluetooth)}",
             f"Beta readers: {_onoff(beta)}",
             f"Activate Razer dongles without Synapse: {_onoff(cfg.get('razer_dongle_wake'))}"]

    start = time.monotonic()
    enum_call = _guarded("enum", enumerate_fn or hid_win.enumerate_hid)
    bt_call = _guarded("bluetooth", bluetooth_fn or scan_bluetooth) if bluetooth else None
    enum_err = _wait(enum_call, start + enum_s, cancel)
    infos: list[HidInfo] = [] if enum_err else list(enum_call.value or [])

    last = wireless.last_scan()
    outcomes = None if last is None else last[1]
    lines += ["", "[Readers]"]
    if last is None:
        lines.append("No scan has finished yet")
    else:
        lines.append(f"Latest scan: {last[0]:.0f} s ago")
        for name, o in sorted(last[1].items()):
            what = f"{len(o.devices)} device(s)" if o.status == "ok" else o.status
            lines.append(f"{name}: {what}")
            if name == "xinput":                    # XInput controllers have no HID entry of their own below
                lines += [f"  {_reading(d)}" for d in o.devices]

    lines += ["", "[HID interfaces]", "usage page:usage, report lengths in bytes -> reader", ""]
    lines += [f"Not available: {enum_err}", ""] if enum_err else _hid_section(infos, outcomes, beta)

    addresses: list[bytes] = []
    lines.append("[Paired Bluetooth devices]")
    if not bluetooth:
        lines.append("The Bluetooth source is off")
    elif bt_err := _wait(bt_call, start + bt_s, cancel):
        lines.append(f"Not available: {bt_err}")
    elif bt_call.value is None:
        lines.append("Bluetooth is turned off")
    else:
        paired, addresses = bt_call.value
        for d in sorted(paired, key=lambda x: (x.kind, not x.connected)):
            lines.append(f"{d.kind}: {'connected' if d.connected else 'not connected'}, "
                         f"Windows reports a battery level: {'yes' if d.has_battery else 'no'}")
        if not paired:
            lines.append("none")

    lines += ["", "[Listening]"]
    if not listen_too:
        lines.append("Not requested")
    elif _stopped(cancel):
        lines.append("Not done: cancelled")
    else:
        # a source that is switched off is not listened to either
        chosen = [i for i in infos if (bluetooth if is_bluetooth(i) else dongles)]
        captures: list[Capture] = []
        if on_listening is not None:
            on_listening()
        call = _guarded("listen", lambda: listen(chosen, listen_s, cancel, handle_factory, captures))
        err = _wait(call, time.monotonic() + listen_s + LISTEN_MARGIN_S, cancel)
        lines.append(f"Vendor collections only, up to {listen_s:.0f} s; repeated reports once, in no particular order")
        if err:
            lines.append(f"Incomplete: {err}")
        lines += _capture_section(_frozen(captures), addresses)
    return "\n".join(lines).rstrip() + "\n"


def _frozen(captures: list[Capture]) -> list[Capture]:
    """Copy for the text: a listener that was given up on may still be adding reports."""
    out = []
    for c in list(captures):
        contents = {rid: None if kept is None else set(tuple(kept)) for rid, kept in c.contents.copy().items()}
        out.append(Capture(c.info, c.status, c.total, c.keyboard, contents))
    return out


def default_file_name(now: datetime.datetime | None = None) -> str:
    return f"TaskbarBatteryWidget-device-report-{now or datetime.datetime.now():%Y%m%d-%H%M}.txt"
