"""Passive BLE advertisement listeners for earbuds battery data (beta, read-only).

Two sources, each with its own passive `BluetoothLEAdvertisementWatcher`:

* Google Fast Pair (AdvertStore): matched by the 48-bit address of a paired device. Runs while the beta
  readers and the Bluetooth source are on. Adverts from an unrelated (rotating private) address go to
  ProximityStore, which is armed only while exactly the situation "a connected headset got no address match"
  exists and then picks the strongest nearby advert (heuristic, same ideas as AppleStore).
* Apple AirPods / Beats proximity pairing (AppleStore): matched heuristically by name family and signal
  strength, because AirPods advertise from a rotating random address. Runs ONLY while a connected
  AirPods/Beats-named device exists (`set_armed`), and only sees Apple manufacturer data (`4C 00 07`).

Neither watcher connects, pairs, requests a scan response or writes; neither logs or stores an address; they
never raise into the app. Adverts are UNAUTHENTICATED: anyone nearby can forge a frame, so the parsed parts
are only a hint (hence the allow-set, caps and throttled prune below). WinRT is imported lazily so the
module (and its tests) work without it.
"""
from __future__ import annotations

import dataclasses
import functools
import logging
import re
import threading
import time

from . import apple_pods, fastpair

log = logging.getLogger(__name__)

MAX_AGE_S = 600.0          # entries older than this are dropped
FRESH_S = 120.0            # an entry must be at least this recent to be shown
_AD_SERVICE_DATA_16 = 0x16
MAX_ENTRIES = 64           # hard cap of stored adverts (oldest evicted)
PRUNE_EVERY_S = 5.0        # expiry sweep at most this often
RESTART_MIN_S = 60.0       # minimum spacing between watcher (re)start attempts
_FAST_PAIR_UUID_LE = b"\x2c\xfe"
_AD_MANUFACTURER = 0xFF
_APPLE_PREFIX = b"\x4c\x00\x07"       # company id 0x004C (LE) + proximity pairing type
FAST_PAIR_SPEC = (_AD_SERVICE_DATA_16, _FAST_PAIR_UUID_LE)
APPLE_SPEC = (_AD_MANUFACTURER, _APPLE_PREFIX)
APPLE_MAX_AGE_S = 30.0     # Apple adverts rotate address, so keep them briefly
APPLE_MAX_ENTRIES = 32
APPLE_MIN_RSSI = -80       # dBm; weaker adverts are too far away to be "the" nearby set
APPLE_AMBIGUITY_DB = 6
APPLE_RSSI_ALPHA = 0.3     # exponential moving average weight of the newest RSSI sample
APPLE_HOLD_S = 15.0        # a pick is kept this long when the current one flickers to None
PROX_MAX_ENTRIES = 32
PROX_MAX_AGE_S = 30.0      # unmatched Fast Pair adverts are kept briefly
PROX_MIN_RSSI = -65        # dBm; general floor (roughly the same room / desk)
PROX_NO_LEVEL_MIN_RSSI = -60   # dBm; stricter floor when Windows reports no level to cross-check against
PROX_LEVEL_TOLERANCE = 10  # points; the advert must agree with the level Windows reports within this
PROX_AMBIGUITY_DB = 6
PROX_HOLD_S = 15.0
_FALLBACK_KINDS = ("headset", "earbuds", "headphones")
_MFR_MAX_BYTES = 32        # at most this many bytes of manufacturer data are copied out of WinRT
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

    def has_recent(self, address, max_age: float = MAX_AGE_S) -> bool:
        """True when the address (or the paired address it resolves to) has ANY entry younger than `max_age`."""
        a = address_to_int(address)
        if a is None:
            return False
        a = self._resolve(a)
        if a is None:
            return False
        now = self._clock()
        with self._lock:
            ent = self._data.get(a)
        return ent is not None and now - ent[0] <= max_age

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class AppleStore:
    """Recent Apple proximity adverts: address -> (timestamp, smoothed rssi, ApplePods). Thread safe, clock injectable.

    HEURISTIC, UNAUTHENTICATED, BETA. AirPods advertise from a rotating random address unrelated to the
    Classic address Windows paired, so there is no address match. `pick` instead takes the strongest recent
    advert (smoothed RSSI >= APPLE_MIN_RSSI dBm) whose model family is compatible with the paired device's
    name, merges adverts of the same set (each bud may advertise from its own address) and gives up (None)
    when a DIFFERENT set is within APPLE_AMBIGUITY_DB of it. Adverts of unknown models are only used when
    nothing else is nearby. The last pick per device is held for APPLE_HOLD_S so the value does not flicker.
    Nothing is recorded unless `set_armed(True)` was called (a connected Apple-named device exists), so the
    store stays empty for people without Apple earbuds. Addresses are never logged or persisted.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._data: dict[int, tuple[float, float, apple_pods.ApplePods]] = {}
        self._last: dict = {}                   # device key -> (timestamp, Parts)
        self._armed = False
        self._last_prune = float("-inf")

    def set_armed(self, armed: bool) -> None:
        with self._lock:
            self._armed = bool(armed)
            if not armed:
                self._data.clear()
                self._last.clear()

    @property
    def armed(self) -> bool:
        return self._armed

    def record(self, address: int, rssi: int, raw: bytes) -> bool:
        """`raw` is the whole AD 0xFF section: company id (2 bytes LE) + Apple payload."""
        if not self._armed or len(raw) < 3:
            return False
        try:
            rssi = int(rssi)
        except Exception:
            return False
        if rssi >= 0 or rssi <= -127:               # 0 / 127 / -127 mean "not available"
            return False
        pods = apple_pods.parse_manufacturer_data(raw[0] | (raw[1] << 8), raw[2:])
        if pods is None:
            return False
        now = self._clock()
        with self._lock:
            if not self._armed:
                return False
            self._prune(now)
            old = self._data.get(address)
            if old is None:
                while len(self._data) >= APPLE_MAX_ENTRIES:
                    oldest = min(self._data, key=lambda k: self._data[k][0])
                    del self._data[oldest]
                smooth = float(rssi)
            else:
                smooth = APPLE_RSSI_ALPHA * rssi + (1 - APPLE_RSSI_ALPHA) * old[1]
            self._data[address] = (now, smooth, pods)
        return True

    def _prune(self, now: float) -> None:
        if now - self._last_prune < PRUNE_EVERY_S:
            return
        self._last_prune = now
        for k in [k for k, v in self._data.items() if now - v[0] > APPLE_MAX_AGE_S]:
            del self._data[k]
        for k in [k for k, v in self._last.items() if now - v[0] > APPLE_HOLD_S]:
            del self._last[k]

    @staticmethod
    def _compatible(a, b) -> bool:
        """Same set: equal model and left/right levels equal where both are known (case/charging ignored)."""
        if a.model != b.model:
            return False
        for x, y in ((a.parts.left[0], b.parts.left[0]), (a.parts.right[0], b.parts.right[0])):
            if x is not None and y is not None and x != y:
                return False
        return True

    @staticmethod
    def _merge(best, others):
        """Strongest parts, with unknown components filled from the other adverts of the same set."""
        comps = list(best.parts)
        for o in others:
            for i, c in enumerate(o.parts):
                if comps[i][0] is None and c[0] is not None:
                    comps[i] = c
        return fastpair.Parts(*comps)

    def _choose(self, cands):
        """cands: [(rssi, ApplePods)] sorted strongest first. Parts, or None when a different set is as close."""
        best_rssi, best = cands[0]
        same = [best]
        for rssi, pods in cands[1:]:
            if best_rssi - rssi > APPLE_AMBIGUITY_DB:
                break
            if not self._compatible(best, pods):
                return None
            same.append(pods)
        return self._merge(best, same[1:])

    def pick(self, device_name, max_age: float = FRESH_S, key=None):
        """Parts for the paired device called `device_name`, or None when absent/ambiguous.

        `key` (the device id) enables the hold: when the answer drops to None only because of ambiguity or the
        signal threshold, the previous pick (at most APPLE_HOLD_S old) is returned instead."""
        fam = apple_pods.name_family(device_name)
        if fam is None:
            return None
        now = self._clock()
        with self._lock:
            self._prune(now)
            entries = list(self._data.values())
            held = self._last.get(key) if key is not None else None
        known, unknown, any_fresh = [], [], False
        for ts, rssi, pods in entries:
            if now - ts > max_age:
                continue
            mfam = apple_pods.name_family(pods.model_name) if pods.model_name else None
            if pods.model_name is not None and not apple_pods.family_matches(fam, mfam):
                continue                                  # another family: not this device, not a rival
            any_fresh = True
            if rssi < APPLE_MIN_RSSI:
                continue
            (known if pods.model_name is not None else unknown).append((rssi, pods))
        result = None
        if known:
            known.sort(key=lambda c: c[0], reverse=True)
            result = self._choose(known)
        elif unknown:
            others_known = any(
                now - ts <= max_age and rssi >= APPLE_MIN_RSSI and pods.model_name is not None
                for ts, rssi, pods in entries)
            if not others_known:
                unknown.sort(key=lambda c: c[0], reverse=True)
                if len(unknown) == 1:
                    result = unknown[0][1].parts
                else:
                    result = self._choose(unknown)
        with self._lock:
            if result is not None:
                if key is not None and self._armed:     # not after a concurrent set_armed(False)
                    self._last[key] = (now, result)
                return result
            if key is not None and not any_fresh:
                self._last.pop(key, None)
                return None
            if held is not None and now - held[0] <= APPLE_HOLD_S:
                return held[1]
        return None

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._last.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class ProximityStore:
    """Fast Pair adverts whose address does NOT resolve to a paired device: address -> (ts, rssi EMA, Parts).

    HEURISTIC, UNAUTHENTICATED, BETA. Most Fast Pair providers advertise from a rotating private address
    unrelated to the Classic one. When exactly one connected headset exists, `pick` returns the parts of the
    strongest fresh advert (smoothed RSSI >= PROX_MIN_RSSI) and gives up (None) when an incompatible reading
    (left/right differ, unknown = wildcard; case/charging ignored) is within PROX_AMBIGUITY_DB. The last pick
    per device is held PROX_HOLD_S while something fresh is still heard. Nothing is recorded unless armed.

    Consistency gate (any connected Classic headset is a candidate, so another device's adverts must not leak
    in): when Windows reports a level for the candidate, the advert's summary level must be within
    PROX_LEVEL_TOLERANCE points of it (charging may differ); when Windows reports none, the smoothed RSSI must
    be >= PROX_NO_LEVEL_MIN_RSSI. A rejected pick is neither shown nor held. The store is emptied whenever the
    single candidate changes (`set_candidate`).
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._data: dict[int, tuple[float, float, fastpair.Parts]] = {}
        self._last: dict = {}
        self._armed = False
        self._cand = None
        self._last_prune = float("-inf")

    def set_armed(self, armed: bool) -> None:
        with self._lock:
            self._armed = bool(armed)
            if not armed:
                self._data.clear()
                self._last.clear()
                self._cand = None

    def set_candidate(self, key) -> None:
        """Arm for the single candidate `key` (None disarms). A different key empties data and hold."""
        with self._lock:
            if key is None:
                self._armed = False
                self._data.clear()
                self._last.clear()
                self._cand = None
                return
            if key != self._cand:
                self._data.clear()
                self._last.clear()
                self._cand = key
            self._armed = True

    @property
    def armed(self) -> bool:
        return self._armed

    def record(self, address: int, rssi: int, service_data: bytes) -> bool:
        if not self._armed:                           # cheap gate before any parsing
            return False
        try:
            rssi = int(rssi)
        except Exception:
            return False
        if rssi >= 0 or rssi <= -127:               # 0 / 127 / -127 mean "not available"
            return False
        parts = fastpair.parse_service_data(service_data)
        if parts is None:
            return False
        now = self._clock()
        with self._lock:
            if not self._armed:
                return False
            self._prune(now)
            old = self._data.get(address)
            if old is None:
                while len(self._data) >= PROX_MAX_ENTRIES:
                    oldest = min(self._data, key=lambda k: self._data[k][0])
                    del self._data[oldest]
                smooth = float(rssi)
            else:
                smooth = APPLE_RSSI_ALPHA * rssi + (1 - APPLE_RSSI_ALPHA) * old[1]
            self._data[address] = (now, smooth, parts)
        return True

    def _prune(self, now: float) -> None:
        if now - self._last_prune < PRUNE_EVERY_S:
            return
        self._last_prune = now
        for k in [k for k, v in self._data.items() if now - v[0] > PROX_MAX_AGE_S]:
            del self._data[k]
        for k in [k for k, v in self._last.items() if now - v[0] > PROX_HOLD_S]:
            del self._last[k]

    @staticmethod
    def _compatible(a, b) -> bool:
        for x, y in ((a.left[0], b.left[0]), (a.right[0], b.right[0])):
            if x is not None and y is not None and x != y:
                return False
        return True

    def pick(self, max_age: float = FRESH_S, key=None, windows_battery=None):
        """Parts of the strongest nearby advert, or None when nothing fresh/strong, ambiguous or inconsistent.

        `windows_battery`: the level Windows reports for the device (int) or None; see the consistency gate."""
        now = self._clock()
        with self._lock:
            self._prune(now)
            entries = list(self._data.values())
            held = self._last.get(key) if key is not None else None
        fresh = [(rssi, parts) for ts, rssi, parts in entries if now - ts <= max_age]
        cands = sorted((c for c in fresh if c[0] >= PROX_MIN_RSSI), key=lambda c: c[0], reverse=True)
        result = None
        rejected = False
        if cands:
            best_rssi, best = cands[0]
            same, ok = [best], True
            for rssi, parts in cands[1:]:
                if best_rssi - rssi > PROX_AMBIGUITY_DB:
                    break
                if not self._compatible(best, parts):
                    ok = False
                    break
                same.append(parts)
            if ok:
                comps = list(best)
                for o in same[1:]:
                    for i, c in enumerate(o):
                        if comps[i][0] is None and c[0] is not None:
                            comps[i] = c
                result = fastpair.Parts(*comps)
                if isinstance(windows_battery, int) and not isinstance(windows_battery, bool):
                    level = fastpair.summary(result)[0]
                    rejected = level is None or abs(level - windows_battery) > PROX_LEVEL_TOLERANCE
                else:
                    rejected = best_rssi < PROX_NO_LEVEL_MIN_RSSI
                if rejected:
                    result = None
        with self._lock:
            if rejected:                              # inconsistent with Windows / too weak: no show, no hold
                if key is not None:
                    self._last.pop(key, None)
                return None
            if result is not None:
                if key is not None and self._armed:
                    self._last[key] = (now, result)
                return result
            if key is not None and not fresh:
                self._last.pop(key, None)
                return None
            if held is not None and now - held[0] <= PROX_HOLD_S:
                return held[1]
        return None

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._last.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class _WinRtWatcher:
    """Thin passive watcher; `on_advert(address:int, rssi:int, data:bytes)` is called per matching section.

    `spec` = (AD data type, byte prefix): the OS-side filter and a Python-side check use the same pair.
    `gate()` is checked first in every received event, before any buffer is read. With `require_filter` the
    watcher refuses to start when the OS-side filter cannot be applied (otherwise it would see every advert).
    """

    def __init__(self, on_advert, spec=FAST_PAIR_SPEC, gate=None, require_filter=False):
        self._on_advert = on_advert
        self._spec = spec
        self._gate = gate
        self._require_filter = require_filter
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

    def _apply_filter(self, w) -> bool:
        """Only sections of the spec's AD type starting with its prefix reach Python; best effort."""
        try:
            from winrt.windows.devices.bluetooth.advertisement import BluetoothLEAdvertisementBytePattern
            pattern = BluetoothLEAdvertisementBytePattern()
            data_type, prefix = self._spec
            pattern.data_type = data_type
            pattern.offset = 0
            pattern.data = prefix
            w.advertisement_filter.byte_patterns.append(pattern)
            return True
        except Exception:
            log.debug("advert watcher filter unavailable", exc_info=True)
            return False

    def start(self) -> None:
        from winrt.windows.devices.bluetooth.advertisement import (
            BluetoothLEAdvertisementWatcher, BluetoothLEScanningMode)
        w = BluetoothLEAdvertisementWatcher()
        w.scanning_mode = BluetoothLEScanningMode.PASSIVE
        if not self._apply_filter(w) and self._require_filter:
            log.debug("advert watcher not started: OS filter unavailable")
            raise RuntimeError("advert filter unavailable")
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
            if self._gate is not None and not self._gate():
                return
            from winrt.windows.storage.streams import DataReader
            data_type, prefix = self._spec
            for sec in args.advertisement.data_sections:
                if sec.data_type != data_type:
                    continue
                buf = sec.data
                reader = DataReader.from_buffer(buf)
                n = buf.length
                if data_type == _AD_MANUFACTURER:
                    n = min(n, _MFR_MAX_BYTES)
                raw = bytearray(n)
                reader.read_bytes(raw)
                raw = bytes(raw)
                if not raw.startswith(prefix):
                    continue
                self._on_advert(int(args.bluetooth_address), int(args.raw_signal_strength_in_dbm), raw)
        except Exception:
            log.debug("advert callback failed", exc_info=True)


class AdvertListener:
    """start()/stop() are idempotent; failures are logged at debug and never propagate.

    A watcher that WinRT stopped/aborted is no longer `running`; the next start() replaces it, but start
    attempts after a death or failure are spaced RESTART_MIN_S apart.
    """

    def __init__(self, store=None, watcher_factory=_WinRtWatcher, clock=time.monotonic,
                 callback=None, name: str = "Fast Pair"):
        """`callback(address, rssi, data)` defaults to the Fast Pair store (rssi ignored); an AppleStore
        needs an explicit callback (its `record` takes the rssi)."""
        self.store = store if store is not None else AdvertStore()
        self._name = name
        if callback is None and isinstance(self.store, AppleStore):
            raise ValueError("AppleStore needs an explicit callback")
        if callback is None:
            callback = lambda address, _rssi, data: self.store.record(address, data)  # noqa: E731
        self._callback = callback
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
                    log.debug("%s dead watcher cleanup failed", self._name, exc_info=True)
            elif self._last_attempt is not None and now - self._last_attempt < RESTART_MIN_S:
                return
            self._last_attempt = now
            w = None
            try:
                w = self._factory(self._callback)
                w.start()
                self._watcher = w
                log.debug("%s advert watcher started", self._name)
            except Exception:
                log.debug("%s advert watcher could not start", self._name, exc_info=True)
                if w is not None:
                    try:
                        w.stop()
                    except Exception:
                        log.debug("%s watcher cleanup failed", self._name, exc_info=True)

    def stop(self) -> None:
        with self._lock:
            w, self._watcher = self._watcher, None
            self._last_attempt = None
        if w is not None:
            try:
                w.stop()
            except Exception:
                log.debug("%s advert watcher stop failed", self._name, exc_info=True)
            log.debug("%s advert watcher stopped", self._name)
        self.store.clear()


_prox = ProximityStore()
_listener = AdvertListener(
    callback=lambda address, rssi, data: (_listener.store.record(address, data)
                                          or _prox.record(address, rssi, data)))
_apple_listener = AdvertListener(
    AppleStore(),
    functools.partial(_WinRtWatcher, spec=APPLE_SPEC, require_filter=True,
                      gate=lambda: _apple_listener.store.armed),
    callback=lambda address, rssi, data: _apple_listener.store.record(address, rssi, data), name="Apple")


def set_enabled(enabled: bool) -> None:
    """Start the Fast Pair listener when `enabled` (beta readers AND Bluetooth source), else stop everything.

    The Apple listener is NOT started here: it only runs while armed (see `set_armed`)."""
    if enabled:
        _listener.start()
        return
    if _listener.has_watcher or len(_listener.store):
        _listener.stop()
    _prox.set_armed(False)
    set_armed(False)


def set_armed(armed: bool) -> None:
    """Start (True) or stop and empty (False) the Apple listener; start respects the restart rate limit."""
    lst = _apple_listener
    if armed:
        lst.store.set_armed(True)
        lst.start()
    elif lst.store.armed or lst.has_watcher or len(lst.store):
        lst.store.set_armed(False)
        lst.stop()


def stop() -> None:
    _listener.stop()
    _prox.set_armed(False)
    set_armed(False)


def _is_bt(d) -> bool:
    return getattr(d, "link", "bluetooth") == "bluetooth"


def _is_fallback_candidate(d, apple_family) -> bool:
    return (_is_bt(d) and getattr(d, "connected", False) and getattr(d, "kind", "") in _FALLBACK_KINDS
            and not apple_family)


def _dev_key(d):
    return getattr(d, "id", None) or getattr(d, "address", None) or getattr(d, "name", None) or "?"


def apply(devices, store: AdvertStore | None = None, max_age: float = FRESH_S,
          apple: AppleStore | None = None, prox: ProximityStore | None = None) -> list:
    """Copy of `devices` where connected Bluetooth devices get battery/parts from a fresh Fast Pair entry
    (address match), failing that from the proximity fallback (exactly one unmatched connected headset), or,
    for AirPods/Beats-named devices, from the heuristic Apple pick."""
    if store is None:
        store = _listener.store
    if apple is None:
        apple = _apple_listener.store
    if prox is None:
        prox = _prox
    devices = list(devices)
    try:
        store.set_allowed(d.address for d in devices if _is_bt(d) and getattr(d, "address", None))
    except Exception:
        log.debug("Fast Pair allow-set update failed", exc_info=True)
    fams: dict[str, int] = {}
    try:
        for d in devices:
            if _is_bt(d) and getattr(d, "connected", False):
                f = apple_pods.name_family(getattr(d, "name", ""))
                if f:
                    fams[f] = fams.get(f, 0) + 1
        if apple is _apple_listener.store:
            set_armed(bool(fams))
        else:
            apple.set_armed(bool(fams))
    except Exception:
        log.debug("Apple arming failed", exc_info=True)
    addr_parts: dict[int, object] = {}
    candidates: list[int] = []
    try:
        for i, d in enumerate(devices):
            if _is_bt(d) and getattr(d, "connected", False):
                p = store.get(d.address, max_age) if getattr(d, "address", None) else None
                if p is not None:
                    addr_parts[i] = p
                elif (_is_fallback_candidate(d, apple_pods.name_family(getattr(d, "name", "")))
                      and not (getattr(d, "address", None) and store.has_recent(d.address, MAX_AGE_S))):
                    candidates.append(i)     # a device that resolves by address (any age) is never a guess
        if len(candidates) == 1:
            prox.set_candidate(_dev_key(devices[candidates[0]]))
        else:
            prox.set_candidate(None)
    except Exception:
        log.debug("Fast Pair proximity arming failed", exc_info=True)
        candidates = []
    out = []
    for i, d in enumerate(devices):
        try:
            if _is_bt(d) and getattr(d, "connected", False):
                parts = addr_parts.get(i)
                keep_windows = False
                if parts is None:
                    f = apple_pods.name_family(getattr(d, "name", ""))
                    if f and fams.get(f) == 1:      # two connected sets of one family: do not guess
                        parts = apple.pick(d.name, max_age, key=getattr(d, "id", None))
                        keep_windows = parts is not None
                    elif len(candidates) == 1 and candidates[0] == i:
                        wb = getattr(d, "battery", None)
                        parts = prox.pick(max_age, key=_dev_key(d),
                                          windows_battery=wb if isinstance(wb, int) else None)
                        keep_windows = parts is not None
                if parts is not None:
                    battery, charging = fastpair.summary(parts)
                    if battery is not None:
                        if keep_windows and getattr(d, "battery", None) is not None:
                            d = dataclasses.replace(d, parts=parts)     # keep the level Windows reports
                        else:
                            d = dataclasses.replace(d, battery=battery, charging=charging, parts=parts)
        except Exception:
            log.debug("Earbuds merge failed", exc_info=True)
        out.append(d)
    return out
