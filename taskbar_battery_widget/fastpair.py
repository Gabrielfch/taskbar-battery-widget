"""Google Fast Pair "battery notification" parser (pure, no WinRT, no I/O).

Earbuds that implement Fast Pair broadcast, while paired, a "not discoverable" advertisement carrying
Service Data for the 16-bit UUID 0xFE2C (AD type 0x16):

    2C FE | flags | field* ...         (flags: bits 7-5 version = 0, the rest reserved)
    field = 0bLLLLTTTT + LLLL bytes     (type 0/2 account key filter, 1 salt, 3/4 battery)

Battery field (type 3 = show UI, 4 = hide UI), 3 bytes: left, right, case; each byte 0bSVVVVVVV where
S = charging and V = 0..100 percent or 0x7F for unknown. Discoverable-mode adverts only carry a 3-byte
model id (no flags byte) and no battery. See
https://developers.google.com/nearby/fast-pair/specifications/extensions/batterynotification
"""
from __future__ import annotations

from typing import NamedTuple, Optional

SERVICE_UUID = 0xFE2C
_UUID_LE = bytes((SERVICE_UUID & 0xFF, SERVICE_UUID >> 8))
_UNKNOWN = 0x7F

Part = tuple          # (percent | None, charging)


class Parts(NamedTuple):
    """Battery of the three components, each (percent or None, charging)."""
    left: tuple
    right: tuple
    case: tuple


def _part(byte: int):
    """(percent|None, charging) for one battery byte; raises ValueError for 101..126."""
    value, charging = byte & 0x7F, bool(byte & 0x80)
    if value == _UNKNOWN:
        return (None, False)
    if value > 100:
        raise ValueError(value)
    return (value, charging)


def parse_service_data(data: bytes) -> Optional[Parts]:
    """Parse the Service Data of AD type 0x16 (starting with the UUID bytes ``2C FE``).

    Returns None when there is no usable battery information. Never raises.
    """
    try:
        raw = bytes(data)
        if len(raw) < 4 or raw[:2] != _UUID_LE:
            return None
        payload = raw[2:]
        if len(payload) == 3:               # discoverable mode: model id only
            return None
        if payload[0] >> 5 != 0:            # unknown format version
            return None
        i, n = 1, len(payload)
        battery = None
        while i < n:
            head = payload[i]
            length, ftype = head >> 4, head & 0x0F
            i += 1
            if i + length > n:              # overflow: stop, keep what we have
                break
            if ftype in (3, 4) and length == 3 and battery is None:
                battery = payload[i:i + 3]
            i += length
        if battery is None:
            return None
        parts = Parts(*(_part(b) for b in battery))
        if all(p[0] is None for p in parts):
            return None
        return parts
    except Exception:
        return None


def summary(parts: Parts) -> tuple:
    """(battery, charging): lowest known bud level (else the case), charging if any bud charges."""
    buds = [p for p in (parts.left, parts.right) if p[0] is not None]
    if buds:
        return min(p[0] for p in buds), any(p[1] for p in buds)
    if parts.case[0] is not None:
        return parts.case[0], False
    return None, False
