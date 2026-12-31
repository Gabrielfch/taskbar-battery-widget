"""Device report engine with fake devices only: content, privacy, exclusions, read-only access, time limits."""
import asyncio
import re
import threading
import time
from types import SimpleNamespace

import pytest

from taskbar_battery_widget import __version__, device_report as dr, hid_win, scanner, wireless
from taskbar_battery_widget.hid_win import HidInfo
from taskbar_battery_widget.models import Device
from tests import _wireless_helpers as helpers

REAL_COLLECT_PAIRED = scanner._collect_paired
CFG = {"wireless_enabled": True, "bluetooth_enabled": True, "beta_readers": False, "razer_dongle_wake": False,
       "dualsense_bt_extended": True}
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
def _no_real_bluetooth(monkeypatch):
    """The three WinRT entry points fail the test unless it installs its own fake (see _fake_scanner).
    Recorded and checked afterwards: the report swallows whatever a guarded call raises."""
    used: list[str] = []

    def forbid(name):
        async def fn(*_a, **_k):
            used.append(name)
            raise AssertionError(f"real Bluetooth use: {name}")
        return fn
    for name in ("_collect_paired", "scan", "is_radio_on"):
        monkeypatch.setattr(scanner, name, forbid(name))
    yield
    assert used == [], "a test reached the real Bluetooth layer"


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
    for call, _start in list(dr._inflight.values()):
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


@pytest.mark.parametrize("enabled,word", [(True, "on"), (False, "off")])
def test_playstation_extended_reports_line(enabled, word):
    app = section(report(cfg=dict(CFG, dualsense_bt_extended=enabled)), "App")
    assert f"PlayStation extended Bluetooth reports: {word}" in app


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
                                 "xinput: 1 device(s)", "  XInput: 40 %, not charging, connected, usb"]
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
    assert section(text, "Listening").strip() == "No vendor collection to listen to"


def test_paired_bluetooth_devices_only_type_and_flags():
    paired = [dr.BtDevice("mouse", True, False), dr.BtDevice("headphones", False, True)]
    text = report(bt=lambda: (paired, []))
    assert section(text, "Paired Bluetooth devices").splitlines() == [
        "headphones: not connected, Windows reports a battery level: yes",
        "mouse: connected, Windows reports a battery level: no"]
    assert section(report(bt=lambda: (None, [])), "Paired Bluetooth devices") == "Bluetooth is turned off"
    assert section(report(), "Paired Bluetooth devices") == "none"


def _fake_scanner(monkeypatch, devices=(), radio=True, paired=()):
    async def radio_on():
        return radio

    async def scan():
        return list(devices)

    async def collect_paired(strict=False):
        assert strict, "the report must notice a failing query"
        return [{"address": a, "name": "Zed", "is_le": False} for a in paired]
    monkeypatch.setattr(scanner, "is_radio_on", radio_on)
    monkeypatch.setattr(scanner, "scan", scan)
    monkeypatch.setattr(scanner, "_collect_paired", collect_paired)


def test_scan_bluetooth_keeps_types_and_addresses_only(monkeypatch):
    devices = [SimpleNamespace(kind="mouse", connected=1, battery=40, name="Zed"),
               SimpleNamespace(kind="keyboard", connected=0, battery=None, name="Zed")]
    paired = ["A1:B2:C3:D4:E5:F6", "00:00:00:00:00:00", None, "11-22-33-44-55-66"]
    _fake_scanner(monkeypatch, devices, paired=paired)
    found, addresses = dr.scan_bluetooth()
    assert addresses == [MAC, bytes.fromhex("112233445566")]
    assert [(d.kind, d.connected, d.has_battery) for d in found] == [("mouse", True, True),
                                                                     ("keyboard", False, False)]
    _fake_scanner(monkeypatch, radio=False, paired=paired)
    assert dr.scan_bluetooth() == (None, [MAC, bytes.fromhex("112233445566")])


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
                                                name="Maria's Buds")], paired=["A1:B2:C3:D4:E5:F6"])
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
    line = text.splitlines()[-1]
    assert line.endswith(f" ... ({len(frame)} bytes)")
    shown = line.split(" ... ")[0].split()
    assert len(shown) == dr.MAX_BYTES and shown[-5:] == ["**"] * 5, shown[-5:]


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


def test_too_many_different_contents_leave_nothing():
    vendor = hid(col=2)
    for count, kept in ((dr.MAX_DISTINCT, True), (dr.MAX_DISTINCT + 1, False), (dr.MAX_DISTINCT + 20, False)):
        sent = frames(count) + frames(1) + [bytes([4, 0xEE])]
        captures = dr.listen([vendor], 0.2, handle_factory=Factory({vendor.path: sent}))
        assert captures[0].total == len(sent)
        assert captures[0].contents[3] == (set(frames(count)) if kept else None), count
        assert captures[0].contents[4] == {bytes([4, 0xEE])}
        dr._inflight.clear()
        text = section(report([vendor], listen_too=True, factory=Factory({vendor.path: sent})), "Listening")
        assert ("many different contents, left out" in text) is not kept
        assert ("03 00 00" in text) is kept


def test_a_keyboard_elsewhere_does_not_change_another_device():
    other_keyboard = hid(0x2222, 0x3333, page=1, usage=6)
    vendor = hid()
    captures = dr.listen([other_keyboard, vendor], 0.2, handle_factory=Factory({vendor.path: frames(8)}))
    assert not captures[0].keyboard and len(captures[0].contents[3]) == 8


def typed(rid, codes):
    """Press and release report of every key, as a keyboard mirrors them in a vendor collection."""
    out = []
    for code in codes:
        out += [bytes([rid, 0, code, 0]), bytes([rid, 0, 0, 0])]
    return out


def keyboard_listening(per_collection, usage=6):
    keys = hid(page=1, usage=usage, col=1)
    vendors = [hid(col=2 + n) for n in range(len(per_collection))]
    factory = Factory({v.path: sent for v, sent in zip(vendors, per_collection)})
    text = section(report([keys, *vendors], listen_too=True, factory=factory), "Listening")
    assert factory.opened == [v.path for v in vendors]
    return text


def assert_no_keys(text, codes):
    data = [ln.split("(has a keyboard")[0].split()[1:] for ln in text.splitlines() if "has a keyboard" in ln]
    assert data, text
    shown = {token for tokens in data for token in tokens}
    assert shown <= {"00", "??"}, shown
    assert not {f"{c:02x}" for c in codes} & shown
    assert not re.search(r"\d+ reports", text) and "reports received" in text


# HID usage codes of the typed keys
ABBAAB = [0x04, 0x05, 0x05, 0x04, 0x04, 0x05]
HUNTER42 = [0x0B, 0x18, 0x11, 0x17, 0x08, 0x15, 0x21, 0x1F]
PIN = [0x5C, 0x59, 0x60, 0x5A]                  # keypad 4 1 8 2


def test_typing_in_one_collection_shows_no_key():
    assert_no_keys(keyboard_listening([typed(0x30, ABBAAB)]), ABBAAB)


def test_typing_spread_over_collections_shows_no_key():
    per = [typed(0x30, HUNTER42[n:n + 2]) for n in range(0, 8, 2)]
    assert_no_keys(keyboard_listening(per), HUNTER42)


def test_typing_spread_over_report_ids_shows_no_key():
    codes = list(range(0x04, 0x14))
    sent = [r for n in range(8) for r in typed(0x30 + n, codes[2 * n:2 * n + 2])]
    text = keyboard_listening([sent])
    assert_no_keys(text, codes)
    assert text.count("has a keyboard") == 8


def test_typing_on_a_numeric_keypad_shows_no_key():
    assert_no_keys(keyboard_listening([typed(0x30, PIN)], usage=7), PIN)


def test_a_constant_level_of_a_keyboard_is_shown():
    text = keyboard_listening([[bytes([7, 2, 0x55, 1])] * 3])
    assert "07 02 55 01  (has a keyboard: changing bytes hidden)" in text
    assert "??" not in text and "reports received" in text


def test_a_silent_keyboard_collection():
    assert "  0 reports" in keyboard_listening([[]])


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


def past_its_budget(name):
    """Age the hung call: right after a time-out it can still be a clock tick inside its budget, and is waited for."""
    call, start = dr._inflight[name]
    dr._inflight[name] = (call, start - 60)


def test_hung_enumeration(release):
    calls = []
    fn = hung(release, calls, [])
    text = timed(lambda: report(enumerate_fn=fn, enum_s=0.1, listen_too=True))
    assert section(text, "HID interfaces").endswith("Not available: timed out")
    past_its_budget("enum")
    text = timed(lambda: report(enumerate_fn=fn, enum_s=0.1))
    assert "Not available: still hung from an earlier report" in text
    assert len(calls) == 1


def test_hung_bluetooth(release):
    calls = []
    fn = hung(release, calls, ([], []))
    text = timed(lambda: report([hid()], bt=fn, bt_s=0.1))
    assert section(text, "Paired Bluetooth devices") == "Not available: timed out"
    assert "1234:5678" in text
    past_its_budget("bluetooth")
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
    assert dr._inflight["listen"][0].wait(5.0)
    assert late.closed


def test_reports_received_before_a_hung_read_are_kept(release, monkeypatch):
    monkeypatch.setattr(dr, "LISTEN_MARGIN_S", 0.2)
    handle = Handle([bytes([3, 0x42])], on_empty=lambda: release.wait(30))
    text = timed(lambda: report([hid()], listen_too=True, factory=lambda p, in_len=64: handle, listen_s=0.2))
    listening = section(text, "Listening")
    assert "Incomplete: timed out" in listening and "  03 42" in listening
    release.set()
    assert dr._inflight["listen"][0].wait(5.0)
    assert handle.closed


def test_cancel_stops_listening_early():
    cancel = threading.Event()
    info = hid()
    handle = Handle([bytes([3, 0x42])], on_empty=cancel.set)
    seen = []
    text = timed(lambda: report([info], listen_too=True, factory=lambda p, in_len=64: handle, listen_s=20.0,
                                cancel=cancel, on_listening=lambda: seen.append(1)))
    assert seen == [1] and "[Listening]" in text
    assert dr._inflight["listen"][0].wait(2.0)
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
    state["infos"] = [scan_info(v) for v in (0x046D, 0x1532, 0x0951, 0x054C, *wireless.EXTRA_VENDOR_IDS)] + [scan_info(0x3554, 0xF50F)]
    real_scan()
    assert set(reader_match._CHECKS) | {"logitech", "razer"} <= set(real_last_scan()[1])


# ------------------------------------------------------------------ 8. addresses, whatever the source says
LE = bytes.fromhex("c0ffee123456")


def bytes_line(*payload):
    return bytes([9, 1]) + b"".join(payload) + bytes([0, 0xFF])


@pytest.mark.parametrize("bluetooth,radio", [(False, True), (False, False), (True, False), (True, True)])
def test_addresses_are_masked_with_the_source_or_the_radio_off(monkeypatch, bluetooth, radio):
    _fake_scanner(monkeypatch, radio=radio, paired=["a1:b2:c3:d4:e5:f6", "C0:FF:EE:12:34:56"])   # classic, LE
    info = hid()
    factory = Factory({info.path: [bytes_line(MAC, LE[::-1])]})
    text = report([info], listen_too=True, factory=factory, bt=dr.scan_bluetooth,
                  cfg={"bluetooth_enabled": bluetooth})
    assert section(text, "Listening").splitlines()[-1].strip() == "09 01" + " **" * 12 + " 00 ff"
    paired = section(text, "Paired Bluetooth devices")
    assert paired == ("The Bluetooth source is off" if not bluetooth else
                      "Bluetooth is turned off" if not radio else "none")


@pytest.mark.parametrize("bluetooth", [True, False])
@pytest.mark.parametrize("keyboard", [True, False])
@pytest.mark.parametrize("failure", ["raises", "hangs"])
def test_without_the_addresses_no_content_is_shown(release, bluetooth, keyboard, failure):
    info = hid(col=2)
    infos = [info] + ([hid(page=1, usage=6, col=1)] if keyboard else [])
    factory = Factory({info.path: [bytes_line(MAC)] * 2})
    bt = _boom if failure == "raises" else hung(release, [], ([], []))
    text = timed(lambda: report(infos, listen_too=True, factory=factory, bt=bt, bt_s=0.1,
                                cfg={"bluetooth_enabled": bluetooth}))
    listening = section(text, "Listening")
    assert "contents left out: the addresses to hide in them are not known" in listening
    assert "09 01" not in listening and "a1 b2" not in listening and "has a keyboard" not in listening


@pytest.mark.parametrize("bluetooth", [True, False])
def test_the_address_in_a_bluetooth_hid_path_is_masked(bluetooth):
    usb = hid()
    factory = Factory({usb.path: [bytes_line(MAC, MAC[::-1])]})
    text = report([usb, bt_hid(page=1, usage=6)], listen_too=True, factory=factory,
                  cfg={"bluetooth_enabled": bluetooth})
    assert "09 01" + " **" * 12 + " 00 ff" in section(text, "Listening")


# ------------------------------------------------------------------ 9. names and text in captures
@pytest.mark.parametrize("encoding", ["ascii", "utf-16-le", "utf-16-be"])
@pytest.mark.parametrize("name", ["kusbe", "KUSBE", "KusBe"])
def test_a_short_user_name_is_masked_in_any_case(monkeypatch, encoding, name):
    monkeypatch.setenv("USERNAME", "kusbe")
    payload = name.encode(encoding)
    shown = listen_text([bytes_line(payload)]).splitlines()[-1].split()
    assert shown[:2] == ["09", "01"] and shown[-1] == "ff"      # the zero next to UTF-16 may be hidden too
    assert all(token == "**" for token, byte in zip(shown[2:], payload) if byte)


def test_an_accented_name_in_utf8_is_masked(monkeypatch):
    monkeypatch.setenv("USERNAME", "kusbe")
    payload = "Jos\u00e9 Mu\u00f1oz".encode()
    shown = listen_text([bytes_line(payload)]).splitlines()[-1].split()
    assert shown[2:-2] == ["**"] * len(payload)


def test_a_short_accented_user_name_is_masked_in_another_case(monkeypatch):
    monkeypatch.setenv("USERNAME", "\u00cd\u00f1igo")                   # "Inigo" with accents
    payload = "\u00cd\u00d1IGO".encode()                                # the same name in capitals
    shown = listen_text([bytes_line(payload)]).splitlines()[-1].split()
    assert shown[2:-2] == ["**"] * len(payload), shown


def test_binary_data_with_high_bytes_is_not_taken_for_text():
    frame = bytes.fromhex("07fffe8081c39000e9ff5502c8d4 a0 bf f0 9f 99 c3 01 e2 82".replace(" ", ""))
    assert listen_text([frame]).splitlines()[-1].strip() == frame.hex(" ")


# ------------------------------------------------------------------ 10. what is not listened to
def test_collections_with_stored_text_or_unit_ids_are_left_out_and_counted():
    refused = [hid(page=0xFF60, usage=0x61, col=1), hid(0x046D, 0x0A66, page=0xFFA0, col=2),
               hid(0x1050, 0x0407, col=3), hid(0x2C97, 0x0001, col=4), hid(0x534C, 0x0001, col=5),
               hid(0x1209, 0x53C1, col=6), hid(0x1D50, 0x60FC, col=7), hid(0x20A0, 0x4108, col=8)]
    allowed = [hid(0x1209, 0x0001, col=9), hid(0x1D50, 0x0001, col=10), hid(page=0xFF60, usage=0x62, col=11)]
    factory = Factory()
    text = section(report(refused + allowed, listen_too=True, factory=factory), "Listening")
    assert factory.opened == [i.path for i in allowed]
    assert "8 collection(s) not listened to: they may carry unit ids or stored text" in text
    assert "their source is off" not in text and "too many" not in text


def test_left_out_because_the_source_is_off_is_counted():
    factory = Factory()
    text = section(report([hid(col=1), hid(col=2), bt_hid()], listen_too=True, factory=factory,
                          cfg={"wireless_enabled": False}), "Listening")
    assert "2 collection(s) not listened to: their source is off" in text and len(factory.opened) == 1


def test_left_out_because_there_are_too_many_is_counted():
    infos = [hid(col=n) for n in range(dr.MAX_COLLECTIONS + 3)]
    factory = Factory()
    text = section(report(infos, listen_too=True, factory=factory), "Listening")
    assert len(factory.opened) == dr.MAX_COLLECTIONS
    assert "3 collection(s) not listened to: too many" in text


@pytest.mark.parametrize("infos,enum_fails,reason", [
    ([], True, "Not done: the HID interfaces are not available"),
    ([], False, "No vendor collection to listen to"),
    ([hid(page=1, usage=6)], False, "No vendor collection to listen to"),
])
def test_no_listening_is_announced_when_nothing_can_be_heard(infos, enum_fails, reason):
    seen = []
    kwargs = {"enumerate_fn": _boom} if enum_fails else {}
    text = report(infos, listen_too=True, on_listening=lambda: seen.append(1), **kwargs)
    assert section(text, "Listening").strip() == reason and seen == []


# ------------------------------------------------------------------ 11. a report cancelled and started again
def test_a_call_still_inside_its_budget_is_reused(release, monkeypatch):
    cancel = threading.Event()
    calls = []

    def enum():
        calls.append("enum")
        release.wait(30)
        return [hid()]

    def bt():
        calls.append("bt")
        cancel.set()
        release.wait(30)
        return [dr.BtDevice("mouse", True, True)], []
    first = timed(lambda: report(enumerate_fn=enum, bt=bt, cancel=cancel, enum_s=20.0, bt_s=20.0))
    assert "cancelled" in first
    wait = dr._wait

    def release_then_wait(*args):               # both calls are already chosen when the report starts waiting
        release.set()
        return wait(*args)
    monkeypatch.setattr(dr, "_wait", release_then_wait)
    text = timed(lambda: report(enumerate_fn=enum, bt=bt, enum_s=20.0, bt_s=20.0))
    assert sorted(calls) == ["bt", "enum"]
    assert "1234:5678  Widget" in text
    assert section(text, "Paired Bluetooth devices") == "mouse: connected, Windows reports a battery level: yes"


def test_a_cancelled_call_past_its_budget_is_hung(release):
    cancel = threading.Event()
    calls = []

    def enum():
        calls.append(1)
        cancel.set()
        release.wait(30)
        return []
    timed(lambda: report(enumerate_fn=enum, cancel=cancel, enum_s=0.2))
    past_its_budget("enum")
    text = timed(lambda: report(enumerate_fn=enum, enum_s=0.2))
    assert "Not available: still hung from an earlier report" in text and len(calls) == 1


# ------------------------------------------------------------------ 12. reader results
def test_result_of_a_source_that_is_off(monkeypatch):
    scan_outcomes(monkeypatch, {"audeze": ok(dev("audeze:4b19"))})
    assert "result of audeze: not read (its source is off)" in report([hid(**AUDEZE)],
                                                                     cfg={"wireless_enabled": False})
    pad = hid(0x054C, 0x0CE6, 1, 5, 78, path=rf"\\?\hid#{BT_GUID}_vid&0002054c_pid&0ce6#1#{{x}}")
    assert "result of dualsense: not read (its source is off)" in report([pad], cfg={"bluetooth_enabled": False})


def test_an_absorbed_cable_entry_is_reported_as_answered(monkeypatch):
    scan_outcomes(monkeypatch, {"logitech": wireless.ReaderOutcome("ok", (), ("logi:c08b:ff",))})
    text = report([hid(0x046D, 0xC08B, 0xFF00, 1, 7, 7)])
    assert "result of logitech: answered; shown as part of the entry of its receiver" in text


def test_a_reading_without_hid_entry_is_listed_by_vid_pid(monkeypatch):
    scan_outcomes(monkeypatch, {"audeze": ok(dev("audeze:4b19", 37))})
    assert "  3329:4B19: 37 %, not charging" in section(report(), "Readers")
    assert "3329:4B19:" not in section(report([hid(**AUDEZE)]), "Readers")


def test_an_id_that_is_not_understood_never_appears(monkeypatch):
    ids = ["weird:deadbeef99", "bt:a1b2c3d4e5f6", "hyperx:a1b2c3d4e5f6", "logi:a1b2c3d4e5f6:01",
           "lenovo:0f9e8d"]
    scan_outcomes(monkeypatch, {"misc": ok(*[dev(i) for i in ids])})
    text = report()
    assert section(text, "Readers").count("unknown interface: ") == len(ids)
    assert_private(text)


def test_a_remembered_value_says_so(monkeypatch):
    old = dev("audeze:4b19", 20)
    old.idle, old.updated = True, time.time() - 7200
    scan_outcomes(monkeypatch, {"audeze": ok(old)})
    assert "remembered value from 2.0 h ago, not a new reading" in report([hid(**AUDEZE)])
    old.updated = None
    assert "remembered value, not a new reading" in report([hid(**AUDEZE)])


def test_an_xinput_interface_names_xinput():
    path = r"\\?\hid#vid_045e&pid_028e&ig_00#3&1&0&0000#{x}"
    text = report([hid(0x045E, 0x028E, 1, 5, 16, 0, path=path)])
    assert "-> xinput" in section(text, "HID interfaces")


# ------------------------------------------------------------------ 13. wireless: absorbed ids, sources off
def test_last_scan_carries_the_absorbed_ids(rig, real_last_scan, monkeypatch):
    from taskbar_battery_widget import areson, hidpp
    state, _calls = rig
    state["infos"] = [scan_info(0x046D, 0xC539), scan_info(0x25A7, 0xFA07)]
    monkeypatch.setattr(hidpp, "take_absorbed_ids", lambda: {"logi:c08b:ff": "logi:c539:01"})
    monkeypatch.setattr(areson, "take_absorbed_ids", lambda: frozenset({"areson:fa08"}))
    real_scan()
    outcomes = real_last_scan()[1]
    assert outcomes["logitech"].absorbed == ("logi:c08b:ff",) and outcomes["logitech"].status == "ok"
    assert outcomes["areson"].absorbed == ("areson:fa08",)
    assert outcomes["razer"].absorbed == ()


def test_the_monitor_with_both_sources_off_clears_last_scan(rig, real_last_scan, monkeypatch):
    from taskbar_battery_widget.monitor import DeviceMonitor
    real_scan()
    assert real_last_scan() is not None
    scans = []
    monitor = DeviceMonitor(use_watchers=False, cfg={"wireless_enabled": False, "bluetooth_enabled": False},
                            wireless_scan=lambda: scans.append(1) or [])

    async def no_bluetooth():
        return [], False
    monkeypatch.setattr(monitor, "_scan_bluetooth", no_bluetooth)
    asyncio.run(monitor._cycle())
    assert real_last_scan() is None and scans == []


# ------------------------------------------------------------------ 14. product names
@pytest.mark.parametrize("product,secret", [
    ("Headset SN PM2143H0", "2143"), ("Headset S/N 2143H05", "2143"), ("HS80 SN_123456789", "12345"),
    ("Dock SN:ABCD-1234-EF", "1234"), ("Mouse a1.b2.c3.d4.e5.f6", "b2.c3"), ("Mouse A1 B2 C3 D4 E5 F6", "B2 C3"),
])
def test_serials_and_addresses_in_product_names(product, secret):
    shown = dr.safe_product(product)
    assert secret not in shown and "[removed]" in shown, shown


def test_product_names_cannot_add_markdown_or_mentions():
    shown = dr.safe_product("[x](http://e.test) `code` @someone #12 **bold** a|b\\c")
    assert not set("()`@#*|\\") & set(shown), shown


@pytest.mark.parametrize("name", ["G502 X PLUS", "Razer BlackShark V2 HS 2.4", "USB Receiver", "WH-1000XM5", "8BitDo SN30 Pro",
                                  "2.4G Wireless Receiver", "Sensor 2", "HS80 RGB Wireless"])
def test_normal_product_names_stay_whole(person, name):
    assert dr.safe_product(name) == name


# ------------------------------------------------------------------ second review round
def keyboard_capture(frames, addresses=()):
    cap = dr.Capture(hid(), keyboard=True, addresses=tuple(addresses))
    for f in frames:
        cap.add(f)
    return dr._capture_section([cap], list(addresses))


def test_changing_bytes_do_not_uncover_a_text_or_an_address():
    text = "\n".join(keyboard_capture([b"\x05AB12C3456\x01", b"\x05AB12D3456\x01"]))
    assert "05 " + "** " * 9 + "01 " in text
    other = MAC[:-1] + b"\x01"
    text = "\n".join(keyboard_capture([b"\x05\x81" + MAC, b"\x05\x81" + other], [MAC, other]))
    assert "05 81 " + "** " * 6 in text
    # text in only one of the reports hides those bytes too
    text = "\n".join(keyboard_capture([b"\x05Passw0rd", b"\x05" + bytes(8)]))
    assert "05 " + "** " * 8 in text


def test_long_keyboard_report_keeps_its_length_note():
    n = dr.MAX_BYTES + 1
    line = keyboard_capture([bytes(n), bytes(n - 1) + b"\x07"])[-1]
    assert f" 00 ... ({n} bytes)" in line and "??" not in line


def test_accented_name_in_utf16_is_masked():
    text = listen_text([b"\x01" + "José Muñoz".encode("utf-16-le")])
    assert text.splitlines()[-1].split()[:20] == ["01"] + ["**"] * 19


def test_a_failing_windows_query_leaves_the_contents_out(monkeypatch):
    async def fail(*a, **k):
        raise OSError("query failed")

    async def on():
        return True
    monkeypatch.setattr(scanner, "_collect_paired", REAL_COLLECT_PAIRED)
    monkeypatch.setattr(scanner, "_find_all", fail)
    monkeypatch.setattr(scanner, "is_radio_on", on)
    i = hid()
    text = report([i], listen_too=True, bt=dr.scan_bluetooth, factory=Factory({i.path: [b"\x01" + MAC]}))
    assert "Not available: failed (OSError)" in text and "contents left out" in text
    assert "a1 b2" not in text
    import asyncio
    assert asyncio.run(scanner._collect_paired()) == []         # the ordinary scan still skips a failing query


def test_hyperx_level_while_charging_is_marked(monkeypatch):
    scan_outcomes(monkeypatch, {"hyperx": ok(dev("hyperx:1723", 40, charging=True))})
    from taskbar_battery_widget import hyperx
    text = report([hid(0x0951, 0x1723, hyperx.VENDOR_PAGE, 1, hyperx.REPORT_LEN, hyperx.REPORT_LEN)])
    assert "may be from before charging" in text


def test_the_8bitdo_vendor_channel_is_not_listened_to():
    """Its replies to this app's own battery query may carry the unit id."""
    assert not dr.listenable(hid(0x2DC8, 0x2069, page=0xFFA0))
    assert dr.listenable(hid(0x1234, 0x2069, page=0xFFA0))
