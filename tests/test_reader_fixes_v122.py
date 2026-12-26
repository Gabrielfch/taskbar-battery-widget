"""Regression tests for the reader fixes of 1.22 (fake handles only, no real devices)."""
import threading
import time
from types import SimpleNamespace

import pytest

from taskbar_battery_widget import hid_win, hidpp, hyperx, razer, wireless
from taskbar_battery_widget.models import Device
from tests._fake_clock import install as install_clock
from tests._wireless_helpers import real_scan, rig  # noqa: F401  (rig is a fixture)


def _hid(vid, pid, path, in_len=64, page=1, usage=5, product="", feat_len=64, out_len=0):
    return SimpleNamespace(vid=vid, pid=pid, path=path, usage_page=page, usage=usage, in_len=in_len,
                           out_len=out_len, feat_len=feat_len, product=product)


# ---- a reconnected controller is asked for its extended reports again -------------------------

class _BtPad:
    """Simple 0x01 reports until the feature read, then 0x31 with a battery status."""

    def __init__(self, features):
        self.features, self.extended = features, False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def drain(self):
        pass

    def read(self, timeout_ms=0):
        if not self.extended:
            time.sleep(0.02)
            return bytes([0x01]) + bytes(77)
        report = bytearray(78)
        report[0], report[54] = 0x31, 0x05
        return bytes(report)

    def get_feature(self, report_id, length):
        self.features.append(report_id)
        self.extended = True
        return bytes(length)


def test_reconnected_bt_dualsense_gets_the_feature_read_again(monkeypatch):
    from taskbar_battery_widget import dualsense
    wireless.reset_cache()
    wireless._inflight.clear()
    dualsense._triggered.clear()
    features = []
    present = [_hid(0x054C, 0x0CE6, "hid#{00001124}_pad", in_len=78)]
    infos = list(present)
    monkeypatch.setattr(hid_win, "enumerate_hid",
                        lambda v=None: [i for i in infos if v is None or i.vid in v])
    monkeypatch.setattr(hid_win, "HidHandle", lambda path, **kw: _BtPad(features))
    monkeypatch.setattr(wireless, "_beta", False)
    monkeypatch.setattr(wireless, "_hid_enabled", True)
    monkeypatch.setattr(wireless, "_bluetooth", True)
    try:
        assert [d.battery for d in real_scan() if d.id == "sony:0ce6"] == [55]
        infos.clear()                       # disconnected: it was the only HID device
        real_scan()
        infos.extend(present)
        real_scan()
        assert features == [0x05, 0x05]
    finally:
        wireless.reset_cache()
        dualsense._triggered.clear()


@pytest.mark.parametrize("module,vid", [("sony", 0x054C), ("eightbitdo", 0x2DC8)])
def test_vanished_paths_are_unmarked_for_the_other_readers(rig, module, vid):  # noqa: F811
    import importlib
    mod = importlib.import_module(f"taskbar_battery_widget.{module}")
    state, _calls = rig
    mod._triggered.add("gone")
    state["infos"] = [_hid(0x046D, 0xC539, "other")]
    try:
        real_scan()
        assert "gone" not in mod._triggered
    finally:
        mod._triggered.discard("gone")


# ---- turning "2.4 GHz and USB" off stops the Compx listener -----------------------------------

class _SilentKeyboard:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def read(self, timeout_ms=0):
        time.sleep(0.01)
        return None

    def write(self, data, timeout_ms=0):
        return True


@pytest.mark.parametrize("bluetooth", [True, False])
def test_dongles_off_stops_the_compx_listener(monkeypatch, bluetooth):
    import asyncio

    from taskbar_battery_widget import compx
    from taskbar_battery_widget.monitor import DeviceMonitor
    monkeypatch.setattr(wireless, "_hid_enabled", True)
    monkeypatch.setattr(wireless, "_bluetooth", True)
    compx.stop_all()
    listener = compx._listener_for("kb", lambda path, **kw: _SilentKeyboard(), "compx:fa09")
    cfg = {"wireless_enabled": False, "bluetooth_enabled": bluetooth, "idle_grace_min": 30}
    fake = SimpleNamespace(_wireless_enabled=lambda: False, _bluetooth_enabled=lambda: bluetooth,
                           _wireless_call=None, _last_wireless=[], _cfg=cfg,
                           _wake_hint_ready=SimpleNamespace(emit=lambda: None),
                           _wireless_scan=lambda: [], _filter_sources=lambda d: d)
    try:
        asyncio.run(DeviceMonitor._scan_wireless(fake))
        listener._thread.join(2.0)
        assert not listener.alive() and not compx._listeners
        wireless.set_sources(True, True)            # back on: the next read starts a new one
        again = compx._listener_for("kb", lambda path, **kw: _SilentKeyboard(), "compx:fa09")
        assert again is not listener and again.alive()
    finally:
        compx.stop_all()


def test_a_cycle_with_both_sources_off_still_reaches_the_readers(qapp, monkeypatch):
    import asyncio

    from taskbar_battery_widget.monitor import DeviceMonitor
    calls = []
    monkeypatch.setattr(wireless, "set_sources", lambda *a: calls.append(a))
    m = DeviceMonitor(use_watchers=False, cfg={"wireless_enabled": False, "bluetooth_enabled": False,
                                               "beta_readers": False},
                      wireless_scan=lambda: pytest.fail("no scan with every source off"))
    asyncio.run(m._cycle())
    assert calls == [(False, False)]


# ---- Bluetooth duplicates of Sony controllers -------------------------------------------------

def _pad(id_, name, battery=50, link="bluetooth", connected=True):
    return Device(id=id_, name=name, kind="gamepad", battery=battery, connected=connected, link=link)


def test_dualsense_edge_default_name_matches_windows():
    from taskbar_battery_widget import dualsense

    class Usb(_BtPad):
        def read(self, timeout_ms=0):
            report = bytearray(64)
            report[0], report[53] = 0x01, 0x05
            return bytes(report)

    [d] = dualsense.read_dualsense([_hid(0x054C, 0x0DF2, "usb")], time.monotonic() + 2,
                                   handle_factory=lambda path, **kw: Usb([]))
    assert d.name == "DualSense Edge Wireless Controller"


def test_bluetooth_ds4_merges_with_the_windows_wireless_controller():
    bt = _pad("bt:1", "Wireless Controller", battery=None)
    ds4 = _pad("sony:05c4", "DualShock 4", battery=45)
    assert [d.id for d in wireless.merge_devices([bt], [ds4])] == ["sony:05c4"]


@pytest.mark.parametrize("primary,extra", [
    (_pad("bt:1", "Xbox Wireless Controller"), _pad("sony:05c4", "DualShock 4")),
    (_pad("bt:1", "Wireless Controller", None), _pad("xinput:0", "Xbox Wireless Controller", link="2.4ghz")),
    (_pad("bt:1", "Wireless Controller", None), _pad("sony:05c4", "Wireless Controller", link="usb")),
    (_pad("bt:1", "DualSense Wireless Controller", None),
     _pad("sony:05c4", "Wireless Controller", link="usb")),
    (_pad("bt:1", "Wireless Controller", None), _pad("sony:05c4:usb", "DualShock 4", link="usb")),
])
def test_different_controllers_are_not_merged(primary, extra):
    assert len(wireless.merge_devices([primary], [extra])) == 2


def test_cabled_pad_still_merges_with_its_disconnected_bluetooth_entry():
    bt = _pad("bt:1", "Wireless Controller", battery=None, connected=False)
    usb = _pad("sony:05c4", "Wireless Controller", link="usb")
    assert [d.id for d in wireless.merge_devices([bt], [usb])] == ["sony:05c4"]


# ---- Razer: silent collections, deadline and cancel ------------------------------------------

class _Razer:
    def __init__(self, path, answers, log, on_get=None):
        self.path, self.answers, self.log, self.on_get, self.last = path, answers, log, on_get, b""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def set_feature(self, data):
        self.log.append(self.path)
        self.last = bytes(data)
        return True

    def get_feature(self, rid, n):
        if self.on_get:
            self.on_get()
        if not self.answers:
            return None
        pkt = bytearray(90)
        pkt[0], pkt[1], pkt[5], pkt[6], pkt[7], pkt[9] = 2, self.last[2], 2, 7, self.last[8], 0x80
        pkt[88] = razer.crc(bytes(pkt))
        return b"\x00" + bytes(pkt)


def _mice(*paths):
    return [_hid(0x1532, 0x00A7, p, page=0xFF00, usage=2, feat_len=91) for p in paths]


@pytest.fixture
def razer_clock(monkeypatch):
    for name in ("_answered", "_silent"):
        getattr(razer, name, set()).clear()
    yield install_clock(monkeypatch, razer)
    for name in ("_answered", "_silent"):
        getattr(razer, name, set()).clear()


def test_razer_mouse_behind_silent_collections_is_reached(razer_clock):
    log = []

    def factory(path):
        return _Razer(path, path == "z", log)

    infos = _mice("a", "b", "c", "d", "z")
    assert razer.scan_razer(infos, factory) == []                      # the silent ones use up the budget
    assert [d.battery for d in razer.scan_razer(infos, factory)] == [50]
    log.clear()
    razer.scan_razer(infos, factory)
    assert set(log) == {"z"}                                           # the one that replied goes first
    razer.scan_razer(_mice("a"), factory)
    assert not razer._answered and set(razer._silent) == {"a"}         # vanished paths are forgotten


def test_razer_returns_by_the_callers_deadline(razer_clock):
    start = razer_clock.monotonic()
    razer.scan_razer(_mice("a", "b", "c", "d"), lambda p: _Razer(p, False, []), deadline=start + 0.5)
    assert razer_clock.monotonic() - start < 0.75


def test_razer_cancel_is_checked_before_every_write(razer_clock):
    cancel, log = threading.Event(), []
    razer.scan_razer(_mice("a"), lambda p: _Razer(p, False, log, on_get=cancel.set), cancel)
    assert len(log) == 1


def test_wireless_passes_its_deadline_to_razer(rig, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(razer, "scan_razer",
                        lambda infos, cancel=None, deadline=None: seen.append(deadline) or [])
    before = time.monotonic()
    real_scan()
    assert seen and before < seen[0] <= time.monotonic() + wireless.VENDOR_BUDGET_S


def test_razer_refuses_requests_outside_the_whitelist():
    log = []
    handle = _Razer("p", True, log)
    for request in (razer.build_request(0x1F, 0x07, 0x00, 0x02),       # a SET
                    razer.build_request(0x1F, 0x03, 0x80, 0x02),
                    razer.build_request(0x1F, 0x07, 0x80, 0x02, b"\x01")):
        with pytest.raises(ValueError):
            razer._send(handle, request)
    assert log == []
    assert razer._send(handle, razer.build_request(0x1F, 0x07, 0x84, 0x02)) and log == ["p"]


# ---- a hung Logitech receiver must not lose the healthy ones ----------------------------------

def test_healthy_logitech_groups_return_by_the_callers_deadline(monkeypatch):
    hidpp._group_inflight.clear()
    release = threading.Event()

    def scan_group(group, factory, cancel, suffix):
        if group["pid"] == 1:
            release.wait(10)
        return [Device(id=f"logi:{group['pid']:04x}:01", name="Mouse", kind="mouse", battery=70,
                       connected=True, link="2.4ghz")]

    monkeypatch.setattr(hidpp, "_scan_group", scan_group)
    monkeypatch.setattr(hidpp, "find_hidpp_groups",
                        lambda infos: [{"key": p, "vid": 0x046D, "pid": p} for p in (1, 2)])
    try:
        start = time.monotonic()
        out = hidpp.scan_logitech([object()], deadline=start + 0.3)
        assert [d.id for d in out] == ["logi:0002:01"]
        assert time.monotonic() - start < 1.0
    finally:
        release.set()
        hidpp._group_inflight.clear()


def test_wireless_gives_logitech_its_deadline_and_own_cancel(rig, monkeypatch):  # noqa: F811
    seen = []

    def scan(infos, cancel=None, deadline=None):
        seen.append(deadline)
        cancel.set()                                # as on a hung group
        return []

    monkeypatch.setattr(hidpp, "scan_logitech", scan)
    other = []
    monkeypatch.setattr(razer, "scan_razer",
                        lambda infos, cancel=None, deadline=None: other.append(cancel) or [])
    before = time.monotonic()
    real_scan()
    assert seen and before < seen[0] < time.monotonic() + wireless.VENDOR_BUDGET_S
    assert not other[0].is_set()


# ---- an incomplete HID probe is retried a few times -------------------------------------------

def _fake_windows(monkeypatch, product_failures):
    """One USB interface whose product string read fails `product_failures` times."""
    probes = []

    def attributes(handle, ref):
        ref._obj.VendorID, ref._obj.ProductID = 0x1532, 0x00A7
        return 1

    def caps(preparsed, ref):
        ref._obj.UsagePage = 0xFF00
        return hid_win.HIDP_STATUS_SUCCESS

    def product(handle, buf, size):
        probes.append(1)
        if len(probes) <= product_failures:
            return 0
        buf.value = "Mouse"
        return 1

    fake = SimpleNamespace(HidD_GetAttributes=attributes, HidD_GetPreparsedData=lambda h, ref: 1,
                           HidP_GetCaps=caps, HidD_FreePreparsedData=lambda pp: 1,
                           HidD_GetProductString=product)
    monkeypatch.setattr(hid_win, "_WIN", True)
    monkeypatch.setattr(hid_win, "_hid", fake, raising=False)
    monkeypatch.setattr(hid_win, "_k32", SimpleNamespace(CloseHandle=lambda h: 1), raising=False)
    monkeypatch.setattr(hid_win, "_open_raw", lambda *a: 1)
    monkeypatch.setattr(hid_win, "_interface_paths", lambda: ["usb#retry"])
    monkeypatch.setattr(hid_win, "_info_cache", {})
    monkeypatch.setattr(hid_win, "_probe_tries", {}, raising=False)
    return probes


def test_failed_probe_is_retried_until_it_is_complete(monkeypatch):
    probes = _fake_windows(monkeypatch, product_failures=1)
    names = [hid_win.enumerate_hid()[0].product for _ in range(3)]
    assert names == ["", "Mouse", "Mouse"] and len(probes) == 2


def test_device_without_product_string_is_not_probed_forever(monkeypatch):
    probes = _fake_windows(monkeypatch, product_failures=99)
    for _ in range(6):
        assert hid_win.enumerate_hid()[0].usage_page == 0xFF00
    assert len(probes) == 3


# ---- HyperX: an impossible voltage is not 0 % -------------------------------------------------

@pytest.mark.parametrize("mv", [0, 1, 2999])
def test_hyperx_impossible_voltage_is_no_reading(monkeypatch, mv):
    install_clock(monkeypatch, hyperx)

    class Dongle:
        sent = False

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def drain(self):
            pass

        def write(self, data, timeout_ms=0):
            return True

        def read(self, timeout_ms=0):
            if self.sent:
                hyperx.time.sleep(timeout_ms / 1000)
                return None
            self.sent = True
            return bytes([0x21, 0xFF, 0x05, mv >> 8, mv & 0xFF]) + bytes(15)

    info = _hid(0x0951, 0x16C4, "hx", in_len=20, out_len=20, page=0xFF53, usage=0x0303)
    [d] = hyperx.read_hyperx([info], hyperx.time.monotonic() + 1, handle_factory=lambda p, **kw: Dongle())
    assert d.battery is None and not d.charging
    assert hyperx.voltage_to_percent(mv) is None


# ---- beta readers: merged cable entry and cable-only Razer headset ----------------------------

def test_areson_merged_cable_entry_does_not_linger_in_the_cache(rig, monkeypatch):  # noqa: F811
    from taskbar_battery_widget import areson
    state, _calls = rig
    state["infos"] = [_hid(0x25A7, 0xFA07, "dongle"), _hid(0x25A7, 0xFA08, "cable")]
    ids = [["areson:fa08"], ["areson:fa07", "areson:fa08"]]

    def read(infos, deadline, cancel=None):
        found = [Device(id=i, name="Mouse", kind="mouse", battery=60, connected=True, link="2.4ghz")
                 for i in ids.pop(0)]
        areson._absorbed_ids = frozenset()
        return areson._merge_dongle_and_cable(found)

    monkeypatch.setattr(areson, "read", read)
    monkeypatch.setattr(areson, "_absorbed_ids", frozenset(), raising=False)
    assert [d.id for d in real_scan()] == ["areson:fa08"]           # dongle asleep: cable only
    assert [d.id for d in real_scan()] == ["areson:fa07"]           # both answer: one entry


def test_cable_only_razer_headset_survives_a_missed_read():
    cache = {}
    d = Device(id="razert3:0a5b", name="Razer BlackShark V3 X Xbox", kind="headset", battery=80,
               connected=True, link="usb")
    wireless.apply_cache(cache, [d], {"1532:0a54"}, 100.0)
    assert [x.battery for x in wireless.apply_cache(cache, [], {"1532:0a54"}, 110.0)] == [80]
    assert wireless.apply_cache(cache, [], set(), 120.0) == []
