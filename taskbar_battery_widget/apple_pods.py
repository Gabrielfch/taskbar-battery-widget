"""Apple "proximity pairing" advertisement parser for AirPods / Beats (pure, no WinRT, no I/O).

Nearby AirPods / Beats broadcast a passive BLE advertisement with Manufacturer Specific Data (AD type 0xFF)
for Apple (company id 0x004C, bytes ``4C 00``). The Apple payload that follows (offsets below) is:

    p[0] = 0x07 (proximity pairing)   p[1] = length (0x19 typical)   p[2] = prefix (0x01 paired)
    p[3:5] = model id, LITTLE endian p[5] = status byte (bit 0x20 set: pod nibbles are not swapped)
    p[6] = pod battery nibbles        p[7] = case battery (low nibble) | charging flags (high nibble)
    p[8] = lid open counter, the rest is encrypted (both ignored)

Battery nibble: 0..10 = value * 10 percent (10 % steps), 0xF unknown; 11..14 are treated as unknown.
The data is UNAUTHENTICATED (anyone can broadcast it) and only receive-side facts are used here.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from .fastpair import Parts

APPLE_COMPANY_ID = 0x004C
_TYPE_PROXIMITY = 0x07
_MIN_LENGTH = 9
_MIN_PAYLOAD = 8            # bytes needed up to and including p[7]

MODELS: dict[int, str] = {
    0x2002: "AirPods 1",
    0x200F: "AirPods 2",
    0x2013: "AirPods 3",
    0x2019: "AirPods 4",
    0x201B: "AirPods 4 (ANC)",
    0x200E: "AirPods Pro",
    0x2014: "AirPods Pro 2",
    0x2024: "AirPods Pro 2 (USB-C)",
    0x200A: "AirPods Max",
    0x201F: "AirPods Max (USB-C)",
    0x2003: "Powerbeats3",
    0x200B: "Powerbeats Pro",
    0x2006: "Beats Solo3",
    0x2009: "Beats Studio3",
    0x2005: "BeatsX",
    0x2010: "Beats Flex",
    0x2011: "Beats Studio Buds",
    0x2012: "Beats Fit Pro",
    0x2016: "Beats Studio Buds+",
    0x2017: "Beats Studio Pro",
    0x201D: "Powerbeats Pro 2",
}

# Single-unit headphones: only one level is meaningful. The first known of the two pod nibbles is reported
# as `left`; right and case stay unknown.
SINGLE = frozenset({0x200A, 0x201F, 0x2006, 0x2009, 0x2017})


class ApplePods(NamedTuple):
    model: int
    model_name: Optional[str]
    parts: Parts


_NONE = (None, False)


def _level(nibble: int) -> Optional[int]:
    return nibble * 10 if 0 <= nibble <= 10 else None


def parse_manufacturer_data(company_id: int, data: bytes) -> Optional[ApplePods]:
    """Parse the Apple payload (the bytes AFTER the ``4C 00`` company id). None when unusable; never raises."""
    try:
        if company_id != APPLE_COMPANY_ID:
            return None
        p = bytes(data)
        if len(p) < _MIN_PAYLOAD or p[0] != _TYPE_PROXIMITY or p[1] < _MIN_LENGTH:
            return None
        model = p[3] | (p[4] << 8)       # little endian on air: 0E 20 -> 0x200E (AirPods Pro)
        status, pods, tail = p[5], p[6], p[7]
        flipped = not (status & 0x20)
        hi, lo = pods >> 4, pods & 0x0F
        left_n, right_n = (hi, lo) if flipped else (lo, hi)
        flags = tail >> 4
        charge_l = bool(flags & (0b10 if flipped else 0b01))
        charge_r = bool(flags & (0b01 if flipped else 0b10))
        charge_c = bool(flags & 0b100)
        left, right = _level(left_n), _level(right_n)
        case = _level(tail & 0x0F)
        if model in SINGLE:
            if left is not None:
                parts = Parts((left, charge_l), _NONE, _NONE)
            elif right is not None:
                parts = Parts((right, charge_r), _NONE, _NONE)
            else:
                return None
        else:
            parts = Parts((left, charge_l) if left is not None else _NONE,
                          (right, charge_r) if right is not None else _NONE,
                          (case, charge_c) if case is not None else _NONE)
            if all(x[0] is None for x in parts):
                return None
        return ApplePods(model, MODELS.get(model), parts)
    except Exception:
        return None


def name_family(name) -> Optional[str]:
    """Coarse family of a device or model name: "airpods max", "airpods pro", "airpods", "powerbeats",
    "beats" or None. Used to match an advert to a paired device by name."""
    try:
        s = str(name or "").lower()
    except Exception:
        return None
    if re.search(r"\bpower[\s_-]*beats\d*(?![a-z])", s):
        return "powerbeats"
    if re.search(r"\bbeats(?:x)?\b", s):
        return "beats"
    m = re.search(r"\bair[\s_-]*pods(?![a-z])(?:[\s_-]*(max|pro)\b)?", s)
    if m:
        return "airpods " + m.group(1) if m.group(1) else "airpods"
    return None


def family_matches(device_family: Optional[str], model_family: Optional[str]) -> bool:
    """A device named with a family accepts adverts of that family; a plain "AirPods ..." name (often
    renamed, e.g. "AirPods de Ana") also accepts AirPods Pro / Max adverts."""
    if device_family is None or model_family is None:
        return False
    if device_family == model_family:
        return True
    return device_family == "airpods" and model_family.startswith("airpods")
