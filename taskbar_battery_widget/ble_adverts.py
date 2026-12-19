"""Passive BLE advertisement listener for Google Fast Pair battery data (beta, read-only).

One passive `BluetoothLEAdvertisementWatcher` keeps the latest parsed battery of every advertiser,
keyed by its 48-bit address. It never connects, pairs or writes, never logs or stores an address, and
never raises into the app. WinRT is imported lazily so the module (and its tests) work without it.
"""
from __future__ import annotations

import dataclasses
import logging
import re
import threading
import time

from . import fastpair

log = logging.getLogger(__name__)

MAX_AGE_S = 600.0          # entries older than this are dropped
FRESH_S = 120.0            # an entry must be at least this recent to be shown
_AD_SERVICE_DATA_16 = 0x16


def address_to_int(value) -> int | None:
    """"AA:BB:CC:DD:EE:FF" / "aabbccddeeff" / int -> int; None when it is not a 48-bit address."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value < 1 << 48 else None
    s = re.sub(r"[^0-9a-fA-F]", "", str(value or ""))
    return int(s, 16) if len(s) == 12 else None


class AdvertStore:
    """address -> (monotonic timestamp, Parts), thread safe, with an injectable clock."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._data: dict[int, tuple[float, fastpair.Parts]] = {}

    def record(self, address: int, service_data: bytes) -> bool:
        parts = fastpair.parse_service_data(service_data)
        if parts is None:
            return False
        now = self._clock()
        with self._lock:
            self._data[address] = (now, parts)
            self._prune(now)
        return True

    def _prune(self, now: float) -> None:
        for k in [k for k, (ts, _p) in self._data.items() if now - ts > MAX_AGE_S]:
            del self._data[k]

    def get(self, address, max_age: float = FRESH_S):
        a = address_to_int(address)
        if a is None:
            return None
        now = self._clock()
        with self._lock:
            self._prune(now)
            ent = self._data.get(a)
        if ent is None or now - ent[0] > max_age:
            return None
        return ent[1]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class _WinRtWatcher:
    """Thin passive watcher; `on_advert(address:int, service_data:bytes)` is called per 0xFE2C section."""

    def __init__(self, on_advert):
        self._on_advert = on_advert
        self._w = None
        self._token = None

    def start(self) -> None:
        from winrt.windows.devices.bluetooth.advertisement import (
            BluetoothLEAdvertisementWatcher, BluetoothLEScanningMode)
        w = BluetoothLEAdvertisementWatcher()
        w.scanning_mode = BluetoothLEScanningMode.PASSIVE
        self._token = w.add_received(self._received)
        self._w = w
        w.start()

    def stop(self) -> None:
        w, self._w = self._w, None
        if w is None:
            return
        try:
            w.stop()
        except Exception:
            log.debug("advert watcher stop failed", exc_info=True)
        try:
            if self._token is not None:
                w.remove_received(self._token)
        except Exception:
            log.debug("advert watcher remove_received failed", exc_info=True)
        self._token = None

    def _received(self, _sender, args) -> None:
        try:
            from winrt.windows.storage.streams import DataReader
            for sec in args.advertisement.data_sections:
                if sec.data_type != _AD_SERVICE_DATA_16:
                    continue
                buf = sec.data
                reader = DataReader.from_buffer(buf)
                raw = bytearray(buf.length)
                reader.read_bytes(raw)
                self._on_advert(int(args.bluetooth_address), bytes(raw))
        except Exception:
            log.debug("advert callback failed", exc_info=True)


class AdvertListener:
    """start()/stop() are idempotent; failures are logged at debug and never propagate."""

    def __init__(self, store: AdvertStore | None = None, watcher_factory=_WinRtWatcher):
        self.store = store or AdvertStore()
        self._factory = watcher_factory
        self._watcher = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._watcher is not None

    def start(self) -> None:
        with self._lock:
            if self._watcher is not None:
                return
            try:
                w = self._factory(self.store.record)
                w.start()
                self._watcher = w
                log.debug("Fast Pair advert watcher started")
            except Exception:
                log.debug("Fast Pair advert watcher could not start", exc_info=True)

    def stop(self) -> None:
        with self._lock:
            w, self._watcher = self._watcher, None
        if w is not None:
            try:
                w.stop()
            except Exception:
                log.debug("Fast Pair advert watcher stop failed", exc_info=True)
            log.debug("Fast Pair advert watcher stopped")
        self.store.clear()


_listener = AdvertListener()


def set_enabled(enabled: bool) -> None:
    """Start the shared listener when `enabled` (beta readers AND Bluetooth source), else stop it."""
    if enabled:
        _listener.start()
    elif _listener.running or len(_listener.store):
        _listener.stop()


def stop() -> None:
    _listener.stop()


def apply(devices, store: AdvertStore | None = None, max_age: float = FRESH_S) -> list:
    """Copy of `devices` where Bluetooth devices with a fresh Fast Pair entry get its battery/parts."""
    store = store or _listener.store
    out = []
    for d in devices:
        try:
            if getattr(d, "link", "bluetooth") == "bluetooth":
                parts = store.get(d.address, max_age)
                if parts is not None:
                    battery, charging = fastpair.summary(parts)
                    if battery is not None:
                        d = dataclasses.replace(d, battery=battery, charging=charging, parts=parts)
        except Exception:
            log.debug("Fast Pair merge failed", exc_info=True)
        out.append(d)
    return out
