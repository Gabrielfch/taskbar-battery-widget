import threading
import time
from types import SimpleNamespace

import pytest

from taskbar_battery_widget import razer_t3 as rt
from tests import _fake_clock

REQ1 = bytes.fromhex("07 00 01 00 00 00 01 07 80 02".replace(" ", "")) + bytes(52) + bytes([0x84, 0])
OK_REPLY = bytes.fromhex("07 02 01 00 00 00 02 07 80 00 61".replace(" ", "")) + bytes(51) + bytes([0xE4, 0])
BUSY_REPLY = bytes.fromhex("07 01 01 00 00 00 02 07 80 00 FF".replace(" ", "")) + bytes(51) + bytes([0x7A, 0])


@pytest.fixture(autouse=True)
def fake_time(monkeypatch):
    return _fake_clock.install(monkeypatch, rt)


def info(pid=0x0A5B, page=0xFF82, usage=1, feat=64, path="p1"):
    return SimpleNamespace(path=path, vid=0x1532, pid=pid, usage_page=page, usage=usage,
                           in_len=64, out_len=64, feat_len=feat)


def reply(txn, status=2, bat=0x61, **kw):
    b = bytearray(OK_REPLY)
    b[1], b[2], b[10] = status, txn, bat
    for k, v in kw.items():
        b[int(k[1:])] = v
    return bytes(b)


class FakeHandle:
    def __init__(self, script, log, path):
        self.script, self.log, self.path = list(script), log, path
        self.sent = []
        self.txn = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def set_feature(self, data):
        self.sent.append(bytes(data))
        self.txn = data[2]
        return True

    def get_feature(self, rid, n):
        assert (rid, n) == (7, 64)
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item(self.txn) if callable(item) else item


def factory(scripts, opened, kwargs_log=None):
    def f(path, in_len=64, feature_only=False):
        opened.append(path)
        if kwargs_log is not None:
            kwargs_log.append(feature_only)
        return FakeHandle(scripts[path], opened, path)
    return f


def run(infos, scripts, opened=None):
    opened = [] if opened is None else opened
    return rt.read(infos, time.monotonic() + 5, None, factory(scripts, opened)), opened


def test_request_bytes():
    assert rt.build_request(7, 0x80, b"\x02", 1) == REQ1
    r = rt.build_request(7, 0x80, b"\x02", 5)
    assert r[2] == 5 and len(r) == 64 and r[62] == 0x84  # txn (byte 2) is outside the XOR range
    r = rt.build_request(7, 0x80, b"\x02", 5)


@pytest.mark.parametrize("args", [(7, 0x81, b"\x02"), (6, 0x80, b"\x02"), (7, 0x80, b"\x03"),
                                  (7, 0x80, b""), (7, 0x00, b"\x02")])
def test_whitelist(args):
    with pytest.raises(ValueError):
        rt.build_request(*args, 1)


def ok(txn):
    return reply(txn)


def test_ok_dongle():
    devs, _ = run([info()], {"p1": [ok]})
    assert len(devs) == 1
    d = devs[0]
    assert (d.id, d.name, d.kind, d.battery, d.connected, d.charging, d.link, d.source) == (
        "razert3:0a5b", "Razer BlackShark V3 X Xbox", "headset", 97, True, False, "2.4ghz", "hid")


def test_busy_then_ok():
    devs, _ = run([info()], {"p1": [lambda t: reply(t, 1, 0xFF)] * 3 + [ok]})
    assert devs[0].battery == 97


def test_busy_always():
    devs, _ = run([info()], {"p1": [lambda t: reply(t, 1, 0xFF)]})
    assert devs == []


def test_live_busy_capture_shape():
    assert rt.parse_reply(BUSY_REPLY, 1) == (1, bytes([0, 0xFF]))
    assert rt.parse_reply(OK_REPLY, 1) == (2, bytes([0, 0x61]))


def test_no_data_and_bad_status():
    assert run([info()], {"p1": [lambda t: reply(t, 2, 0xFF)]})[0] == []
    assert run([info()], {"p1": [lambda t: reply(t, 2, 101)]})[0] == []
    assert run([info()], {"p1": [lambda t: reply(t, 3)]})[0] == []


def test_wired_only_same_id_usb():
    devs, _ = run([info(pid=0x0A54, path="w")], {"w": [ok]})
    assert devs[0].id == "razert3:0a5b" and devs[0].link == "usb" and devs[0].battery == 97


def test_dongle_ok_skips_cable():
    devs, opened = run([info(pid=0x0A54, path="w"), info()], {"p1": [ok], "w": [ok]})
    assert opened == ["p1"] and devs[0].link == "2.4ghz"


def test_dongle_busy_falls_back_to_cable():
    devs, opened = run([info(), info(pid=0x0A54, path="w")],
                       {"p1": [lambda t: reply(t, 1, 0xFF)], "w": [ok]})
    assert opened == ["p1", "w"] and devs[0].link == "usb"


@pytest.mark.parametrize("kw", [dict(page=0xFF90), dict(feat=0), dict(page=0x000C), dict(usage=2)])
def test_wrong_collection_not_opened(kw):
    devs, opened = run([info(**kw)], {"p1": [ok]})
    assert devs == [] and opened == []


def test_handle_exception_is_swallowed():
    devs, _ = run([info()], {"p1": [OSError("boom")]})
    assert devs == []

    def bad(path, **kw):
        raise RuntimeError("x")
    assert rt.read([info()], time.monotonic() + 5, None, bad) == []


def test_other_txn_ignored():
    devs, _ = run([info()], {"p1": [lambda t: reply(t + 1)]})
    assert devs == []
    devs, _ = run([info()], {"p1": [lambda t: reply(t + 1, bat=10), ok]})
    assert devs[0].battery == 97


def test_feature_only_fallback():
    seen, opened = [], []

    def f(path, in_len=64, feature_only=False):
        seen.append(feature_only)
        if feature_only:
            raise OSError("no")
        return FakeHandle([ok], opened, path)
    devs = rt.read([info()], time.monotonic() + 5, None, f)
    assert seen == [True, False] and devs[0].battery == 97


def test_cancel():
    ev = threading.Event()
    ev.set()
    assert rt.read([info()], time.monotonic() + 5, ev, factory({"p1": [ok]}, [])) == []
