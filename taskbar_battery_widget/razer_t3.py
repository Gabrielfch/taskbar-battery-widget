"""Beta battery reader for the Razer BlackShark V3 X Xbox headset (read-only).

Protocol: 64-byte HID feature reports (report id 7) on the vendor collection `0xFF82`/`0x0001`
that declares a 64-byte feature report. Both the 2.4 GHz dongle (`1532:0A5B`) and the headset
over its USB cable (`1532:0A54`) speak it. Request layout: `[0]=7`, `[2]=txn`, `[6]=payload
length`, `[7]=class`, `[8]=command`, `[9..]=payload`, `[62]=XOR of bytes 3..61`. The reply is
read back with a feature GET and carries the battery percentage at byte 10.

Strictly read-only: the single whitelisted request is class `0x07`, command `0x80` (GET) with
payload `[0x02]` (battery). Building anything else raises `ValueError`. Charging is not reported.

Source: protocol notes from the OpenSynapse project, re-implemented independently (no code
copied); verified on hardware by a tester.
"""
from __future__ import annotations

import logging
import threading
import time

from .models import Device

log = logging.getLogger(__name__)

RAZER_VID = 0x1532
DONGLE_PID = 0x0A5B
WIRED_PID = 0x0A54
USAGE_PAGE = 0xFF82
USAGE = 0x0001
REPORT_ID = 7
REPORT_LEN = 64
FEATURE_LEN = 64
CLASS_POWER = 0x07
CMD_GET = 0x80
PAYLOAD_BATTERY = b"\x02"
ALLOWED_REQUESTS = frozenset({(CLASS_POWER, CMD_GET, PAYLOAD_BATTERY)})
STATUS_OK = 2
STATUS_BUSY = (0, 1, 4)
DEVICE_BUDGET_S = 1.0
POLL_S = 0.025
MAX_POLLS = 10
DEVICE_ID = "razert3:0a5b"
DEVICE_NAME = "Razer BlackShark V3 X Xbox"

_txn = 0
_txn_lock = threading.Lock()


def next_txn() -> int:
    global _txn
    with _txn_lock:
        _txn = _txn % 31 + 1
        return _txn


def build_request(klass: int, cmd: int, payload: bytes, txn: int) -> bytes:
    """64-byte feature report for the whitelisted battery GET."""
    if (klass, cmd, bytes(payload)) not in ALLOWED_REQUESTS:
        raise ValueError(f"request {klass:02x}/{cmd:02x}/{bytes(payload).hex()} is not allowed")
    b = bytearray(REPORT_LEN)
    b[0] = REPORT_ID
    b[2] = txn & 0xFF
    b[6] = len(payload)
    b[7] = klass
    b[8] = cmd
    b[9:9 + len(payload)] = payload
    x = 0
    for v in b[3:62]:
        x ^= v
    b[62] = x
    return bytes(b)


def parse_reply(buf: bytes | None, txn: int) -> tuple[int, bytes] | None:
    """(status, data) when buf answers the battery GET with `txn`; None for any other report."""
    if not buf or len(buf) != REPORT_LEN:
        return None
    if buf[0] != REPORT_ID or buf[2] != txn or buf[7] != CLASS_POWER or buf[8] != CMD_GET:
        return None
    n = buf[6]
    if 9 + n > 62:
        return None
    return buf[1], bytes(buf[9:9 + n])


def _expired(deadline: float, cancel: threading.Event | None) -> bool:
    return (cancel is not None and cancel.is_set()) or time.monotonic() >= deadline


def _query_battery(h, deadline: float, cancel: threading.Event | None) -> int | None:
    """Send the battery GET and poll for the matching reply. None = no valid level."""
    txn = next_txn()
    pkt = build_request(CLASS_POWER, CMD_GET, PAYLOAD_BATTERY, txn)
    log.debug("razer-t3 request %s", pkt[:12].hex(" "))
    if _expired(deadline, cancel) or not h.set_feature(pkt):
        return None
    for _ in range(MAX_POLLS):
        time.sleep(POLL_S)
        if _expired(deadline, cancel):
            return None
        raw = h.get_feature(REPORT_ID, REPORT_LEN)
        if raw:
            log.debug("razer-t3 response %s", bytes(raw[:12]).hex(" "))
        parsed = parse_reply(raw, txn)
        if parsed is None:
            continue
        status, data = parsed
        if status in STATUS_BUSY:
            continue
        if status != STATUS_OK:
            return None
        if len(data) < 2 or data[1] == 0xFF or data[1] > 100:
            return None
        return int(data[1])
    return None


def _matches_collection(info) -> bool:
    return (info.vid == RAZER_VID and info.pid in (DONGLE_PID, WIRED_PID)
            and info.usage_page == USAGE_PAGE and info.usage == USAGE
            and info.feat_len == FEATURE_LEN)


def _open(handle_factory, info):
    try:
        return handle_factory(info.path, in_len=info.in_len, feature_only=True)
    except OSError:
        return handle_factory(info.path, in_len=info.in_len)


def _read_one(info, deadline: float, cancel, handle_factory) -> Device | None:
    with _open(handle_factory, info) as h:
        battery = _query_battery(h, deadline, cancel)
    if battery is None:
        return None
    return Device(id=DEVICE_ID, name=DEVICE_NAME, kind="headset", battery=battery, connected=True,
                  charging=False, link="2.4ghz" if info.pid == DONGLE_PID else "usb", source="hid")


def read(infos, deadline: float, cancel: threading.Event | None = None,
         handle_factory=None) -> list[Device]:
    """Read the BlackShark V3 X Xbox (dongle first, then cable). Never raises."""
    try:
        if handle_factory is None:
            from .hid_win import HidHandle
            handle_factory = HidHandle
        cands = sorted((x for x in infos if _matches_collection(x)),
                       key=lambda x: (x.pid != DONGLE_PID, x.path))
        for i in cands:
            if _expired(deadline, cancel):
                break
            try:
                dev = _read_one(i, min(deadline, time.monotonic() + DEVICE_BUDGET_S), cancel,
                                handle_factory)
            except Exception:
                log.debug("razer-t3 read failed for %04x", i.pid, exc_info=True)
                continue
            if dev is not None:
                return [dev]
    except Exception:
        log.debug("razer-t3 read failed", exc_info=True)
    return []
