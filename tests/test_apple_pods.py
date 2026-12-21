"""Apple AirPods/Beats proximity pairing: parser, AppleStore and apply() (fakes only, no WinRT)."""
import pytest

from taskbar_battery_widget import ble_adverts
from taskbar_battery_widget.apple_pods import MODELS, name_family, parse_manufacturer_data
from taskbar_battery_widget.ble_adverts import (
    APPLE_MAX_ENTRIES, PRUNE_EVERY_S, AdvertListener, AdvertStore, AppleStore, _WinRtWatcher)
from taskbar_battery_widget.models import Device

APPLE = 0x004C


def adv(model="0e20", status="2b", pods="87", tail="05", length="19"):
    """Apple payload (after 4C 00) as on air: 07 len 01 <model, little endian hex> status pods tail lid + padding.

    The model is passed as the literal on-air hex (e.g. "0e20" is AirPods Pro, 0x200E); nothing here mirrors
    the parser."""
    return bytes.fromhex("07" + length + "01" + model + status + pods + tail + "00" + "00" * 18)


def section(**kw):
    return b"\x4c\x00" + adv(**kw)


# Literal captures: AirPods Pro / AirPods Max / AirPods 2 payloads.
PRO = bytes.fromhex("0719010e202b8705" + "00" * 19)
MAX = bytes.fromhex("0719010a202bf60f" + "00" * 19)
AIRPODS2 = bytes.fromhex("0719010f202b6505" + "00" * 19)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_model_is_little_endian_literal_bytes():
    r = parse_manufacturer_data(APPLE, PRO)            # 0E 20 on air -> 0x200E
    assert r.model == 0x200E and r.model_name == "AirPods Pro"
    assert r.parts == ((70, False), (80, False), (50, False))     # status 2b: not flipped, left=low nibble
    r = parse_manufacturer_data(APPLE, AIRPODS2)       # 0F 20 -> 0x200F
    assert r.model == 0x200F and r.model_name == "AirPods 2"
    assert r.parts == ((50, False), (60, False), (50, False))
    assert parse_manufacturer_data(APPLE, bytes.fromhex("07190120" + "0e" + "2b870500" + "00" * 18)).model == 0x0E20


def test_single_unit_max_literal():
    r = parse_manufacturer_data(APPLE, MAX)            # 0A 20 -> 0x200A, single-unit path
    assert r.model == 0x200A and r.model_name == "AirPods Max"
    assert r.parts == ((60, False), (None, False), (None, False))


def test_unknown_model_literal():
    r = parse_manufacturer_data(APPLE, bytes.fromhex("07190199992b8705" + "00" * 19))
    assert r.model == 0x9999 and r.model_name is None and r.parts.left[0] == 70


def test_flipped_mapping():
    r = parse_manufacturer_data(APPLE, adv(status="0b", pods="87", tail="05"))   # bit 0x20 clear: left=high
    assert r.parts == ((80, False), (70, False), (50, False))


def test_charging_bits_not_flipped():
    mk = lambda flags: parse_manufacturer_data(APPLE, adv(status="2b", tail="%x5" % flags)).parts
    assert mk(0b001) == ((70, True), (80, False), (50, False))
    assert mk(0b010) == ((70, False), (80, True), (50, False))
    assert mk(0b100) == ((70, False), (80, False), (50, True))


def test_charging_bits_flipped():
    mk = lambda flags: parse_manufacturer_data(APPLE, adv(status="0b", tail="%x5" % flags)).parts
    assert mk(0b010) == ((80, True), (70, False), (50, False))
    assert mk(0b001) == ((80, False), (70, True), (50, False))
    assert mk(0b100)[2] == (50, True)


def test_unknown_and_out_of_range_nibbles():
    r = parse_manufacturer_data(APPLE, adv(pods="f7", tail="0f"))
    assert r.parts == ((70, False), (None, False), (None, False))
    r = parse_manufacturer_data(APPLE, adv(pods="b7", tail="0c"))        # 11, 12 -> unknown
    assert r.parts == ((70, False), (None, False), (None, False))
    assert parse_manufacturer_data(APPLE, adv(pods="ff", tail="0f")) is None
    assert parse_manufacturer_data(APPLE, adv(pods="bb", tail="0a")).parts == (
        (None, False), (None, False), (100, False))
    assert parse_manufacturer_data(APPLE, adv(pods="cd", tail="0e")) is None


def test_garbage_and_wrong_company():
    assert parse_manufacturer_data(APPLE, b"") is None
    assert parse_manufacturer_data(APPLE, adv()[:7]) is None
    assert parse_manufacturer_data(APPLE, b"\x07\x19") is None
    assert parse_manufacturer_data(0x0006, adv()) is None
    assert parse_manufacturer_data(APPLE, b"\x10" + adv()[1:]) is None      # not proximity pairing
    assert parse_manufacturer_data(APPLE, adv(length="05")) is None
    assert parse_manufacturer_data(APPLE, None) is None
    assert parse_manufacturer_data(APPLE, "abc") is None


def test_single_unit_model():
    r = parse_manufacturer_data(APPLE, adv(model="0a20", pods="6f", tail="0f"))
    assert r.parts.left == (60, False) and r.parts.right == (None, False)
    r = parse_manufacturer_data(APPLE, adv(model="0a20", pods="f6", tail="1f"))      # pod charging
    assert r.parts == ((60, True), (None, False), (None, False))
    assert parse_manufacturer_data(APPLE, adv(model="0920", pods="ff")) is None     # Beats Studio3, no level


def test_models_lookup():
    assert MODELS[0x2014] == "AirPods Pro 2" and MODELS[0x201D] == "Powerbeats Pro 2" and len(MODELS) == 21


def test_name_family():
    assert name_family("AirPods Max de Ana") == "airpods max"
    assert name_family("Ana's AirPods Pro") == "airpods pro"
    assert name_family("AirPods de Maximiliano") == "airpods"
    assert name_family("Proctor's AirPods") == "airpods"
    assert name_family("Powerbeats Pro") == "powerbeats"
    assert name_family("Beats Fit Pro") == "beats"
    assert name_family("BeatsX") == "beats"
    assert name_family("AirPods 4 (ANC)") == "airpods"
    assert name_family("Redmi Buds") is None and name_family(None) is None


def test_name_family_word_boundaries():
    for name in ("Heartbeats X", "Soundbeats", "Drumbeats Speaker", "Fair Pods", "Repairpods", "Hairpods"):
        assert name_family(name) is None, name
    assert name_family("Mi AirPods") == "airpods" and name_family("Air Pods Pro") == "airpods pro"


def _armed(clock=None):
    c = clock or Clock()
    st = AppleStore(c)
    st.set_armed(True)
    return st, c


def test_not_armed_records_nothing():
    st = AppleStore(Clock())
    assert not st.record(1, -40, section()) and len(st) == 0
    st.set_armed(True)
    assert st.record(1, -40, section()) and len(st) == 1
    st.set_armed(False)
    assert len(st) == 0 and not st.record(1, -40, section())


def test_record_rejects_garbage_and_unavailable_rssi():
    st, _ = _armed()
    assert not st.record(1, -40, b"\x4c\x00") and not st.record(1, -40, b"\x06\x00" + adv())
    assert not st.record(1, 0, section()) and not st.record(1, 127, section()) and not st.record(1, -128, section())
    assert len(st) == 0


def test_cap():
    st, c = _armed()
    for a in range(1, APPLE_MAX_ENTRIES + 10):
        c.t += 0.01
        assert st.record(a, -40, section())
    assert len(st) == APPLE_MAX_ENTRIES


def test_prune_throttled():
    st, c = _armed()
    st.record(1, -40, section())
    c.t += 40                                    # entry 1 stale (> 30 s)
    st.record(2, -40, section())                 # sweeps now
    assert len(st) == 1
    c.t += 1
    st._data[1] = (c.t - 40, -40, st._data[2][2])
    st.record(2, -40, section())                 # throttled: stale entry stays
    assert len(st) == 2
    c.t += PRUNE_EVERY_S
    st.record(2, -40, section())
    assert len(st) == 1


def test_pick_strongest_and_rssi_floor_and_stale():
    st, c = _armed()
    assert st.pick("AirPods Pro") is None
    st.record(1, -85, section())                 # too weak
    assert st.pick("AirPods Pro") is None
    st.record(2, -60, section(pods="65"))
    st.record(3, -40, section(pods="65"))
    assert st.pick("AirPods Pro de Ana") == ((50, False), (60, False), (50, False))
    assert st.pick("Redmi Buds") is None
    c.t += 5
    assert st.pick("AirPods Pro", max_age=1) is None     # stale for that max_age


def test_rssi_is_smoothed():
    st, _ = _armed()
    st.record(1, -40, section())
    st.record(1, -80, section())
    assert abs(st._data[1][1] - (0.3 * -80 + 0.7 * -40)) < 1e-9     # -52, not the last sample


def test_ambiguity():
    st, _ = _armed()
    st.record(1, -40, section(pods="65"))
    st.record(2, -45, section(pods="43"))        # different set within 6 dB
    assert st.pick("AirPods Pro") is None
    st.record(2, -60, section(pods="43"))        # smoothed -49.5 > 6 dB away: strongest wins
    st.record(2, -90, section(pods="43"))
    st.record(2, -90, section(pods="43"))
    assert st.pick("AirPods Pro") == ((50, False), (60, False), (50, False))


def test_same_reading_is_not_ambiguous():
    st, _ = _armed()
    st.record(1, -40, section())
    st.record(2, -43, section())                 # e.g. same set after address rotation
    assert st.pick("AirPods Pro") is not None


def test_same_set_two_addresses_case_unknown_is_merged():
    st, _ = _armed()
    st.record(1, -40, section(pods="87", tail="0f"))      # strongest: case unknown
    st.record(2, -43, section(pods="87", tail="05"))      # other address of the same set: case 50
    assert st.pick("AirPods Pro") == ((70, False), (80, False), (50, False))
    st2, _ = _armed()
    st2.record(1, -40, section(pods="f7", tail="05"))     # right unknown here
    st2.record(2, -42, section(pods="87", tail="0f"))     # left/right known, case unknown
    assert st2.pick("AirPods Pro") == ((70, False), (80, False), (50, False))


def test_different_left_right_is_a_different_set():
    st, _ = _armed()
    st.record(1, -40, section(pods="87"))
    st.record(2, -42, section(pods="97"))
    assert st.pick("AirPods Pro") is None


def test_family_mismatch():
    st, _ = _armed()
    st.record(1, -40, section(model="0a20"))     # AirPods Max
    assert st.pick("AirPods Pro") is None
    assert st.pick("AirPods Max") is not None


def test_unknown_model_only_when_alone():
    st, _ = _armed()
    st.record(1, -30, section(model="9999"))                       # alone in range: accepted
    assert st.pick("AirPods Pro") is not None
    st.record(2, -60, section(model="0a20"))                       # a known model (other family) in range
    assert st.pick("AirPods Pro") is None
    st3, _ = _armed()
    st3.record(1, -30, section(model="9999", pods="87"))
    st3.record(2, -33, section(model="9998", pods="65"))           # a different unknown set within 6 dB
    assert st3.pick("AirPods Pro") is None
    st4, _ = _armed()
    st4.record(1, -30, section(model="9999", pods="43"))           # unknown model stronger than...
    st4.record(2, -50, section())                                  # ...a known AirPods Pro: known wins
    assert st4.pick("AirPods Pro") == ((70, False), (80, False), (50, False))


def test_hold_on_ambiguity_flicker_and_expiry():
    st, c = _armed()
    st.record(1, -40, section(pods="65"))
    first = st.pick("AirPods Pro", key="dev")
    assert first == ((50, False), (60, False), (50, False))
    st.record(2, -42, section(pods="43"))                          # a different set shows up: ambiguous
    assert st.pick("AirPods Pro") is None                          # without a key: no hold
    assert st.pick("AirPods Pro", key="dev") == first              # with a key: held
    c.t += 16                                                      # hold (15 s) expired
    st.record(1, -40, section(pods="65"))
    st.record(2, -42, section(pods="43"))
    assert st.pick("AirPods Pro", key="dev") is None


def test_hold_on_threshold_flicker_but_not_when_nothing_fresh():
    st, c = _armed()
    st.record(1, -75, section())
    first = st.pick("AirPods Pro", key="dev")
    assert first is not None
    for _ in range(3):
        st.record(1, -100, section())                              # smoothed drops below -80
    assert st.pick("AirPods Pro") is None
    assert st.pick("AirPods Pro", key="dev") == first
    c.t += 10                                                      # held (< 15 s) but the advert is stale
    assert st.pick("AirPods Pro", max_age=5, key="dev") is None
    st.set_armed(False)
    st.set_armed(True)
    assert st.pick("AirPods Pro", key="dev") is None               # hold is cleared with the store


def _dev(name="AirPods Pro", **kw):
    base = dict(id="x", name=name, kind="headset", battery=None, connected=True, address="aa:bb:cc:00:9b:35")
    base.update(kw)
    return Device(**base)


def test_apply_apple_only_connected_and_arming():
    fp, ap = AdvertStore(Clock()), AppleStore(Clock())
    out = ble_adverts.apply([_dev()], fp, apple=ap)          # arms the store
    assert ap.armed and out[0].parts is None
    ap.record(1, -40, section())
    out = ble_adverts.apply([_dev()], fp, apple=ap)
    assert out[0].parts == ((70, False), (80, False), (50, False)) and out[0].battery == 70
    out = ble_adverts.apply([_dev(connected=False, battery=9)], fp, apple=ap)
    assert out[0].parts is None and out[0].battery == 9 and not ap.armed and len(ap) == 0


def test_apply_keeps_windows_battery_but_attaches_parts():
    fp, ap = AdvertStore(Clock()), AppleStore(Clock())
    ap.set_armed(True)
    ap.record(1, -40, section())
    out = ble_adverts.apply([_dev(battery=42, charging=True)], fp, apple=ap)
    assert out[0].battery == 42 and out[0].charging is True
    assert out[0].parts == ((70, False), (80, False), (50, False))
    out = ble_adverts.apply([_dev(battery=None)], fp, apple=ap)
    assert out[0].battery == 70 and out[0].charging is False


def test_apply_fast_pair_still_overrides_windows_battery():
    c = Clock()
    fp, ap = AdvertStore(c), AppleStore(c)
    fp.set_allowed({"aa:bb:cc:00:9b:35"})
    fp.record(0xAABBCC009B35, bytes.fromhex("2cfe0011fc3450467f"))
    out = ble_adverts.apply([_dev(battery=42)], fp, apple=ap)
    assert out[0].battery == 70


def test_apply_non_apple_untouched_and_not_armed():
    fp, ap = AdvertStore(Clock()), AppleStore(Clock())
    ap.set_armed(True)
    ap.record(1, -40, section())
    d = _dev(name="Redmi Buds 6", battery=33)
    out = ble_adverts.apply([d, _dev(link="usb")], fp, apple=ap)
    assert out[0] is d and not ap.armed


def test_apply_fast_pair_wins():
    c = Clock()
    fp, ap = AdvertStore(c), AppleStore(c)
    fp.set_allowed({"aa:bb:cc:00:9b:35"})
    fp.record(0xAABBCC009B35, bytes.fromhex("2cfe0011fc3450467f"))
    ap.set_armed(True)
    ap.record(1, -40, section())
    out = ble_adverts.apply([_dev()], fp, apple=ap)
    assert out[0].parts == ((80, False), (70, False), (None, False))


def test_apply_two_connected_sets_of_one_family_not_guessed():
    fp, ap = AdvertStore(Clock()), AppleStore(Clock())
    ap.set_armed(True)
    ap.record(1, -40, section())
    out = ble_adverts.apply([_dev(), _dev(name="AirPods Pro 2", address="11:22:33:44:55:66")], fp, apple=ap)
    assert all(d.parts is None for d in out)


class FakeW:
    made = []

    def __init__(self, cb, spec=None, **kw):
        self.cb, self.spec, self.kw, self.alive = cb, spec, kw, True
        self.started = self.stopped = 0
        FakeW.made.append(self)

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1


def test_apple_listener_generalisation():
    FakeW.made.clear()
    st = AppleStore(Clock())
    st.set_armed(True)
    L = AdvertListener(st, FakeW, callback=st.record, name="Apple")
    L.start()
    FakeW.made[0].cb(5, -40, section())
    assert len(st) == 1 and L.running
    L.stop()
    assert FakeW.made[0].stopped == 1 and len(st) == 0


def test_apple_store_needs_explicit_callback():
    with pytest.raises(ValueError):
        AdvertListener(AppleStore(Clock()), FakeW)


def test_watcher_specs():
    w = _WinRtWatcher(lambda *a: None, spec=ble_adverts.APPLE_SPEC)
    assert w._spec == (0xFF, b"\x4c\x00\x07")
    assert _WinRtWatcher(lambda *a: None)._spec == (0x16, b"\x2c\xfe")


def test_received_checks_gate_before_touching_the_buffer():
    touched = []

    class Args:
        @property
        def advertisement(self):
            touched.append(1)
            raise AssertionError

    _WinRtWatcher(lambda *a: None, gate=lambda: False)._received(None, Args())
    assert touched == []
    _WinRtWatcher(lambda *a: None, gate=lambda: True)._received(None, Args())
    assert touched == [1]


def test_required_filter_failure_does_not_start(monkeypatch):
    w = _WinRtWatcher(lambda *a: None, spec=ble_adverts.APPLE_SPEC, require_filter=True)
    monkeypatch.setattr(_WinRtWatcher, "_apply_filter", lambda self, wr: False)
    with pytest.raises(RuntimeError):
        w.start()
    assert w._w is None and w._token is None
    # through the listener the failure is swallowed and no watcher is kept
    L = AdvertListener(AppleStore(Clock()), lambda cb: w, callback=lambda *a: None, name="Apple")
    L.start()
    assert not L.has_watcher


def _patch_listeners(monkeypatch):
    FakeW.made.clear()
    ast = AppleStore()
    monkeypatch.setattr(ble_adverts, "_listener", AdvertListener(AdvertStore(), FakeW))
    monkeypatch.setattr(ble_adverts, "_apple_listener", AdvertListener(ast, FakeW, callback=ast.record, name="Apple"))
    return ast


def test_apple_watcher_only_while_armed(monkeypatch):
    ast = _patch_listeners(monkeypatch)
    ble_adverts.set_enabled(True)
    assert len(FakeW.made) == 1                              # Fast Pair only
    ble_adverts.apply([_dev(name="Redmi Buds 6"), _dev(name="AirPods Pro", connected=False)])
    assert len(FakeW.made) == 1 and not ast.armed            # no connected Apple-named device
    ble_adverts.apply([_dev()])
    assert len(FakeW.made) == 2 and ast.armed and FakeW.made[1].started == 1
    ble_adverts.apply([_dev()])
    assert len(FakeW.made) == 2                              # idempotent
    FakeW.made[1].cb(7, -40, section())
    assert len(ast) == 1
    ble_adverts.apply([_dev(connected=False)])
    assert FakeW.made[1].stopped == 1 and len(ast) == 0 and not ast.armed
    ble_adverts.apply([_dev()])
    assert len(FakeW.made) == 3 and FakeW.made[2].started == 1
    ble_adverts.stop()
    assert FakeW.made[0].stopped == 1 and FakeW.made[2].stopped == 1 and not ast.armed


def test_set_enabled_false_stops_apple_too(monkeypatch):
    ast = _patch_listeners(monkeypatch)
    ble_adverts.set_enabled(True)
    ble_adverts.apply([_dev()])
    assert len(FakeW.made) == 2
    ble_adverts.set_enabled(False)
    assert all(w.stopped == 1 for w in FakeW.made) and not ast.armed


def test_family_matches_generic_airpods_name():
    from taskbar_battery_widget.apple_pods import family_matches
    assert family_matches("airpods", "airpods pro") and family_matches("airpods", "airpods max")
    assert family_matches("airpods pro", "airpods pro")
    assert not family_matches("airpods pro", "airpods max") and not family_matches("airpods pro", "airpods")
    assert not family_matches("beats", "powerbeats") and not family_matches(None, "airpods")


def test_generic_airpods_name_picks_pro_and_max_adverts():
    st, _c = _armed()
    st.record(1, -50, section())                 # AirPods Pro advert
    assert st.pick("Ana's AirPods") is not None
    assert st.pick("AirPods Max") is None        # a Max device never takes a Pro reading
