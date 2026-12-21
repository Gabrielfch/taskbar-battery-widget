"""Fast Pair proximity fallback (fakes and a fake clock only)."""
import pytest

from taskbar_battery_widget import ble_adverts
from taskbar_battery_widget.ble_adverts import (
    MAX_AGE_S, PROX_HOLD_S, PROX_MAX_ENTRIES, PRUNE_EVERY_S, AdvertStore, AppleStore, ProximityStore)
from taskbar_battery_widget.models import Device


def sd(left, right, case=0x7F):
    return bytes([0x2C, 0xFE, 0x00, 0x33, left, right, case])


A = sd(80, 70)            # left 80, right 70
B = sd(30, 20)            # a different set
ADDR = 0xAABBCC009B35
OTHER = 0x1234567890AB


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture(autouse=True)
def _reset_module_state():
    def reset():
        ble_adverts._prox.set_armed(False)
        ble_adverts._listener.store.set_allowed([])
        ble_adverts._listener.store.clear()
        ble_adverts._apple_listener.store.set_armed(False)
    reset()
    yield
    reset()


def _env():
    c = Clock()
    return c, AdvertStore(c), AppleStore(c), ProximityStore(c)


def _dev(**kw):
    base = dict(id="x", name="Buds", kind="headset", battery=None, connected=True,
                address="aa:bb:cc:00:9b:35")
    base.update(kw)
    return Device(**base)


def _apply(devs, st, ap, px):
    return ble_adverts.apply(devs, st, apple=ap, prox=px)


def test_sd_helper_parses():
    from taskbar_battery_widget import fastpair
    p = fastpair.parse_service_data(A)
    assert p.left[0] == 80 and p.right[0] == 70


def test_not_recorded_when_disarmed():
    c, st, ap, px = _env()
    assert not px.record(OTHER, -50, A)
    assert len(px) == 0


def test_armed_single_headset_gets_parts():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    assert px.armed and px.record(OTHER, -50, A)
    d = _apply([_dev()], st, ap, px)[0]
    assert d.battery == 70 and d.parts.left[0] == 80


def test_windows_battery_kept():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(OTHER, -50, A)
    d = _apply([_dev(battery=75)], st, ap, px)[0]
    assert d.battery == 75 and d.parts is not None


def test_consistency_gate_rejects_other_device_and_does_not_hold():
    c, st, ap, px = _env()
    _apply([_dev(battery=40)], st, ap, px)
    px.record(OTHER, -50, A)                      # summary 70 vs Windows 40: another device
    assert _apply([_dev(battery=40)], st, ap, px)[0].parts is None
    assert not px._last
    c.t += 1
    assert _apply([_dev(battery=40)], st, ap, px)[0].parts is None     # still nothing (no hold)
    # tolerance edge and charging mismatch allowed
    c.t += 1
    assert _apply([_dev(battery=60)], st, ap, px)[0].parts is not None
    assert _apply([_dev(battery=80)], st, ap, px)[0].parts is not None
    assert _apply([_dev(battery=81)], st, ap, px)[0].parts is None


def test_no_windows_level_needs_stronger_signal():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(OTHER, -63, A)                      # above the general floor (-65) but below -60
    assert _apply([_dev()], st, ap, px)[0].parts is None
    assert _apply([_dev(battery=70)], st, ap, px)[0].parts is not None
    px.record(OTHER, -45, A)                      # EMA moves up to >= -60
    px.record(OTHER, -45, A)
    px.record(OTHER, -45, A)
    px.record(OTHER, -45, A)
    assert _apply([_dev()], st, ap, px)[0].parts is not None
    px.record(5, -66, B)
    assert ble_adverts.PROX_MIN_RSSI == -65


def test_has_recent_blocks_candidate_with_old_entry():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    st.record(ADDR, sd(10, 10))
    c.t += 300                                    # stale for display (120 s) but still stored
    assert st.get(_dev().address) is None and st.has_recent(_dev().address)
    px.record(OTHER, -40, A)
    d = _apply([_dev()], st, ap, px)[0]
    assert d.parts is None and not px.armed
    c.t += MAX_AGE_S                              # entry really gone: candidate again
    _apply([_dev()], st, ap, px)
    assert px.armed


def test_has_recent_low32_resolution():
    c, st, ap, px = _env()
    st.set_allowed([ADDR])
    assert st.record(0x1122CC009B35, sd(10, 10)) is True    # low-32 match
    assert st.has_recent("aa:bb:cc:00:9b:35") and not st.has_recent("zz")
    c.t += MAX_AGE_S + 1
    assert not st.has_recent(ADDR)


def test_candidate_change_clears_store_and_hold():
    c, st, ap, px = _env()
    a = _dev(id="a", address="11:11:11:11:11:11")
    b = _dev(id="b", address="22:22:22:22:22:22")
    _apply([a], st, ap, px)
    px.record(1, -50, A)
    assert _apply([a], st, ap, px)[0].parts is not None and px._last
    out = _apply([b], st, ap, px)[0]              # switch A -> B with no disarmed call in between
    assert out.parts is None and len(px) == 0 and not px._last
    assert px.armed


def test_real_listener_callback_wiring():
    ble_adverts._listener.store.set_allowed([ADDR])
    ble_adverts._prox.set_armed(True)
    cb = ble_adverts._listener._callback
    cb(ADDR, -50, sd(10, 10))                     # resolves: only the address store
    assert len(ble_adverts._listener.store) == 1 and len(ble_adverts._prox) == 0
    cb(OTHER, -50, A)                             # unresolved: proximity store
    assert len(ble_adverts._listener.store) == 1 and len(ble_adverts._prox) == 1
    ble_adverts._prox.set_armed(False)
    cb(OTHER, -50, A)                             # not armed: nothing
    assert len(ble_adverts._prox) == 0


def test_low32_address_with_apply():
    c, st, ap, px = _env()
    d = _dev()
    _apply([d], st, ap, px)
    assert st.record(0x1122CC009B35, sd(33, 44))  # different top 16 bits, same low 32
    out = _apply([d], st, ap, px)[0]
    assert out.parts.left[0] == 33 and not px.armed


def test_apple_and_generic_headset_together():
    c, st, ap, px = _env()
    pods = _dev(id="p", name="AirPods Pro", address="11:11:11:11:11:11")
    gen = _dev(id="g", name="Sony WH", address="22:22:22:22:22:22")
    _apply([pods, gen], st, ap, px)
    assert px.armed and ap.armed                  # generic is the single fallback candidate
    px.record(OTHER, -50, A)
    out = _apply([pods, gen], st, ap, px)
    assert out[0].parts is None                   # Apple path: nothing nearby from Apple
    assert out[1].parts is not None and out[1].parts.left[0] == 80


def test_unavailable_rssi_rejected():
    c, st, ap, px = _env()
    px.set_armed(True)
    assert not px.record(OTHER, -127, A) and not px.record(OTHER, 127, A)
    ap.set_armed(True)
    assert not ap.record(OTHER, -127, bytes([0x4C, 0x00]) + b"\x07" + b"\x00" * 12)


def test_two_headsets_nothing():
    c, st, ap, px = _env()
    devs = [_dev(id="a", address="11:11:11:11:11:11"), _dev(id="b", address="22:22:22:22:22:22")]
    _apply(devs, st, ap, px)
    px.record(OTHER, -50, A)
    assert all(d.parts is None for d in _apply(devs, st, ap, px))


def test_weak_rssi_ignored():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(OTHER, -90, A)
    assert _apply([_dev()], st, ap, px)[0].parts is None
    assert not px.record(OTHER, 0, A) and not px.record(OTHER, -128, A)


def test_ambiguity_and_same_set_merge():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(1, -50, A)
    px.record(2, -53, B)                          # different set within 6 dB
    assert _apply([_dev()], st, ap, px)[0].parts is None
    c.t += 40
    px.record(3, -50, sd(80, 0x7F, 90))
    px.record(4, -52, sd(0x7F, 70))               # same set: wildcard merge
    p = _apply([_dev()], st, ap, px)[0].parts
    assert p.left[0] == 80 and p.right[0] == 70 and p.case[0] == 90


def test_far_rival_is_not_ambiguous():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(1, -50, A)
    px.record(2, -65, B)
    assert _apply([_dev()], st, ap, px)[0].parts.left[0] == 80


def test_hold_15s():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(1, -50, A)
    assert _apply([_dev()], st, ap, px)[0].parts is not None
    c.t += 1
    px.record(2, -51, B)                          # becomes ambiguous
    assert _apply([_dev()], st, ap, px)[0].parts.left[0] == 80    # held
    c.t += PROX_HOLD_S + 1
    px.record(2, -51, B)
    assert _apply([_dev()], st, ap, px)[0].parts is None


def test_hold_dropped_when_nothing_fresh():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(1, -50, A)
    _apply([_dev()], st, ap, px)
    c.t += 10
    assert _apply([_dev()], st, ap, px)[0].parts is not None
    c.t += 25                                     # entry older than 30 s, hold expired too
    assert _apply([_dev()], st, ap, px)[0].parts is None


def test_address_match_wins():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    st.record(ADDR, sd(10, 10))
    px.record(OTHER, -40, A)
    d = _apply([_dev()], st, ap, px)[0]
    assert d.parts.left[0] == 10
    assert not px.armed and len(px) == 0          # matched device is not a candidate: disarmed


def test_apple_named_never_gets_fallback():
    c, st, ap, px = _env()
    d = _dev(name="AirPods Pro")
    _apply([d], st, ap, px)
    assert not px.armed
    px.record(OTHER, -40, A)
    assert _apply([d], st, ap, px)[0].parts is None


def test_non_headset_kinds_not_armed():
    c, st, ap, px = _env()
    for kind in ("mouse", "keyboard"):
        _apply([_dev(kind=kind)], st, ap, px)
        assert not px.armed
    _apply([_dev(connected=False)], st, ap, px)
    assert not px.armed
    _apply([_dev(link="usb")], st, ap, px)
    assert not px.armed


def test_disarm_clears():
    c, st, ap, px = _env()
    _apply([_dev()], st, ap, px)
    px.record(1, -50, A)
    _apply([_dev(kind="mouse")], st, ap, px)
    assert len(px) == 0


def test_cap_and_ema():
    c = Clock()
    px = ProximityStore(c)
    px.set_armed(True)
    for a in range(1, PROX_MAX_ENTRIES + 10):
        c.t += 0.1
        assert px.record(a, -50, A)
    assert len(px) == PROX_MAX_ENTRIES
    px.record(999, -50, A)
    px.record(999, -80, A)
    assert abs(px._data[999][1] - (0.3 * -80 + 0.7 * -50)) < 1e-9


def test_prune_throttled_and_30s():
    c = Clock()
    px = ProximityStore(c)
    px.set_armed(True)
    px.record(1, -50, A)
    c.t += 31
    px.record(2, -50, A)                          # sweep: 1 gone
    assert len(px) == 1
    c.t += 1
    px._data[1] = (c.t - 40, -50.0, px._data[2][2])
    px.record(2, -50, A)                          # throttled: stale entry still there
    assert len(px) == 2
    c.t += PRUNE_EVERY_S
    px.record(2, -50, A)
    assert len(px) == 1
