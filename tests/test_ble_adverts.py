"""Hardening of the passive Fast Pair advert watcher (fakes only, no WinRT)."""
from taskbar_battery_widget import ble_adverts
from taskbar_battery_widget.ble_adverts import (
    MAX_ENTRIES, PRUNE_EVERY_S, RESTART_MIN_S, AdvertListener, AdvertStore)
from taskbar_battery_widget.models import Device

GOOD = bytes.fromhex("2cfe0011fc3450467f")
ADDR = 0xAABBCC009B35


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class W:
    made = []
    fail_start = False

    def __init__(self, cb):
        self.cb, self.alive, self.started, self.stopped = cb, True, 0, 0
        W.made.append(self)

    def start(self):
        self.started += 1
        if W.fail_start:
            raise RuntimeError("radio off")

    def stop(self):
        self.stopped += 1


def _listener():
    W.made.clear()
    W.fail_start = False
    c = Clock()
    return AdvertListener(AdvertStore(c), W, c), c


def test_dead_watcher_restarts_after_rate_limit():
    L, c = _listener()
    L.start()
    assert L.running and len(W.made) == 1
    W.made[0].alive = False                      # WinRT stopped/aborted it
    assert not L.running
    L.start()                                    # too soon: no churn
    assert len(W.made) == 1
    c.t += RESTART_MIN_S + 1
    L.start()
    assert len(W.made) == 2 and L.running and W.made[0].stopped == 1


def test_start_failure_cleans_up_and_is_rate_limited():
    L, c = _listener()
    W.fail_start = True
    L.start()
    assert not L.running and not L.has_watcher and W.made[0].stopped == 1
    L.start()
    assert len(W.made) == 1                      # rate limited
    c.t += RESTART_MIN_S + 1
    W.fail_start = False
    L.start()
    assert len(W.made) == 2 and L.running
    L.stop()
    L.start()                                    # explicit stop resets the limiter
    assert len(W.made) == 3


def test_cap_and_eviction():
    c = Clock()
    st = AdvertStore(c)
    addrs = list(range(1, MAX_ENTRIES + 10))
    st.set_allowed(addrs)
    for a in addrs:
        c.t += 0.1
        assert st.record(a, GOOD)
    assert len(st) == MAX_ENTRIES
    assert st.get(1, 10_000) is None and st.get(addrs[-1], 10_000) is not None


def test_prune_is_throttled():
    c = Clock()
    st = AdvertStore(c)
    st.set_allowed({1, 2})
    st.record(1, GOOD)
    c.t += 700                                   # entry 1 expired
    st.record(2, GOOD)                           # sweeps now
    assert len(st) == 1
    c.t += 1
    st._data[1] = (c.t - 700, st._data[2][1])    # expired again, but the sweep is throttled
    st.record(2, GOOD)
    assert len(st) == 2
    c.t += PRUNE_EVERY_S
    st.record(2, GOOD)
    assert len(st) == 1


def test_allow_set_filtering():
    st = AdvertStore(Clock())
    assert not st.record(ADDR, GOOD)             # empty allow-set records nothing
    st.set_allowed({"aa:bb:cc:00:9b:35"})
    assert st.record(ADDR, GOOD) and not st.record(7, GOOD)
    st.set_allowed({7})                          # unpaired: entry is dropped
    assert len(st) == 0


def _dev(**kw):
    base = dict(id="x", name="Buds", kind="headset", battery=None, connected=True,
                address="aa:bb:cc:00:9b:35")
    base.update(kw)
    return Device(**base)


def test_apply_skips_disconnected_and_feeds_allow_set():
    st = AdvertStore(Clock())
    st.set_allowed({ADDR})
    st.record(ADDR, GOOD)
    out = ble_adverts.apply([_dev(connected=False, battery=5)], st)
    assert out[0].parts is None and out[0].battery == 5
    assert ble_adverts.apply([_dev()], st)[0].parts is not None
    ble_adverts.apply([_dev(address="11:22:33:44:55:66")], st)   # ADDR no longer paired
    assert len(st) == 0


def test_apply_empty_store_is_used():
    st = AdvertStore(Clock())                    # falsy (len 0) but must still be the one used
    ble_adverts.apply([_dev()], st)
    assert st.record(ADDR, GOOD)


def test_monitor_stopping_does_not_start(monkeypatch):
    from taskbar_battery_widget.monitor import DeviceMonitor
    calls = []
    monkeypatch.setattr(ble_adverts, "set_enabled", lambda on: calls.append(on))
    m = DeviceMonitor(use_watchers=False, cfg={"beta_readers": True, "bluetooth_enabled": True})
    m._stopping = True
    bt = [_dev()]
    assert m._earbuds(bt) is bt and calls == []


def test_le_address_with_same_low32_maps_to_paired_classic():
    """Redmi Buds advertise from an LE address that only shares the low 32 bits with the Classic one."""
    st = AdvertStore(Clock())
    st.set_allowed({"aa:bb:cc:00:9b:35"})
    le = 0x1155CC009B35
    assert st.record(le, GOOD)
    assert st.get("aa:bb:cc:00:9b:35") is not None and st.get(le) is None
    assert not st.record(0x1155CC009B36, GOOD)   # different low bits: ignored


def test_low32_clash_is_not_guessed():
    st = AdvertStore(Clock())
    st.set_allowed({0xAABBCC009B35, 0x2233CC009B35})
    assert not st.record(0x1155CC009B35, GOOD)
    assert st.record(0xAABBCC009B35, GOOD)       # exact matches still work
