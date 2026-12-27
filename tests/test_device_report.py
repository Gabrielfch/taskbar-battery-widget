"""Device report engine with fake devices only: content, privacy, exclusions, read-only access, time limits."""
import re
import threading
import time
from types import SimpleNamespace

import pytest

from taskbar_battery_widget import __version__, device_report as dr, hid_win, scanner, wireless
from taskbar_battery_widget.hid_win import HidInfo
from taskbar_battery_widget.models import Device
from tests import _wireless_helpers as helpers

CFG = {"wireless_enabled": True, "bluetooth_enabled": True, "beta_readers": False, "razer_dongle_wake": False}
MAC = bytes.fromhex("a1b2c3d4e5f6")
SERIAL = "SN9876543210XY"
BT_GUID = "{00001124-0000-1000-8000-00805f9b34fb}"
SECRET_PATH = r"\\?\hid#vid_1234&pid_5678#7&deadbeef99&0&0000#{secret}"


def hid(vid=0x1234, pid=0x5678, page=0xFF00, usage=1, in_len=64, out_len=64, feat=0, mi=0, col=None,
        product="Widget", path=None):
    if path is None:
        c = "" if col is None else f"&col{col:02d}"
        path = rf"\\?\hid#vid_{vid:04x}&pid_{pid:04x}&mi_{mi:02x}{c}#7&1a2b&0&0000#{{x}}"
    return HidInfo(path, vid, pid, page, usage, in_len, out_len, feat, product)


def bt_hid(product="Maria's Keyboard", page=0xFF00, usage=1):
    path = rf"\\?\hid#{BT_GUID}_vid&0002abcd_pid&0001#8&a1b2c3d4e5f6&0&0000#{{x}}"
    return hid(0xABCD, 0x0001, page, usage, product=product, path=path)


class Handle:
    """Listen-only fake: any request to the device is recorded as a violation."""

    def __init__(self, reports=(), violations=None, fail=None, on_empty=None):
        self.queue = list(reports)
        self.violations = [] if violations is None else violations
        self.closed = False
        self.fail = fail
        self.on_empty = on_empty

    def read(self, timeout_ms=0):
        if self.queue:
            return self.queue.pop(0)
        if self.fail:
            raise self.fail
        if self.on_empty:
            self.on_empty()
        return None

    def close(self):
        self.closed = True

    def _forbidden(self, name):
        self.violations.append(name)
        raise AssertionError(name)

    def write(self, *a, **k):
        self._forbidden("write")

    def set_feature(self, *a, **k):
        self._forbidden("set_feature")

    def get_feature(self, *a, **k):
        self._forbidden("get_feature")

    def get_input_report(self, *a, **k):
        self._forbidden("get_input_report")


class Factory:
    def __init__(self, reports=None):
        self.reports = reports or {}            # path -> reports
        self.opened: list[str] = []
        self.handles: list[Handle] = []
        self.violations: list[str] = []

    def __call__(self, path, in_len=64):
        self.opened.append(path)
        handle = Handle(self.reports.get(path, ()), self.violations)
        self.handles.append(handle)
        return handle


def report(infos=(), listen_too=False, cfg=None, factory=None, bt=None, **kw):
    kw.setdefault("listen_s", 0.2)
    return dr.build_report({**CFG, **(cfg or {})}, listen_too, enumerate_fn=kw.pop("enumerate_fn", lambda: list(infos)),
                           bluetooth_fn=bt or (lambda: ([], [])), handle_factory=factory or Factory(), **kw)


def section(text, name):
    return text.split(f"[{name}]\n", 1)[1].split("\n\n[", 1)[0]


def scan_outcomes(monkeypatch, outcomes, age=4.0):
    monkeypatch.setattr(wireless, "last_scan", lambda: None if outcomes is None else (age, outcomes))


def ok(*devices):
    return wireless.ReaderOutcome("ok", tuple(devices))


def dev(id_, battery=55, link="2.4ghz", charging=False, name="Name"):
    return Device(id=id_, name=name, kind="mouse", battery=battery, connected=True, charging=charging, link=link)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    dr._inflight.clear()
    scan_outcomes(monkeypatch, None)
    yield
    dr._inflight.clear()


@pytest.fixture
def release():
    """Event that hung fakes wait on; set at teardown, then every guarded call must have ended."""
    ev = threading.Event()
    yield ev
    ev.set()
    for call in list(dr._inflight.values()):
        assert call.wait(5.0), "a worker thread was left behind"


# ------------------------------------------------------------------ 1. content
def test_header_and_sources(monkeypatch):
    monkeypatch.setattr(dr, "windows_version", lambda: "11 (build 26300)")
    text = report(cfg={"beta_readers": True, "bluetooth_enabled": False})
    app = section(text, "App")
    assert f"Version: {__version__} (" in app
    assert "Windows: 11 (build 26300)" in app
    assert "Source 2.4 GHz and USB: on" in app and "Source Bluetooth: off" in app
    assert "Beta readers: on" in app
    assert section(text, "Paired Bluetooth devices") == "The Bluetooth source is off"
    assert section(text, "Listening").strip() == "Not requested"


def test_inventory_lines():
    infos = [hid(0x3329, 0x4B19, 0xFF13, 1, 62, 62, 0, mi=3, col=2, product="Audeze Maxwell"),
             hid(0x3329, 0x4B19, 0x000C, 1, 2, 0, 0, mi=1, product="Audeze Maxwell"),
             hid(0x9999, 0x0001, 0xFF00, 7, 8, 9, 10, product="")]
    text = section(report(infos), "HID interfaces")
    assert "3329:4B19  Audeze Maxwell\n" in text
    assert "  FF13:0001 (interface 3, collection 2)  in 62  out 62  feature 0  -> audeze" in text
    assert "  000C:0001 (interface 1)  in 2  out 0  feature 0  -> no reader" in text
    assert "9999:0001  no product name\n" in text
    assert "  FF00:0007 (interface 0)  in 8  out 9  feature 10  -> no reader" in text
    assert text.index("interface 1)") < text.index("interface 3,")


AUDEZE = dict(vid=0x3329, pid=0x4B19, page=0xFF13, usage=1, in_len=62, out_len=62)


@pytest.mark.parametrize("outcomes,expected", [
    (None, "no scan yet"),
    ({}, "not run"),
    ({"audeze": ok(dev("audeze:4b19", 73, charging=True))}, "73 %, charging, connected, 2.4ghz"),
    ({"audeze": ok(dev("audeze:4b19", None))}, "no battery level, not charging, connected, 2.4ghz"),
    ({"audeze": ok()}, "no answer"),
    ({"audeze": ok(dev("audeze:4b20"))}, "no answer"),
    ({"audeze": wireless.ReaderOutcome("timeout")}, "timed out"),
    ({"audeze": wireless.ReaderOutcome("error")}, "failed"),
    ({"audeze": wireless.ReaderOutcome("hung")}, "still hung from an earlier scan"),
])
def test_reader_result(monkeypatch, outcomes, expected):
    scan_outcomes(monkeypatch, outcomes)
    text = report([hid(**AUDEZE)])
    assert f"  result of audeze: {expected}\n" in section(text, "HID interfaces") + "\n"


def test_readers_section_and_xinput(monkeypatch):
    scan_outcomes(monkeypatch, {"xinput": ok(dev("xinput:0", 40, link="usb")),
                                "jabra": wireless.ReaderOutcome("timeout"), "audeze": ok()}, age=12.4)
    text = section(report(), "Readers")
    assert text.splitlines() == ["Latest scan: 12 s ago", "audeze: 0 device(s)", "jabra: timeout",
                                 "xinput: 1 device(s)", "  40 %, not charging, connected, usb"]
    scan_outcomes(monkeypatch, None)
    assert section(report(), "Readers") == "No scan has finished yet"


def test_cable_pid_shows_the_dongle_reading(monkeypatch):
    scan_outcomes(monkeypatch, {"razer-t3": ok(dev("razert3:0a5b", 66))})
    info = hid(0x1532, 0x0A54, 0xFF82, 1, 64, 64, 64)
    text = report([info], cfg={"beta_readers": True})
    assert "-> razer-t3 (beta)" in text and "result of razer-t3: 66 %" in text


def test_beta_off(monkeypatch):
    scan_outcomes(monkeypatch, {})
    info = hid(0x1532, 0x0A5B, 0xFF82, 1, 64, 64, 64)
    assert "result of razer-t3: not run (beta readers are off)" in report([info])


def test_known_pid_with_another_layout():
    text = report([hid(0x3329, 0x4B19, 0x000C, 1, 2, 0, product="Audeze Maxwell")])
    assert "-> no reader" in text
    assert "  known to audeze, but no collection has the expected layout" in text


def test_empty_inventory_and_no_listenable():
    text = report([], listen_too=True)
    assert section(text, "HID interfaces").endswith("none")
    assert "no vendor collection to listen to" in section(text, "Listening")


def test_paired_bluetooth_devices_only_type_and_flags():
    paired = [dr.BtDevice("mouse", True, False), dr.BtDevice("headphones", False, True)]
    text = report(bt=lambda: (paired, []))
    assert section(text, "Paired Bluetooth devices").splitlines() == [
        "headphones: not connected, Windows reports a battery level: yes",
        "mouse: connected, Windows reports a battery level: no"]
    assert section(report(bt=lambda: None), "Paired Bluetooth devices") == "Bluetooth is turned off"
    assert section(report(), "Paired Bluetooth devices") == "none"


def _fake_scanner(monkeypatch, devices, radio=True):
    async def radio_on():
        return radio

    async def scan():
        return devices
    monkeypatch.setattr(scanner, "is_radio_on", radio_on)
    monkeypatch.setattr(scanner, "scan", scan)


def test_scan_bluetooth_keeps_types_and_addresses_only(monkeypatch):
    _fake_scanner(monkeypatch, [
        SimpleNamespace(kind="mouse", connected=1, battery=40, address="A1:B2:C3:D4:E5:F6", name="Zed"),
        SimpleNamespace(kind="keyboard", connected=0, battery=None, address="00:00:00:00:00:00", name="Zed"),
        SimpleNamespace(kind="other", connected=0, battery=None, address=None, name="Zed")])
    paired, addresses = dr.scan_bluetooth()
    assert addresses == [MAC]
    assert [(d.kind, d.connected, d.has_battery) for d in paired] == [
        ("mouse", True, True), ("keyboard", False, False), ("other", False, False)]
    _fake_scanner(monkeypatch, [], radio=False)
    assert dr.scan_bluetooth() is None


# ------------------------------------------------------------------ 2. privacy
PERSON = {"USERNAME": "zoraidaq", "COMPUTERNAME": "ZORPC-77", "USERDOMAIN": "ZORDOM",
          "USERPROFILE": r"C:\Users\zoraidaprofile"}
FORBIDDEN = ["a1:b2:c3", "a1-b2-c3", "a1b2c3", "a1 b2 c3 d4", "f6 e5 d4 c3", SERIAL.lower(), "9876543210",
             "zoraida", "zorpc", "zordom", "maria", "deadbeef", "0f9e8d", "\\\\?\\", "hid#", "secret"]


def assert_private(text):
    low = text.lower()
    assert [w for w in FORBIDDEN if w in low] == []


@pytest.fixture
def person(monkeypatch):
    for key, value in PERSON.items():
        monkeypatch.setenv(key, value)


def test_nothing_personal_end_to_end(monkeypatch, person):
    products = ["Mouse A1:B2:C3:D4:E5:F6", "Mouse a1-b2-c3-d4-e5-f6", "Mouse A1B2C3D4E5F6",
                f"Pad {SERIAL}", "Zoraidaq's Mouse", "ZORPC-77 receiver", "ZORDOM headset", "zoraidaprofile pad"]
    infos = [hid(0x1111, n, product=p, path=rf"\\?\hid#vid_1111&pid_{n:04x}#{SERIAL}&deadbeef99&a1b2c3d4e5f6#{{x}}")
             for n, p in enumerate(products)]
    infos.append(bt_hid("Maria's Keyboard"))
    scan_outcomes(monkeypatch, {
        "misc": ok(dev("lenovo:0f9e8d", name="Maria"), dev("sony:0ce6:0f9e8d", name=SERIAL)),
        "xinput": ok(dev("xinput:a1b2c3d4e5f6", name="Zoraidaq pad"))})
    _fake_scanner(monkeypatch, [SimpleNamespace(kind="headphones", connected=True, battery=10,
                                                address="A1:B2:C3:D4:E5:F6", name="Maria's Buds")])
    frame = bytes([2, 0]) + MAC + bytes(4) + MAC[::-1]
    factory = Factory({i.path: [frame] for i in infos})
    text = report(infos, listen_too=True, bt=dr.scan_bluetooth, factory=factory)
    assert factory.opened and "02 00 ** ** ** ** ** ** 00 00 00 00 ** ** ** ** ** **" in text
    assert "Bluetooth, name left out" in text and "[removed]" in text
    assert_private(text)


@pytest.mark.parametrize("product", ["Mouse_zoraidaq", "zoraidaq_receiver"])
def test_user_name_next_to_an_underscore_is_removed(person, product):
    assert_private(report([hid(product=product)]))


def test_ordinary_model_names_survive(person):
    for name in ("LogitechG502", "G903 LIGHTSPEED", "DualSense Wireless Controller"):
        assert dr.safe_product(name) == name


def _boom(*_a, **_k):
    raise OSError(f"cannot open {SECRET_PATH} for zoraidaq {SERIAL}")


@pytest.mark.parametrize("where", ["enum", "bluetooth", "open", "read"])
def test_exception_messages_never_reach_the_text(person, caplog, where):
    info = hid()
    kwargs = {}
    factory = Factory()
    if where == "enum":
        kwargs["enumerate_fn"] = _boom
    if where == "bluetooth":
        kwargs["bt"] = _boom
    if where == "open":
        factory = _boom
    if where == "read":
        def factory(path, in_len=64):
            return Handle(fail=OSError(f"read of {SECRET_PATH} {SERIAL}"))
    text = report([info], listen_too=True, factory=factory, **kwargs)
    expected = {"enum": "Not available: failed (OSError)", "bluetooth": "Not available: failed (OSError)",
                "open": "cannot open", "read": "read failed"}[where]
    assert expected in text
    assert_private(text)


def listen_text(frames, addresses=(), **info):
    i = hid(**info)
    factory = Factory({i.path: frames})
    paired = ([], list(addresses))
    return section(report([i], listen_too=True, bt=lambda: paired, factory=factory), "Listening")


@pytest.mark.parametrize("payload", [MAC, MAC[::-1], b"Maria's Buds", "Maria's Buds".encode("utf-16-le"), b"SN1234"])
def test_addresses_and_text_are_masked_in_captures(payload):
    frame = bytes([9, 0x01]) + payload + bytes([0x00, 0xFF])
    text = listen_text([frame], [MAC])
    line = text.splitlines()[-1].split()
    assert line[:2] == ["09", "01"] and line[-2:] == ["00", "ff"]
    body = line[2:2 + len(payload)]
    # the zero halves of UTF-16 may be hidden too; no character byte may show
    assert all(h == "**" for h, b in zip(body, payload) if b)


def test_a_normal_battery_frame_is_left_intact():
    frame = bytes([0x07, 0x02, 0xD6, 0x0C, 0x00, 0x00, 0x00, 0x55, 0x01]) + b"UUUUUUUU" + bytes(4)
    text = listen_text([frame], [MAC])
    assert text.splitlines()[-1].strip() == frame.hex(" ")


@pytest.mark.parametrize("payload", [MAC, b"Maria's Buds"])
def test_data_cut_at_the_size_limit_is_still_masked(payload):
    """A report longer than MAX_BYTES must not show the first part of an address or a name."""
    frame = bytes([9]) + bytes(dr.MAX_BYTES - 1 - 5) + payload + bytes(8)
    text = listen_text([frame], [MAC], in_len=len(frame))
    shown = text.splitlines()[-1].split()[:dr.MAX_BYTES]
    assert shown[-5:] == ["**"] * 5, shown[-5:]


# ------------------------------------------------------------------ 3. what is listened to
def test_only_vendor_collections_are_opened():
    refused = [hid(page=1, usage=6, col=1), hid(page=1, usage=2, col=2), hid(page=1, usage=4, col=3),
               hid(page=1, usage=5, col=4), hid(page=0x0C, usage=1, col=5), hid(page=0x0D, usage=1, col=6),
               hid(page=0xFF31, usage=0x74, col=7), hid(page=0xFF00, col=8, in_len=0),
               hid(0x046D, 0xC539, page=0xFF00, col=9), hid(0x046D, 0xC539, page=0xFF43, col=10)]
    allowed = [hid(page=0xFF00, col=11), hid(page=0xFFAB, col=12), hid(page=0xFF31, usage=0x75, col=13),
               hid(0x046D, 0x0A66, page=0xFF13, col=14)]
    factory = Factory()
    dr.listen(refused + allowed, 0.05, handle_factory=factory)
    assert factory.opened == [i.path for i in allowed]
    assert all(h.closed for h in factory.handles) and factory.violations == []


def frames(n, rid=3):
    return [bytes([rid, k, 0]) for k in range(n)]


@pytest.mark.parametrize("keyboard,limit", [(True, 3), (False, 8)])
def test_too_many_different_contents_leave_nothing(keyboard, limit):
    vendor = hid(col=2)
    extra = [hid(page=1, usage=6, col=1)] if keyboard else []
    for count, kept in ((limit, True), (limit + 1, False), (limit + 20, False)):
        sent = frames(count) + frames(1) + [bytes([4, 0xEE])]
        factory = Factory({vendor.path: sent})
        captures = dr.listen(extra + [vendor], 0.2, handle_factory=factory)
        assert factory.opened == [vendor.path]
        assert captures[0].total == len(sent)
        assert captures[0].contents[3] == (set(frames(count)) if kept else None), count
        assert captures[0].contents[4] == {bytes([4, 0xEE])}
        dr._inflight.clear()
        text = section(report(extra + [vendor], listen_too=True, factory=Factory({vendor.path: sent})), "Listening")
        assert ("many different contents, left out" in text) is not kept
        assert ("03 00 00" in text) is kept


def test_keyboard_limit_applies_to_the_same_device_only():
    other_keyboard = hid(0x2222, 0x3333, page=1, usage=6)
    vendor = hid()
    captures = dr.listen([other_keyboard, vendor], 0.2, handle_factory=Factory({vendor.path: frames(8)}))
    assert len(captures[0].contents[3]) == 8


def test_arrival_order_and_repeats_do_not_show():
    sent = [bytes([3, k]) for k in (7, 1, 5)]
    info = hid()

    def run(order):
        dr._inflight.clear()
        return section(report([info], listen_too=True, factory=Factory({info.path: order})), "Listening")

    one, two = run(sent), run(list(reversed(sent)))
    assert [ln.strip() for ln in one.splitlines()[-3:]] == ["03 01", "03 05", "03 07"]
    assert one == two
    repeated = run(sent * 3)
    assert repeated.splitlines()[-3:] == one.splitlines()[-3:] and "9 reports" in repeated


@pytest.mark.parametrize("wireless_on,bluetooth_on", [(True, False), (False, True), (False, False), (True, True)])
def test_a_source_that_is_off_is_not_listened_to(wireless_on, bluetooth_on):
    usb, bt = hid(), bt_hid()
    ble = hid(path=r"\\?\hid#{00001812-0000-1000-8000-00805f9b34fb}_dev_vid&02abcd#1#{x}")
    factory = Factory()
    report([usb, bt, ble], listen_too=True, factory=factory,
           cfg={"wireless_enabled": wireless_on, "bluetooth_enabled": bluetooth_on})
    expected = ([usb.path] if wireless_on else []) + ([bt.path, ble.path] if bluetooth_on else [])
    assert factory.opened == expected


def test_no_listening_unless_asked():
    factory = Factory()
    report([hid()], factory=factory)
    assert factory.opened == []


# ------------------------------------------------------------------ 4. read only
@pytest.fixture
def raw(monkeypatch):
    """HidHandle over a fake Win32 layer: records the access mask and every transfer call."""
    state = SimpleNamespace(access=[], calls=[])

    def record(name, result):
        return lambda *a: state.calls.append(name) or result

    k32 = SimpleNamespace(CreateEventW=lambda *a: 5, CloseHandle=lambda h: 1, CancelIoEx=lambda *a: 1,
                          ResetEvent=lambda h: 1, ReadFile=record("ReadFile", 1), WriteFile=record("WriteFile", 1),
                          WaitForSingleObject=lambda *a: hid_win.WAIT_TIMEOUT, GetOverlappedResult=lambda *a: 1)
    fake_hid = SimpleNamespace(HidD_SetFeature=record("SetFeature", 1), HidD_GetFeature=record("GetFeature", 1),
                               HidD_GetInputReport=record("GetInputReport", 1))
    monkeypatch.setattr(hid_win, "_open_raw", lambda p, access, o: state.access.append(access) or 1)
    monkeypatch.setattr(hid_win, "_k32", k32, raising=False)
    monkeypatch.setattr(hid_win, "_hid", fake_hid, raising=False)
    return state


def test_listen_only_handle_has_no_write_access_and_refuses_requests(raw):
    handle = hid_win.HidHandle("p", in_len=8, listen_only=True)
    assert raw.access == [hid_win.GENERIC_READ]
    for call in (lambda: handle.write(b"\x00\x01"), lambda: handle.set_feature(b"\x00"),
                 lambda: handle.get_feature(1, 8), lambda: handle.get_input_report(1, 8)):
        with pytest.raises(OSError):
            call()
    assert raw.calls == []
    assert handle.read(0) is None and raw.calls == ["ReadFile"]
    handle.close()


def test_the_default_listener_opens_read_only(raw):
    captures = dr.listen([hid(), hid(page=1, usage=6)], 0.05)
    assert [c.status for c in captures] == ["ok"]
    assert raw.access == [hid_win.GENERIC_READ]
    assert set(raw.calls) == {"ReadFile"}


def test_a_report_with_listening_never_sends_anything():
    infos = [hid(col=1), hid(col=2, feat=91), bt_hid()]
    factory = Factory({i.path: frames(2) for i in infos})
    report(infos, listen_too=True, factory=factory)
    assert len(factory.opened) == 3 and factory.violations == []
    assert all(h.closed for h in factory.handles)


# ------------------------------------------------------------------ 5. time limits
def timed(fn, limit=3.0):
    start = time.monotonic()
    result = fn()
    assert time.monotonic() - start < limit
    return result


def hung(release, calls, result=None):
    def fn(*_a, **_k):
        calls.append(1)
        release.wait(30)
        return result
    return fn


def test_hung_enumeration(release):
    calls = []
    fn = hung(release, calls, [])
    text = timed(lambda: report(enumerate_fn=fn, enum_s=0.1, listen_too=True))
    assert section(text, "HID interfaces").endswith("Not available: timed out")
    text = timed(lambda: report(enumerate_fn=fn, enum_s=0.1))
    assert "Not available: still hung from an earlier report" in text
    assert len(calls) == 1


def test_hung_bluetooth(release):
    calls = []
    fn = hung(release, calls, ([], []))
    text = timed(lambda: report([hid()], bt=fn, bt_s=0.1))
    assert section(text, "Paired Bluetooth devices") == "Not available: timed out"
    assert "1234:5678" in text
    text = timed(lambda: report([hid()], bt=fn, bt_s=0.1))
    assert section(text, "Paired Bluetooth devices") == "Not available: still hung from an earlier report"
    assert len(calls) == 1


def test_hung_open(release, monkeypatch):
    monkeypatch.setattr(dr, "LISTEN_MARGIN_S", 0.2)
    calls = []
    late = Handle()
    factory = hung(release, calls, late)
    text = timed(lambda: report([hid()], listen_too=True, factory=factory, listen_s=0.1))
    assert "Incomplete: timed out" in section(text, "Listening")
    text = timed(lambda: report([hid()], listen_too=True, factory=factory, listen_s=0.1))
    assert "Incomplete: still hung from an earlier report" in text
    assert len(calls) == 1
    release.set()
    assert dr._inflight["listen"].wait(5.0)
    assert late.closed


def test_reports_received_before_a_hung_read_are_kept(release, monkeypatch):
    monkeypatch.setattr(dr, "LISTEN_MARGIN_S", 0.2)
    handle = Handle([bytes([3, 0x42])], on_empty=lambda: release.wait(30))
    text = timed(lambda: report([hid()], listen_too=True, factory=lambda p, in_len=64: handle, listen_s=0.2))
    listening = section(text, "Listening")
    assert "Incomplete: timed out" in listening and "  03 42" in listening
    release.set()
    assert dr._inflight["listen"].wait(5.0)
    assert handle.closed


def test_cancel_stops_listening_early():
    cancel = threading.Event()
    info = hid()
    handle = Handle([bytes([3, 0x42])], on_empty=cancel.set)
    seen = []
    text = timed(lambda: report([info], listen_too=True, factory=lambda p, in_len=64: handle, listen_s=20.0,
                                cancel=cancel, on_listening=lambda: seen.append(1)))
    assert seen == [1] and "[Listening]" in text
    assert dr._inflight["listen"].wait(2.0)
    assert handle.closed


def test_cancel_during_a_hung_call(release):
    cancel = threading.Event()

    def enum():
        cancel.set()
        release.wait(30)
        return []
    text = timed(lambda: report(enumerate_fn=enum, listen_too=True, cancel=cancel, enum_s=20.0))
    assert "Not available: cancelled" in text and "Not done: cancelled" in text


def test_a_broken_handle_does_not_stop_the_others_and_every_handle_is_closed():
    bad, good = hid(col=1), hid(col=2)
    handles = {bad.path: Handle(fail=OSError("unplugged")), good.path: Handle([bytes([3, 1])])}
    captures = dr.listen([bad, good], 0.2, handle_factory=lambda p, in_len=64: handles[p])
    assert [c.status for c in captures] == ["read failed", "ok"]
    assert captures[1].contents == {3: {bytes([3, 1])}}
    assert all(h.closed for h in handles.values())


def test_default_file_name():
    assert re.fullmatch(r"TaskbarBatteryWidget-device-report-\d{8}-\d{4}\.txt", dr.default_file_name())


# ------------------------------------------------------------------ 7. wireless.last_scan
rig = helpers.rig                       # fixture: fake enumeration and fake readers
scan_info, real_scan = helpers.info, helpers.real_scan
_real_last_scan = wireless.last_scan


@pytest.fixture
def real_last_scan(monkeypatch):
    monkeypatch.setattr(wireless, "last_scan", _real_last_scan)
    return _real_last_scan


def test_last_scan_states(rig, real_last_scan, monkeypatch, release):
    from taskbar_battery_widget import atk, audeze, corsair, jabra
    state, _calls = rig
    state["infos"] = [scan_info(v) for v in (0x3329, 0x0B0E, 0x1B1C, 0x373B)]
    assert real_last_scan() is None
    device = dev("audeze:4b19", 61)

    def fail(*_a, **_k):
        raise OSError("boom")

    def slow(*_a, **_k):
        release.wait(10)
        return []
    monkeypatch.setattr(audeze, "read", lambda *a, **k: [device])
    monkeypatch.setattr(jabra, "read", fail)
    monkeypatch.setattr(corsair, "read", slow)
    monkeypatch.setattr(atk, "read", lambda *a, **k: [])
    monkeypatch.setattr(wireless, "VENDOR_BUDGET_S", 0.3)
    try:
        real_scan()
        age, outcomes = real_last_scan()
        assert 0.0 <= age < 5.0
        assert {n: outcomes[n].status for n in ("audeze", "jabra", "corsair", "atk")} == {
            "audeze": "ok", "jabra": "error", "corsair": "timeout", "atk": "ok"}
        assert [(d.id, d.battery) for d in outcomes["audeze"].devices] == [("audeze:4b19", 61)]
        real_scan()
        assert real_last_scan()[1]["corsair"].status == "hung"
    finally:
        release.set()
        for call in list(wireless._inflight.values()):
            assert call.wait(5.0)


def test_last_scan_is_a_copy_independent_of_the_cache(rig, real_last_scan, monkeypatch):
    from taskbar_battery_widget import audeze
    state, _calls = rig
    state["infos"] = [scan_info(0x3329, 0x4B19)]
    device = dev("audeze:4b19", 61)
    monkeypatch.setattr(audeze, "read", lambda *a, **k: [device])
    out = real_scan()
    device.battery = 1
    out[0].battery = 2
    with wireless._lock:
        wireless._cache["audeze:4b19"][0].battery = 3
    first = real_last_scan()[1]
    assert first["audeze"].devices[0].battery == 61
    first.clear()
    assert "audeze" in real_last_scan()[1]


def test_last_scan_is_cleared_with_both_sources_off(rig, real_last_scan):
    real_scan()
    assert real_last_scan() is not None
    wireless.set_sources(False, False)
    real_scan()
    assert real_last_scan() is None
    wireless.set_sources(True, True)


def test_reader_names_of_the_report_are_the_scan_names(rig, real_last_scan):
    from taskbar_battery_widget import reader_match
    state, _calls = rig
    state["infos"] = [scan_info(v) for v in (0x046D, 0x1532, 0x0951, 0x054C, *wireless.EXTRA_VENDOR_IDS)]
    real_scan()
    assert set(reader_match._CHECKS) | {"logitech", "razer"} <= set(real_last_scan()[1])
