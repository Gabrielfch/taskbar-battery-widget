"""Passive BLE advertisement listener for Google Fast Pair battery data (beta, read-only).

One passive `BluetoothLEAdvertisementWatcher` keeps the latest parsed battery of every advertiser,
keyed by its 48-bit address. It never connects, pairs or writes, never logs or stores an address, and
never raises into the app. Adverts are UNAUTHENTICATED: anyone nearby can forge a Fast Pair frame for a
paired device's address, so the parsed parts are only a hint (hence the allow-set, cap and throttled prune
below). WinRT is imported lazily so the module (and its tests) work without it.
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
MAX_ENTRIES = 64           # hard cap of stored adverts (oldest evicted)
PRUNE_EVERY_S = 5.0        # expiry sweep at most this often
RESTART_MIN_S = 60.0       # minimum spacing between watcher (re)start attempts
_FAST_PAIR_UUID_LE = b"\x2c\xfe"
_STATUS_DEAD = (2, 3, 4)   # Stopping, Stopped, Aborted


LOW32 = 0xFFFFFFFF


def address_to_int(value) -> int | None:
    """"AA:BB:CC:DD:EE:FF" / "aabbccddeeff" / int -> int; None when it is not a 48-bit address."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value < 1 << 48 else None
    s = re.sub(r"[^0-9a-fA-F]", "", str(value or ""))
    return int(s, 16) if len(s) == 12 else None


class AdvertStore:
    """address -> (monotonic timestamp, Parts), thread safe, with an injectable clock.

    Only addresses in the allow-set (paired Bluetooth devices, see `set_allowed`) are kept; with an empty
    allow-set nothing is recorded. The store holds at most MAX_ENTRIES and prunes at most every PRUNE_EVERY_S.

    Some earbuds (e.g. Redmi Buds 6 Active) pair over Classic but advertise from an LE address that keeps the
    low 32 bits of the Classic one and changes the top 16. An advert whose address is not paired is therefore
    attributed to the paired address with the same low 32 bits, when exactly one paired address has them;
    entries are always keyed by the paired address.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._data: dict[int, tuple[float, fastpair.Parts]] = {}
        self._allowed: frozenset[int] = frozenset()
        self._low32: dict[int, int] = {}
        self._last_prune = float("-inf")

    def set_allowed(self, addresses) -> None:
        allowed = frozenset(a for a in (address_to_int(x) for x in addresses) if a is not None)
        low: dict[int, int] = {}
        clash: set[int] = set()
        for a in allowed:
            k = a & LOW32
            if k in low:
                clash.add(k)
            low[k] = a
        low32 = {k: v for k, v in low.items() if k not in clash}
        with self._lock:
            self._allowed = allowed
            self._low32 = low32
            for k in [k for k in self._data if k not in allowed]:
                del self._data[k]

    def _resolve(self, address: int) -> int | None:
        if address in self._allowed:
            return address
        return self._low32.get(address & LOW32)

    def record(self, address: int, service_data: bytes) -> bool:
        address = self._resolve(address)         # cheap check first (dict/frozenset swaps are atomic)
        if address is None:
            return False
        parts = fastpair.parse_service_data(service_data)
        if parts is None:
            return False
        now = self._clock()
        with self._lock:
            if address not in self._allowed:
                return False
            self._prune(now)
            if address not in self._data:
                while len(self._data) >= MAX_ENTRIES:
                    oldest = min(self._data, key=lambda k: self._data[k][0])
                    del self._data[oldest]
            self._data[address] = (now, parts)
        return True

    def _prune(self, now: float) -> None:
        if now - self._last_prune < PRUNE_EVERY_S:
            return
        self._last_prune = now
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
        self._stopped_token = None
        self._stopped = False

    @property
    def alive(self) -> bool:
        """False once WinRT stopped/aborted the watcher (radio off, airplane mode, sleep/resume)."""
        w = self._w
        if w is None or self._stopped:
            return False
        try:
            return int(w.status) not in _STATUS_DEAD
        except Exception:
            return True

    @staticmethod
    def _apply_filter(w) -> None:
        """Only Service Data (AD 0x16) starting with the Fast Pair UUID reaches Python; best effort."""
        try:
            from winrt.windows.devices.bluetooth.advertisement import BluetoothLEAdvertisementBytePattern
            pattern = BluetoothLEAdvertisementBytePattern()
            pattern.data_type = _AD_SERVICE_DATA_16
            pattern.offset = 0
            pattern.data = _FAST_PAIR_UUID_LE
            w.advertisement_filter.byte_patterns.append(pattern)
        except Exception:
            log.debug("advert watcher filter unavailable; filtering in Python only", exc_info=True)

    def start(self) -> None:
        from winrt.windows.devices.bluetooth.advertisement import (
            BluetoothLEAdvertisementWatcher, BluetoothLEScanningMode)
        w = BluetoothLEAdvertisementWatcher()
        w.scanning_mode = BluetoothLEScanningMode.PASSIVE
        self._apply_filter(w)
        self._stopped = False
        self._token = w.add_received(self._received)
        self._w = w
        try:
            try:
                self._stopped_token = w.add_stopped(self._on_stopped)
            except Exception:
                log.debug("advert watcher add_stopped failed", exc_info=True)
            w.start()
        except Exception:
            self.stop()
            raise

    def _on_stopped(self, _sender, _args) -> None:
        self._stopped = True

    def stop(self) -> None:
        w, self._w = self._w, None
        if w is None:
            return
        try:
            w.stop()
        except Exception:
            log.debug("advert watcher stop failed", exc_info=True)
        for remove, token in ((w.remove_received, self._token), (w.remove_stopped, self._stopped_token)):
            try:
                if token is not None:
                    remove(token)
            except Exception:
                log.debug("advert watcher remove handler failed", exc_info=True)
        self._token = self._stopped_token = None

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
    """start()/stop() are idempotent; failures are logged at debug and never propagate.

    A watcher that WinRT stopped/aborted is no longer `running`; the next start() replaces it, but start
    attempts after a death or failure are spaced RESTART_MIN_S apart.
    """

    def __init__(self, store: AdvertStore | None = None, watcher_factory=_WinRtWatcher,
                 clock=time.monotonic):
        self.store = store if store is not None else AdvertStore()
        self._factory = watcher_factory
        self._clock = clock
        self._watcher = None
        self._last_attempt: float | None = None
        self._lock = threading.Lock()

    @property
    def has_watcher(self) -> bool:
        return self._watcher is not None

    @property
    def running(self) -> bool:
        w = self._watcher
        return w is not None and bool(getattr(w, "alive", True))

    def start(self) -> None:
        with self._lock:
            now = self._clock()
            if self._watcher is not None:
                if getattr(self._watcher, "alive", True):
                    return
                if self._last_attempt is not None and now - self._last_attempt < RESTART_MIN_S:
                    return
                dead, self._watcher = self._watcher, None
                try:
                    dead.stop()
                except Exception:
                    log.debug("Fast Pair dead watcher cleanup failed", exc_info=True)
            elif self._last_attempt is not None and now - self._last_attempt < RESTART_MIN_S:
                return
            self._last_attempt = now
            w = None
            try:
                w = self._factory(self.store.record)
                w.start()
                self._watcher = w
                log.debug("Fast Pair advert watcher started")
            except Exception:
                log.debug("Fast Pair advert watcher could not start", exc_info=True)
                if w is not None:
                    try:
                        w.stop()
                    except Exception:
                        log.debug("Fast Pair watcher cleanup failed", exc_info=True)

    def stop(self) -> None:
        with self._lock:
            w, self._watcher = self._watcher, None
            self._last_attempt = None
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
    elif _listener.has_watcher or len(_listener.store):
        _listener.stop()


def stop() -> None:
    _listener.stop()


def apply(devices, store: AdvertStore | None = None, max_age: float = FRESH_S) -> list:
    """Copy of `devices` where Bluetooth devices with a fresh Fast Pair entry get its battery/parts."""
    if store is None:
        store = _listener.store
    devices = list(devices)
    try:
        store.set_allowed(d.address for d in devices
                          if getattr(d, "link", "bluetooth") == "bluetooth" and getattr(d, "address", None))
    except Exception:
        log.debug("Fast Pair allow-set update failed", exc_info=True)
    out = []
    for d in devices:
        try:
            if getattr(d, "link", "bluetooth") == "bluetooth" and getattr(d, "connected", False):
                parts = store.get(d.address, max_age)
                if parts is not None:
                    battery, charging = fastpair.summary(parts)
                    if battery is not None:
                        d = dataclasses.replace(d, battery=battery, charging=charging, parts=parts)
        except Exception:
            log.debug("Fast Pair merge failed", exc_info=True)
        out.append(d)
    return out
