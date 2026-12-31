"""Text report about the connected devices, for an issue when one is missing or shows a wrong value.

Read-only and private by construction (no Qt here, see device_report_dialog.py for the window):
- No command is sent to any device. The inventory only reads HID descriptors, the reader results are those
  of the app's latest ordinary scan, and the optional listening uses handles opened without write access.
- The app never writes MAC addresses, serial numbers, HID paths, device ids, user or computer name. Paired
  Bluetooth devices appear only by type. Error details are reduced to the exception type.
- Listening skips keyboard, mouse and every other standard collection. Some keyboards repeat the keys in a
  vendor collection too: of a device with a keyboard only the bytes that never change are shown, and no
  counts. Other devices: contents without order or time, dropped when a report id shows many of them.
- Known addresses, names and runs of text are masked in what was heard. A binary serial number cannot be
  recognised, so the text asks to check those lines. Without the list of addresses no content is shown.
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
USAGE_KEYPAD = 0x0007
QMK_CONSOLE = (0xFF31, 0x0074)          # keyboard firmware debug text: may spell out the pressed keys
VIA_RAW = (0xFF60, 0x0061)              # keyboard configurators read macros (stored text) through it
LOGITECH_PAGES = (0xFF00, 0xFF43, 0xFFA0)       # replies to G HUB or to this app may carry the unit id
EIGHTBITDO_VENDOR = (0x2DC8, 0xFFA0)     # (vid, page): replies to this app may carry the unit id
SECURITY_VIDS = (0x1050, 0x20A0, 0x2C97, 0x534C, 0x2B24, 0xD13E)   # Yubico, Nitrokey, Ledger, Trezor, KeepKey, Coldcard
SECURITY_IDS = ((0x1209, 0x53C1), (0x1D50, 0x60FC), (0x03EB, 0x2403))     # Trezor, OnlyKey, BitBox02
MAX_COLLECTIONS = 32
MAX_REPORT_IDS = 8                      # per collection
MAX_DISTINCT = 8                        # different contents kept per report id
MAX_BYTES = 64                          # shown per report
MIN_TEXT_RUN = 6                        # printable bytes in a row: a name or serial number, not a level

_BT_UUID_TAIL = "-0000-1000-8000-00805f9b34fb}"        # every Bluetooth SIG service (HID, HID over GATT...)
_MAC_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{2}(?:[:._ -][0-9a-f]{2}){5}(?![0-9a-f])"
                     r"|(?<![0-9a-z])[0-9a-f]{12}(?![0-9a-z])", re.I)
_PATH_ADDRESS_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{12}(?![0-9a-f])", re.I)
_SERIAL_RE = re.compile(r"(?<![a-z0-9])(?:s/n|sn(?=[ :#._])|serial(?: ?(?:number|no\.?))?)"
                        r"[ :#._-]*[0-9a-z-]*\d[0-9a-z-]*", re.I)
_XINPUT_RE = re.compile(r"&ig_[0-9a-f]{2}", re.I)
# a serial number: ten or more letters and digits, at least four of them digits ("LogitechG502" is a model)
_LONG_ID_RE = re.compile(r"(?<![0-9a-z])(?=(?:[0-9a-z]*?\d){4})[0-9a-z]{10,}(?![0-9a-z])"
                         r"|(?<![0-9a-z])(?=(?:[0-9a-z-]*?\d){8})[0-9a-z]+(?:-[0-9a-z]+)+(?![0-9a-z])", re.I)
_MI_RE = re.compile(r"&mi_([0-9a-f]{2})", re.I)
_COL_RE = re.compile(r"&col(\d+)", re.I)
_TEXT_RUN_RE = re.compile(rb"(?:[ -~]|[\xc3-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}){%d,}"
                          rb"|(?:[ -~\xa0-\xff]\x00){%d,}[ -~]?" % (MIN_TEXT_RUN, MIN_TEXT_RUN))
MASK = "[removed]"
HIDDEN = -1                             # in Capture.patterns: this byte was part of an address, a name or a text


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
    patterns: dict = field(default_factory=dict)    # keyboard: (report id, length) -> [byte | None (changed) | HIDDEN]
    addresses: tuple = ()                           # to hide in the patterns

    def add(self, data: bytes) -> None:
        self.total += 1
        if not data:
            return
        rid = data[0]
        if self.keyboard:                           # what changes may be a key: it is not even remembered
            key = (rid, len(data))
            old = self.patterns.get(key)
            if old is None and len(self.patterns) >= MAX_REPORT_IDS:
                return
            # masked report by report: once a byte is dropped, the text or address around it is not recognised
            new = [HIDDEN if h else b for b, h in zip(data, _hidden(bytes(data), self.addresses))]
            self.patterns[key] = new if old is None else \
                [HIDDEN if HIDDEN in (a, b) else a if a == b else None for a, b in zip(old, new)]
            return
        if rid not in self.contents:
            if len(self.contents) >= MAX_REPORT_IDS:
                return
            self.contents[rid] = set()
        kept = self.contents[rid]
        if kept is None:
            return
        kept.add(bytes(data))           # whole: the masking must see text and addresses past MAX_BYTES
        if len(kept) > MAX_DISTINCT:
            self.contents[rid] = None


# ------------------------------------------------------------------ privacy
def _personal_words() -> list[str]:
    words = {os.environ.get(k, "") for k in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    words.add(os.path.basename(os.environ.get("USERPROFILE", "").rstrip("\\/")))
    return sorted((w for w in words if len(w) >= 3), key=len, reverse=True)


def safe_product(product: str) -> str:
    """Product name of a USB device without anything that looks like an address, a serial or a user name."""
    s = re.sub(r"[\[\]()`@#*|\\]", " ", sanitize_name(product, 200))       # no Markdown, no mentions
    s = " ".join(s.split())
    for pattern in (_MAC_RE, _SERIAL_RE, _LONG_ID_RE):
        s = pattern.sub(MASK, s)
    for w in _personal_words():
        s = re.sub(r"(?<![^\W_])" + re.escape(w) + r"(?![^\W_])", MASK, s, flags=re.I)
    return s[:64].rstrip()


def _hidden(data: bytes, addresses) -> list[bool]:
    """Which bytes are part of a known Bluetooth address, the user / computer name or a run of text."""
    hidden = [False] * len(data)
    needles = [(data, n) for addr in addresses for n in (addr, addr[::-1])]
    needles += [(data.lower(), v.encode(enc).lower()) for w in _personal_words()
                for v in {w, w.lower(), w.upper(), w.title()}       # bytes.lower() only knows ASCII
                for enc in ("utf-8", "utf-16-le", "utf-16-be")]
    for hay, needle in needles:
        at = hay.find(needle)
        while at >= 0:
            hidden[at:at + len(needle)] = [True] * len(needle)
            at = hay.find(needle, at + 1)
    # text as UTF-8 (accents, other alphabets), or as UTF-16 (every other byte zero)
    for m in _TEXT_RUN_RE.finditer(data):
        if len(set(m.group()) - {0}) > 1:       # a run of one repeated byte is padding
            hidden[m.start():m.end()] = [True] * (m.end() - m.start())
    return hidden


def _hex(values) -> str:
    """Up to MAX_BYTES as hex; '**' for HIDDEN, '??' for None (it changed)."""
    shown = " ".join("**" if b == HIDDEN else "??" if b is None else f"{b:02x}" for b in values[:MAX_BYTES])
    return shown + (f" ... ({len(values)} bytes)" if len(values) > MAX_BYTES else "")


def _mask_bytes(data: bytes, addresses) -> str:
    return _hex([HIDDEN if h else b for b, h in zip(data, _hidden(data, addresses))])


# ------------------------------------------------------------------ collecting
def is_bluetooth(info: HidInfo) -> bool:
    return hid_win._is_bluetooth_path(info.path) or _BT_UUID_TAIL in (info.path or "").lower()


def _vendor_input(info: HidInfo) -> bool:
    return info.usage_page >= VENDOR_PAGE_MIN and info.in_len > 0


def listenable(info: HidInfo) -> bool:
    """Vendor-defined collections with input reports only: never a keyboard, a mouse or a gamepad.

    Left out too: the ones where other programs exchange stored text, keys or unit ids."""
    if not _vendor_input(info):
        return False
    if (info.usage_page, info.usage) in (QMK_CONSOLE, VIA_RAW):
        return False
    if info.vid in SECURITY_VIDS or (info.vid, info.pid) in SECURITY_IDS:
        return False
    if (info.vid, info.usage_page) == EIGHTBITDO_VENDOR:
        return False
    return not (info.vid == 0x046D and info.usage_page in LOGITECH_PAGES)


def _keyboard_keys(infos) -> set[tuple[int, int]]:
    return {(i.vid, i.pid) for i in infos
            if i.usage_page == GENERIC_DESKTOP and i.usage in (USAGE_KEYBOARD, USAGE_KEYPAD)}


def _stopped(cancel) -> bool:
    return cancel is not None and cancel.is_set()


def listen(infos, seconds: float, cancel: threading.Event | None = None, handle_factory=None,
           captures: list[Capture] | None = None, keyboards: set | None = None,
           addresses: list[bytes] | None = None) -> list[Capture]:
    """Collect the input reports the vendor collections of `infos` push for `seconds`. Never writes.

    `captures` is filled in place, so a caller that gives up on a hung driver keeps what was received.
    `keyboards`: (vid, pid) of the devices with a keyboard (default: those found in `infos`).
    """
    if handle_factory is None:
        def handle_factory(path, in_len):
            return hid_win.HidHandle(path, in_len=in_len, listen_only=True)
    out = captures if captures is not None else []
    keyboards = _keyboard_keys(infos) if keyboards is None else keyboards
    until = time.monotonic() + seconds
    live: list[tuple[Capture, object]] = []
    try:
        for i in [x for x in infos if listenable(x)][:MAX_COLLECTIONS]:
            if _stopped(cancel) or time.monotonic() >= until:
                break
            cap = Capture(i, keyboard=(i.vid, i.pid) in keyboards, addresses=tuple(addresses or ()))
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


def scan_bluetooth() -> tuple[list[BtDevice] | None, list[bytes]]:
    """Paired devices by type (None: radio off), plus every address Windows lists for them (Classic and LE;
    only used to mask captures). Asks Windows, not the devices."""
    from . import scanner

    async def go():
        paired = await scanner._collect_paired(strict=True)     # no complete list of addresses: no contents
        return paired, await scanner.scan() if await scanner.is_radio_on() else None

    paired, devices = asyncio.run(go())
    addresses = []
    for p in paired:
        raw = scanner._norm_mac(p.get("address"))
        if len(raw) == 12 and raw.strip("0"):
            addresses.append(bytes.fromhex(raw))
    if devices is None:
        return None, addresses
    return [BtDevice(d.kind, bool(d.connected), d.battery is not None) for d in devices], addresses


_inflight: dict[str, tuple[GuardedCall, float]] = {}    # name -> (call, start): never a second one while it runs


def _guarded(name: str, fn, budget: float | None = None) -> GuardedCall | None:
    """Start fn in a daemon thread. A call still running from a cancelled report is waited for again while it
    is inside its `budget`; past that (or without one) it is hung and None is returned."""
    prev = _inflight.get(name)
    if prev is not None and not prev[0].done.is_set():
        if budget is not None and time.monotonic() - prev[1] < budget:
            return prev[0]
        if not prev[0].wait(0.5):                   # a cancelled listener needs a moment to stop
            return None
    call = GuardedCall(fn, f"report-{name}")
    _inflight[name] = (call, time.monotonic())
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
    parts = [level, "charging" if d.charging else "not charging",
             "connected" if d.connected else "not connected", d.link]
    if d.charging and d.battery is not None and d.id.startswith("hyperx:"):
        parts.append("the level may be from before charging")       # some HyperX report no level while charging
    if d.idle:
        age = "" if d.updated is None else f" from {max(0.0, time.time() - d.updated) / 3600:.1f} h ago"
        parts.append(f"remembered value{age}, not a new reading")
    return ", ".join(parts)


def _public_key(dev_id: str) -> str:
    """VID:PID of a device id; never the id itself, which may carry a path hash or an address."""
    key = wireless.dongle_key(dev_id)
    if key is None:
        return "XInput"
    return key.upper() if re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{4}", key) else "unknown interface"


def _belongs(dev_id: str, key: str) -> bool:
    return key in (wireless.dongle_key(dev_id), wireless._CABLE_KEYS.get(dev_id))


def _result(match, key: str, outcomes, beta: bool, source_on: bool) -> str:
    if not source_on:
        return "not read (its source is off)"
    if match.beta and not beta:
        return "not run (beta readers are off)"
    if outcomes is None:
        return "no scan yet"
    o = outcomes.get(match.reader)
    if o is None:
        return "not run"
    if o.status != "ok":
        return {"timeout": "timed out", "error": "failed", "hung": "still hung from an earlier scan"}[o.status]
    mine = [_reading(d) for d in o.devices if _belongs(d.id, key)]
    if any(_belongs(i, key) for i in o.absorbed):
        mine.append("answered; shown as part of the entry of its receiver")
    return "; ".join(mine) or "no answer"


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


def _hid_section(infos, outcomes, beta: bool, dongles: bool, bluetooth: bool) -> list[str]:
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
                         f"  -> {_names(matches) or ('xinput' if _XINPUT_RE.search(i.path or '') else 'no reader')}")
        for m in found:
            result = _result(m, f"{vid:04x}:{pid:04x}", outcomes, beta, bluetooth if bt else dongles)
            lines.append(f"  result of {m.reader}: {result}")
        missing = [m for m in reader_match.known_readers(items[0])
                   if m.reader not in {f.reader for f in found}]
        if missing:
            lines.append(f"  known to {_names(missing)}, but no collection has the expected layout")
        lines.append("")
    return lines or ["none", ""]


def _capture_section(captures: list[Capture], addresses: list[bytes] | None) -> list[str]:
    lines = []
    for c in captures:
        heard = f"{c.total} reports" if not c.keyboard else "reports received" if c.total else "0 reports"
        lines.append(f"{c.info.vid:04X}:{c.info.pid:04X}  {_collection(c.info)}  {heard}"
                     + ("" if c.status == "ok" else f", {c.status}"))
        if addresses is None:
            if c.total:
                lines.append("  contents left out: the addresses to hide in them are not known")
            continue
        for _key, kept in sorted(c.patterns.items()):
            lines.append("  " + _hex(kept) + "  (has a keyboard: changing bytes hidden)")
        for rid, kept in sorted(c.contents.items()):
            if kept is None:
                lines.append(f"  report {rid:02x}: many different contents, left out for privacy")
                continue
            for data in sorted(kept):
                lines.append("  " + _mask_bytes(data, addresses))
    return lines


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
             f"PlayStation extended Bluetooth reports: {_onoff(cfg.get('dualsense_bt_extended'))}",
             f"Activate Razer dongles without Synapse: {_onoff(cfg.get('razer_dongle_wake'))}"]

    start = time.monotonic()
    enum_call = _guarded("enum", enumerate_fn or hid_win.enumerate_hid, enum_s)
    # with the source off the paired devices are not listed, but their addresses must be hidden in what is heard
    need_bt = bluetooth or listen_too
    bt_call = _guarded("bluetooth", bluetooth_fn or scan_bluetooth, bt_s) if need_bt else None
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
            # readings with no HID entry below: XInput, or a receiver that is unplugged while its device charges
            lines += [f"  {_public_key(d.id)}: {_reading(d)}" for d in o.devices
                      if not any(_belongs(d.id, f"{i.vid:04x}:{i.pid:04x}") for i in infos)]

    lines += ["", "[HID interfaces]", "usage page:usage, report lengths in bytes -> reader", ""]
    lines += [f"Not available: {enum_err}", ""] if enum_err else \
        _hid_section(infos, outcomes, beta, dongles, bluetooth)

    bt_err = _wait(bt_call, start + bt_s, cancel) if need_bt else ""
    paired, addresses = bt_call.value if need_bt and not bt_err else (None, None)
    lines.append("[Paired Bluetooth devices]")
    if not bluetooth:
        lines.append("The Bluetooth source is off")
    elif bt_err:
        lines.append(f"Not available: {bt_err}")
    elif paired is None:
        lines.append("Bluetooth is turned off")
    else:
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
    elif enum_err:
        lines.append("Not done: the HID interfaces are not available")
    else:
        lines += _listening_section(infos, addresses, dongles, bluetooth, cancel, handle_factory, listen_s,
                                    on_listening)
    return "\n".join(lines).rstrip() + "\n"


def _listening_section(infos, addresses, dongles: bool, bluetooth: bool, cancel, handle_factory, listen_s: float,
                       on_listening) -> list[str]:
    vendor = [i for i in infos if _vendor_input(i)]
    # a source that is switched off is not listened to either
    allowed = [i for i in vendor if (bluetooth if is_bluetooth(i) else dongles)]
    heard = [i for i in allowed if listenable(i)]
    lines: list[str] = []
    if len(allowed) < len(vendor):
        lines.append(f"{len(vendor) - len(allowed)} collection(s) not listened to: their source is off")
    if len(heard) < len(allowed):
        lines.append(f"{len(allowed) - len(heard)} collection(s) not listened to: "
                     "they may carry unit ids or stored text")
    if len(heard) > MAX_COLLECTIONS:
        lines.append(f"{len(heard) - MAX_COLLECTIONS} collection(s) not listened to: too many")
    if not heard:
        lines.append("No vendor collection to listen to")
    else:
        if addresses is not None:           # the addresses in Bluetooth HID paths, paired list or not
            addresses = addresses + [bytes.fromhex(a) for i in infos if is_bluetooth(i)
                                     for a in _PATH_ADDRESS_RE.findall(i.path or "")]
        keyboards = _keyboard_keys(infos)
        captures: list[Capture] = []
        if on_listening is not None:
            on_listening()
        call = _guarded("listen", lambda: listen(heard, listen_s, cancel, handle_factory, captures, keyboards,
                                                 addresses))
        err = _wait(call, time.monotonic() + listen_s + LISTEN_MARGIN_S, cancel)
        lines += [f"Vendor collections only, up to {listen_s:.0f} s; repeated reports once, in no particular order",
                  "Check these lines before sharing them: known addresses and names are hidden as **, but a serial",
                  "number in another form cannot be recognised"]
        if err:
            lines.append(f"Incomplete: {err}")
        lines += _capture_section(_frozen(captures), addresses)
    return lines


def _frozen(captures: list[Capture]) -> list[Capture]:
    """Copy for the text: a listener that was given up on may still be adding reports."""
    out = []
    for c in list(captures):
        contents = {rid: None if kept is None else set(tuple(kept)) for rid, kept in c.contents.copy().items()}
        out.append(Capture(c.info, c.status, c.total, c.keyboard, contents, c.patterns.copy()))
    return out


def default_file_name(now: datetime.datetime | None = None) -> str:
    return f"TaskbarBatteryWidget-device-report-{now or datetime.datetime.now():%Y%m%d-%H%M}.txt"
