"""Fast Pair battery parser, advert store/listener, device integration and UI text."""
import pytest

from taskbar_battery_widget import ble_adverts, fastpair, i18n, i18n_earbuds
from taskbar_battery_widget.ble_adverts import AdvertListener, AdvertStore
from taskbar_battery_widget.models import Device
from taskbar_battery_widget.panel_model import build_panel_model
from taskbar_battery_widget.popup import build_popup_content

B = bytes.fromhex

@pytest.mark.parametrize("hexs", [
    "2cfe00404980091411fc346464ff", "2cfe004008402e1011d9346464ff", "2cfe0040a320800811 7a346464ff".replace(" ", "")])
def test_real_captures(hexs):
    p = fastpair.parse_service_data(B(hexs))
    assert p == ((100, False), (100, False), (None, False))
    assert fastpair.summary(p) == (100, False)


def test_charging_bits_and_hide_type():
    p = fastpair.parse_service_data(B("2cfe00" "40aabbccdd" "11fc" "34" "d2" "50" "e4"))
    assert p == ((82, True), (80, False), (100, True))
    assert fastpair.summary(p) == (80, True)
    p = fastpair.parse_service_data(B("2cfe00" "11fc" "33" "d2" "50" "e4"))     # type 3, no filter
    assert p is not None and p.left == (82, True)


def test_unknown_and_all_unknown():
    p = fastpair.parse_service_data(B("2cfe0011fc347f4a7f"))
    assert p == ((None, False), (74, False), (None, False))
    assert fastpair.parse_service_data(B("2cfe0011fc347f7fff")) is None


def test_two_byte_salt_and_empty_filter():
    assert fastpair.parse_service_data(B("2cfe00" "00" "21fcfd" "34" "3c" "3d" "7f")) == (
        (60, False), (61, False), (None, False))


def test_rejections():
    assert fastpair.parse_service_data(B("2cfe00" "11fc" "34" "65" "64" "64")) is None   # 101
    assert fastpair.parse_service_data(B("2cfe00" "11fc" "34" "7e" "64" "64")) is None   # 126
    assert fastpair.parse_service_data(B("2cfe00" "11fc" "34" "64")) is None            # truncated
    assert fastpair.parse_service_data(B("2cfe00")) is None
    assert fastpair.parse_service_data(B("2cfe" "112233")) is None                      # model id only
    assert fastpair.parse_service_data(B("2cfe" "20" "11fc" "34646464")) is None        # version != 0
    assert fastpair.parse_service_data(B("0000" "00" "34646464")) is None               # wrong uuid
    assert fastpair.parse_service_data(b"") is None and fastpair.parse_service_data(None) is None
    assert fastpair.parse_service_data(B("2cfe00" "f0")) is None                        # overflow


def test_unknown_field_types_ignored():
    p = fastpair.parse_service_data(B("2cfe00" "42" "11223344" "25aabb" "34" "10" "20" "30"))
    assert p == ((16, False), (32, False), (48, False))


def test_summary_rules():
    S = fastpair.Parts
    assert fastpair.summary(S((50, False), (70, True), (90, False))) == (50, True)
    assert fastpair.summary(S((None, False), (70, False), (30, False))) == (70, False)
    assert fastpair.summary(S((None, False), (None, False), (30, True))) == (30, False)
    assert fastpair.summary(S(*[(None, False)] * 3)) == (None, False)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


GOOD = B("2cfe00" "11fc" "34" "50" "46" "7f")
ADDR = 0xAABBCC009B35


def test_store_expiry():
    c = Clock()
    st = AdvertStore(c)
    st.set_allowed({ADDR, 1})
    assert st.record(ADDR, GOOD) and not st.record(1, B("2cfe112233"))
    assert st.get("aa:bb:cc:00:9b:35") is not None
    c.t += 121
    assert st.get(ADDR) is None                 # stale for use...
    assert st.get(ADDR, max_age=300) is not None  # ...but still stored
    c.t += 600
    assert st.get(ADDR, max_age=10_000) is None and len(st) == 0


class FakeWatcher:
    instances = []

    def __init__(self, cb):
        self.cb, self.started, self.stopped = cb, 0, 0
        FakeWatcher.instances.append(self)

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1


def test_listener_idempotent_and_safe():
    FakeWatcher.instances.clear()
    L = AdvertListener(AdvertStore(Clock()), FakeWatcher)
    L.store.set_allowed({ADDR})
    L.start(); L.start()
    assert len(FakeWatcher.instances) == 1 and L.running
    FakeWatcher.instances[0].cb(ADDR, -50, GOOD)
    assert len(L.store) == 1
    L.stop(); L.stop()
    assert FakeWatcher.instances[0].stopped == 1 and not L.running and len(L.store) == 0

    def boom(cb):
        raise RuntimeError("no winrt")
    L2 = AdvertListener(AdvertStore(), boom)
    L2.start()
    assert not L2.running
    L2.stop()


def _dev(**kw):
    base = dict(id="BTHENUM#x", name="Redmi Buds 6 Active", kind="headset", battery=None, connected=True,
                address="aa:bb:cc:00:9b:35")
    base.update(kw)
    return Device(**base)


def test_apply_integration():
    c = Clock()
    st = AdvertStore(c)
    st.set_allowed({ADDR})
    st.record(ADDR, GOOD)
    other = _dev(id="o", address="11:22:33:44:55:66", battery=40)
    usb = _dev(id="u", link="usb")
    out = ble_adverts.apply([_dev(), other, usb], st)
    assert out[0].battery == 70 and out[0].parts == ((80, False), (70, False), (None, False))
    assert out[0].id == "BTHENUM#x" and out[1] is other and out[2] is usb
    c.t += 200
    stale = ble_adverts.apply([_dev(battery=33)], st)
    assert stale[0].battery == 33 and stale[0].parts is None


def test_monitor_gating(monkeypatch):
    from taskbar_battery_widget.monitor import DeviceMonitor

    class Cfg(dict):
        def get(self, k, d=None):
            return dict.get(self, k, d)

    calls = []
    monkeypatch.setattr(ble_adverts, "set_enabled", lambda on: calls.append(on))
    st = AdvertStore(Clock())
    st.set_allowed({ADDR})
    st.record(ADDR, GOOD)
    monkeypatch.setattr(ble_adverts._listener, "store", st)
    for cfg, expect in [({"beta_readers": True, "bluetooth_enabled": True}, True),
                        ({"beta_readers": False, "bluetooth_enabled": True}, False),
                        ({"beta_readers": True, "bluetooth_enabled": False}, False)]:
        m = DeviceMonitor(use_watchers=False, cfg=Cfg(cfg))
        out = m._earbuds([_dev()])
        assert calls[-1] is expect
        assert (out[0].parts is not None) is expect
    assert DeviceMonitor(use_watchers=False, cfg=None)._earbuds([_dev()])[0].parts is None


def test_ui_text_all_languages():
    parts = ((100, False), (80, True), (None, False))
    assert i18n_earbuds.parts_text(parts, "en") == "L\u00a0100\u00a0% · R\u00a0⚡\u00a080\u00a0% · Case\u00a0—"
    assert i18n_earbuds.parts_text(None) == ""
    for lang in i18n_earbuds.STRINGS:
        txt = i18n_earbuds.parts_text(parts, lang)
        assert "{" not in txt and "100\u00a0%" in txt and "—" in txt
    i18n.set_language("es")
    try:
        d = _dev(battery=80, parts=parts)
        pm = build_panel_model([d], (), True, 20, True, lang="es")
        row = pm.connected[0]
        assert "I\u00a0100\u00a0%" in row.parts_text and row.parts_text not in row.status_text
        assert row.parts_text in build_popup_content(d).lines
    finally:
        i18n.set_language("en")
    assert build_panel_model([_dev(battery=80)], (), True, 20, True).connected[0].parts_text == ""


def test_strings_parity():
    import re
    ph = lambda s: set(re.findall(r"\{(\w+)\}", s))
    en = i18n_earbuds.STRINGS["en"]
    assert set(i18n_earbuds.STRINGS) == set(i18n.LANGUAGES)
    for lang, t in i18n_earbuds.STRINGS.items():
        assert set(t) == set(en) and all(k.startswith("eb_") for k in t)
        assert all(ph(t[k]) == ph(en[k]) for k in en)
