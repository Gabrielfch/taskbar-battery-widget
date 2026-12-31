"""Battery reader for Compx mice: LAMZU Atlantis, Thorn and Maya, and Scyrox V6 (beta).

LAMZU: ``3554:F50F`` (the mouse on its cable), ``3554:F50D`` (1K receiver) and ``3554:F510`` (4K
receiver). The Maya X and later models use other ids and another protocol: not handled here.
Scyrox V6: ``3554:F5F6`` (cable) and ``3554:F5F7`` ("SCYROX 8K Dongle"). Both brands speak the same
protocol; a cable and a receiver are only ever taken as one mouse within the same brand.

Protocol (Compx "report 8", vendor collection usage page ``0xFF02`` usage ``0x0002``, 17-byte input and
output reports, report id included; the bytes of a valid frame add up to ``0x55`` mod 256):

* request ``08 04 00 .. 00 49``;
* reply   ``08 04 <status> 00 00 <len> <level> <state> <mV hi> <mV lo> .. <checksum>``: level in %,
  state 0 = discharging, 1 = charging, 2 = full.

The declared length may be 2 although the voltage follows, so it is not used to validate the reply.
A sleeping mouse does not answer through its receiver: no reading, and the cached level is kept.

That one read request is the only frame that can ever be sent: on the same channel other commands write
the mouse's flash. Protocol facts from public documentation (MIT-licensed lavandiI/lamzu-battery and the
published hardware captures of a Maya on its cable; protocol notes of HeyOkay/HaloBattery for the Scyrox
V6); this is an independent implementation.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from .hid_win import path_hash
from .models import Device
from .naming import sanitize_name

log = logging.getLogger(__name__)

COMPX_VID = 0x3554


@dataclass(frozen=True)
class Brand:
    cable: int
    receivers: tuple[int, ...]
    name: str               # shown when the product string says nothing about the mouse


BRANDS = (
    Brand(0xF50F, (0xF50D, 0xF510), "LAMZU mouse"),
    Brand(0xF5F6, (0xF5F7,), "SCYROX mouse"),
)
PIDS = tuple(pid for b in BRANDS for pid in (b.cable, *b.receivers))

USAGE_PAGE, USAGE = 0xFF02, 0x0002
REPORT_LEN = 17
REPORT_ID, CMD_BATTERY = 0x08, 0x04
STATE_CHARGING = 1
DEVICE_BUDGET_S = 0.8
REPLY_WAIT_S = 0.5
SAME_MOUSE_TOLERANCE = 15       # points between the cable and the receiver readings of one mouse

BATTERY_REQUEST = bytes([REPORT_ID, CMD_BATTERY]) + bytes(REPORT_LEN - 3) + b"\x49"
ALLOWED_REQUESTS = frozenset({BATTERY_REQUEST})

_absorbed_ids: frozenset[str] = frozenset()     # cable entry merged into the receiver one by the latest read
_logged: set[str] = set()                       # interfaces whose first reply (or silence) was already logged


def take_absorbed_ids() -> frozenset[str]:
    """Ids of cable entries merged into the receiver entry by the latest `read`."""
    return _absorbed_ids


def parse_reply(buf: bytes | None) -> tuple[int, bool] | None:
    """(level, charging) of a valid battery reply; None for anything else, level 0 included."""
    if not buf or len(buf) < REPORT_LEN:
        return None
    b = bytes(buf[:REPORT_LEN])
    if b[0] != REPORT_ID or b[1] != CMD_BATTERY or b[2] != 0 or sum(b) & 0xFF != 0x55:
        return None
    if b == BATTERY_REQUEST or not 1 <= b[6] <= 100 or b[7] > 2:
        return None
    return b[6], b[7] == STATE_CHARGING


def _send(h, req: bytes, timeout_ms: int) -> bool:
    if req not in ALLOWED_REQUESTS:
        raise ValueError("request is not allowed")
    return h.write(req, timeout_ms=timeout_ms)


def _stopped(deadline: float, cancel) -> bool:
    return cancel is not None and cancel.is_set() or time.monotonic() >= deadline


def _log_first(info, raw: bytes | None) -> None:
    key = f"{path_hash(info.path)}:{raw is not None}"      # a sleeping mouse must not hide its first reply
    if key not in _logged:
        _logged.add(key)
        log.info("lamzu: %04x first battery reply: %s", info.pid, raw.hex(" ") if raw else "none")


def _log_failure(info, what) -> None:
    key = f"{path_hash(info.path)}:failed"
    if key not in _logged:
        _logged.add(key)
        log.info("lamzu: %04x could not be read: %s", info.pid, what)


def _query(info, deadline: float, cancel, handle_factory) -> tuple[int, bool] | None:
    with handle_factory(info.path, in_len=info.in_len) as h:
        h.drain()
        left = int((deadline - time.monotonic()) * 1000)
        if _stopped(deadline, cancel) or left <= 0:
            return None
        if not _send(h, BATTERY_REQUEST, min(500, left)):
            _log_failure(info, "the request could not be written")
            return None
        end = min(deadline, time.monotonic() + REPLY_WAIT_S)
        while not _stopped(end, cancel):
            left = int((end - time.monotonic()) * 1000)
            raw = h.read(timeout_ms=max(1, min(100, left)))
            if raw and raw[0] == REPORT_ID and len(raw) > 1 and raw[1] == CMD_BATTERY:
                _log_first(info, bytes(raw[:REPORT_LEN]))
            res = parse_reply(raw)
            if res is not None:
                return res
        if cancel is None or not cancel.is_set():
            _log_first(info, None)
    return None


def _collection_ok(i) -> bool:
    return (i.vid == COMPX_VID and i.pid in PIDS and i.usage_page == USAGE_PAGE and i.usage == USAGE
            and i.in_len == REPORT_LEN and i.out_len == REPORT_LEN)


def _name(info, default: str) -> str:
    name = sanitize_name(getattr(info, "product", "") or "")
    return name if name and "receiver" not in name.lower() and "dongle" not in name.lower() else default


def _device(info, res: tuple[int, bool], brand: Brand) -> Device:
    return Device(id=f"lamzu:{info.pid:04x}", name=_name(info, brand.name), kind="mouse", battery=res[0],
                  charging=res[1], connected=True, link="usb" if info.pid == brand.cable else "2.4ghz",
                  source="hid")


def read(infos, deadline: float, cancel: threading.Event | None = None,
         handle_factory=None) -> list[Device]:
    """Read every supported cable / receiver in `infos` (beta). Never raises.

    A cable and one receiver of the same brand are taken as the same mouse when the receiver does not
    answer (its mouse is on the cable) or answers a similar level: the receiver entry is kept (alias, icon
    and history), with the level and the charging state read over the cable.
    """
    global _absorbed_ids
    _absorbed_ids = frozenset()
    try:
        if handle_factory is None:
            from .hid_win import HidHandle
            handle_factory = HidHandle
        first: dict[int, object] = {}           # one collection per id
        for i in sorted((x for x in infos or () if _collection_ok(x)), key=lambda x: x.path):
            first.setdefault(i.pid, i)
        out: list[Device] = []
        absorbed: set[str] = set()
        for brand in BRANDS:
            receivers = [first[p] for p in brand.receivers if p in first]
            read_: dict[int, tuple[int, bool]] = {}
            for i in ([first[brand.cable]] if brand.cable in first else []) + receivers:
                if _stopped(deadline, cancel):
                    break
                try:
                    res = _query(i, min(deadline, time.monotonic() + DEVICE_BUDGET_S), cancel, handle_factory)
                except Exception as e:
                    log.debug("lamzu read failed for %04x", i.pid, exc_info=True)
                    _log_failure(i, type(e).__name__)
                    continue
                if res is not None:
                    read_[i.pid] = res
            cable = read_.get(brand.cable)
            if cable is not None and len(receivers) == 1:
                other = read_.get(receivers[0].pid)
                if other is None or abs(other[0] - cable[0]) <= SAME_MOUSE_TOLERANCE:
                    absorbed.add(f"lamzu:{brand.cable:04x}")
                    out.append(_device(receivers[0], cable, brand))
                    continue
            out += [_device(first[pid], res, brand) for pid, res in read_.items()]
        _absorbed_ids = frozenset(absorbed)
        return out
    except Exception:
        log.debug("lamzu scan failed", exc_info=True)
        return []
