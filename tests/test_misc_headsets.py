import random
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from taskbar_battery_widget import misc_headsets as mh
from tests._fake_clock import install as _install_clock


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch):
    """Silent fake handles must not burn the real read budget: time advances instantly."""
    return _install_clock(monkeypatch, mh, sys.modules[__name__])


@pytest.fixture(autouse=True)
def clear_steady():
    """Smoothing state is module-level; start every test from nothing."""
    mh._steady.clear()


class FakeHandle:
    """responder(pkt) -> list of input reports queued after each write / set_feature."""

    def __init__(self, responder=None, fail_write=False):
        self.responder = responder
        self.fail_write = fail_write
        self.sent = []
        self.features = []
        self.queue = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def drain(self):
        self.queue = []

    def _on(self, pkt):
        if self.responder:
            self.queue.extend(self.responder(bytes(pkt)))

    def write(self, pkt, timeout_ms=1000):
        self.sent.append(bytes(pkt))
        if self.fail_write:
            return False
        self._on(pkt)
        return True

    def set_feature(self, data):
        self.features.append(bytes(data))
        if self.fail_write:
            return False
        self._on(data)
        return True

    def read(self, timeout_ms=0):
        if self.queue:
            return self.queue.pop(0)
        time.sleep(min(timeout_ms, 20) / 1000)
        return None


def info(vid, pid, page, usage, n, path="p", product="", feat=0):
    return SimpleNamespace(vid=vid, pid=pid, path=path, usage_page=page, usage=usage, in_len=n,
                           out_len=n, feat_len=feat, product=product)


def run(h, infos, budget=1.0, cancel=None):
    return mh.read(infos, time.monotonic() + budget, cancel, handle_factory=lambda p, in_len=64: h)


def test_vendor_ids():
    assert set(mh.VENDOR_IDS) == {0x17EF, 0x3837, 0x291D}


# ------------------------------------------------------------------ Lenovo
LEN = (0x17EF, 0xA07D, 0xFF07, 0x222, 61)


def len_reply(cmd=1, err=0, level=55, rid=0x27, n=61):
    b = bytearray(n)
    b[0], b[1], b[2], b[7] = rid, cmd, err, level
    return bytes(b)


def test_lenovo_request_bytes():
    r = mh.build_lenovo_request(1)
    assert len(r) == 61 and r[:2] == b"\x24\x01" and r[2:] == bytes(59)


@pytest.mark.parametrize("cmd", [0x00, 0x02, 0x0E, 0x07, 0x15])
def test_lenovo_whitelist(cmd):
    with pytest.raises(ValueError):
        mh.build_lenovo_request(cmd)


def test_lenovo_parse():
    assert mh.parse_lenovo_status(len_reply(level=55)) == ("ok", 55)
    assert mh.parse_lenovo_status(len_reply(err=1)) == ("off", None)


@pytest.mark.parametrize("buf", [None, b"", len_reply(cmd=2), len_reply(rid=0x24), len_reply(n=60),
                                 len_reply(level=200)])
def test_lenovo_parse_ignores(buf):
    assert mh.parse_lenovo_status(buf) is None


def test_lenovo_read_uses_feature_report():
    h = FakeHandle(lambda p: [len_reply(cmd=2), len_reply(level=88)])
    out = run(h, [info(*LEN, feat=61)])
    assert h.sent == [] and h.features == [mh.build_lenovo_request(1)]
    d = out[0]
    assert (d.id, d.name, d.battery, d.charging, d.connected, d.link) == (
        "lenovo:a07d", "Lenovo Wireless VoIP Headset", 88, False, True, "2.4ghz")


def test_lenovo_headset_off():
    out = run(FakeHandle(lambda p: [len_reply(err=1)]), [info(*LEN, feat=61)])
    assert out[0].connected is False and out[0].battery is None


def test_lenovo_silent_yields_nothing():
    out = run(FakeHandle(lambda p: []), [info(*LEN, feat=61)], budget=0.4)
    assert out == []


def test_lenovo_set_feature_failure_yields_nothing():
    out = run(FakeHandle(None, fail_write=True), [info(*LEN, feat=61)])
    assert out == []


def test_lenovo_requires_feature_length():
    h = FakeHandle(lambda p: [len_reply()])
    assert run(h, [info(*LEN, feat=0)]) == [] and h.features == []


# ------------------------------------------------------------------ MCHOSE
X9 = (0x3837, 0x6045, 0xFF90, 0x01, 64)
V9 = (0x291D, 0x385D, 0xFF90, 0x01, 64)


def mc_reply(pct=50, state=2, rid=0x55, typ=0x65):
    return bytes([rid, typ, pct, state]) + bytes(60)


def test_mchose_request_bytes():
    r = mh.build_mchose_request(1)
    assert len(r) == 64 and r[:4] == b"\x55\x65\x01\x00" and r[4:] == bytes(60)


@pytest.mark.parametrize("q", [0, 2, 0x10, 0xFF])
def test_mchose_whitelist(q):
    with pytest.raises(ValueError):
        mh.build_mchose_request(q)


@pytest.mark.parametrize("buf", [None, b"", b"\x55\x65\x32", mc_reply(state=1), mc_reply(state=7),
                                 mc_reply(rid=0x56), mc_reply(typ=0x66), mc_reply(pct=101), mc_reply(pct=0),
                                 mh.build_mchose_request(1)])
def test_mchose_parse_ignores(buf):
    assert mh.parse_mchose_battery(buf) is None


@pytest.mark.parametrize("pct,state,want", [
    (60, 0x02, (60, False, True)),          # issue 30, captured from the dongle: 55 65 3c 02
    (40, 0x00, (40, False, True)),          # firmwares that send no charge state
    (50, 0x03, (50, True, True)),
    (100, 0x04, (100, False, True)),
    (0, 0x1A, (None, False, False)),        # headset off: never 0 %
    (30, 0x1A, (None, False, False)),
    (1, 0x02, (1, False, True)),
])
def test_mchose_parse_states(pct, state, want):
    assert mh.parse_mchose_battery(mc_reply(pct, state)) == want


@pytest.mark.parametrize("model,dev_id,name", [
    (X9, "mchose:6045", "MCHOSE X9 Wireless"),
    (V9, "mchose:385d", "MCHOSE V9 Pro Wireless"),
])
def test_mchose_read(model, dev_id, name):
    h = FakeHandle(lambda p: [mc_reply(state=7, pct=1), mc_reply(pct=50)])
    out = run(h, [info(*model)])
    assert h.sent == [mh.build_mchose_request(1)]
    d = out[0]
    assert (d.id, d.name, d.battery, d.connected, d.charging, d.link) == (
        dev_id, name, 50, True, False, "2.4ghz")


@pytest.mark.parametrize("reply,battery,charging,connected", [
    (mc_reply(40, 0), 40, False, True), (mc_reply(70, 3), 70, True, True), (mc_reply(0, 0x1A), None, False, False)])
def test_mchose_read_reports_state(reply, battery, charging, connected):
    d, = run(FakeHandle(lambda p: [p, reply]), [info(*V9)])        # our request read back first
    assert (d.battery, d.charging, d.connected) == (battery, charging, connected)


def test_mchose_silent_yields_nothing():
    out = run(FakeHandle(lambda p: []), [info(*X9)], budget=0.4)
    assert out == []


def test_mchose_write_failure():
    assert run(FakeHandle(None, fail_write=True), [info(*X9)]) == []


# ------------------------------------------------------------------ MCHOSE V9 steady level
def feed(f, levels, start=0.0):
    """One reading every 30 s; the levels shown."""
    return [f.update(lv, False, start + i * 30.0) for i, lv in enumerate(levels)]


@pytest.mark.parametrize("run_len", [1, 11, 20])
def test_steady_alternation_holds_level(run_len):
    """Issue 30: the dongle alternates between two steps for hours."""
    shown = feed(mh.SteadyLevel(), [60 if (i // run_len) % 2 == 0 else 50 for i in range(12 * 120)])
    assert len(set(shown[10:])) == 1


def test_steady_discharge_with_noise_never_rises():
    rng = random.Random(1)
    real = [68 - 30 * i / 3600 for i in range(3600)]        # 68 -> 38 in 30 h
    shown = feed(mh.SteadyLevel(), [int((r + rng.gauss(0, 3)) // 10 * 10) for r in real])
    assert shown == sorted(shown, reverse=True)
    assert all(abs(s - r) <= 10 for s, r in zip(shown, real))


@pytest.mark.parametrize("low,want", [(89, 60), (90, 50)])
def test_steady_lowers_when_three_quarters_are_below(low, want):
    f = mh.SteadyLevel()
    feed(f, [60] * 120)
    assert feed(f, [50] * low, start=3600)[-1] == want


def test_steady_first_reading_was_the_rare_step():
    shown = feed(mh.SteadyLevel(), [50] + [60] * 20)
    assert shown[:9] == [50] * 9 and set(shown[9:]) == {60}


def test_steady_start_on_the_rare_step_is_corrected_after_a_window():
    shown = feed(mh.SteadyLevel(), [50] * 12 + [60, 60, 60, 60, 50] * 60)
    assert shown[118] == 50 and set(shown[119:]) == {60}


def test_steady_silences_do_not_shorten_the_window():
    """A few low readings after each silence must not lower the level (a headset switched on and off)."""
    f = mh.SteadyLevel()
    feed(f, [60] * 120)
    for session in range(1, 4):
        assert set(feed(f, [50] * 11 + [60] * 29, start=session * 7200.0)) == {60}


@pytest.mark.parametrize("level,want", [(70, 70), (30, 30), (60, 50), (40, 50)])
def test_steady_jump_after_a_silence(level, want):
    f = mh.SteadyLevel()
    feed(f, [50] * 20)
    assert f.update(level, False, 600.0 + 1800) == want


def test_steady_charging_passes_raw_and_restarts():
    f = mh.SteadyLevel()
    feed(f, [50] * 20)
    assert [f.update(lv, True, 600.0 + lv) for lv in (70, 80)] == [70, 80]
    assert f.update(60, False, 720.0) == 60                 # unplugged: starts again from this reading


def test_steady_charge_without_charge_state():
    """Firmwares that answer state 00 on the cable: two steps up are no alternation."""
    f = mh.SteadyLevel()
    feed(f, [30] * 120)
    shown = feed(f, [40] * 30 + [50] * 30, start=3600)
    assert set(shown[:31]) == {30} and set(shown[31:]) == {50}


@pytest.mark.parametrize("before", [1, 5, 9, 200])
def test_steady_level_kept_by_the_dongle_after_a_charge(before):
    """Issue 30: it stays at 60 after charging and jumps to 100 once the headset is switched off and on."""
    f = mh.SteadyLevel()
    f.update(60, True, 0.0)
    shown = feed(f, [60] * before + [100] * 30, start=30.0)
    assert set(shown[:before + 1]) == {60} and set(shown[before + 1:]) == {100}


def test_steady_rise_shows_the_lower_of_the_two_readings():
    f = mh.SteadyLevel()
    feed(f, [50] * 120)
    assert feed(f, [70, 100, 100], start=3600) == [50, 70, 100]


def test_steady_false_rise_corrects_itself():
    f = mh.SteadyLevel()
    feed(f, [20] * 120)
    shown = feed(f, [60, 60] + [20] * 10, start=3600)
    assert shown[1] == 60 and set(shown[9:]) == {20}


def test_steady_v9_jump_after_switching_off_and_on():
    replies = [(60, 2), (60, 2), (0, 0x1A), (100, 2), (100, 2)]
    shown = [run(FakeHandle(lambda p, r=r: [mc_reply(*r)]), [info(*V9)])[0].battery for r in replies]
    assert shown == [60, 60, None, 60, 100]


def test_steady_single_high_reading_is_ignored():
    f = mh.SteadyLevel()
    feed(f, [50] * 120)
    assert set(feed(f, [100] + [50, 100] * 10 + [50] * 20, start=3600)) == {50}


def test_steady_single_step_up_needs_a_whole_window():
    f = mh.SteadyLevel()
    feed(f, [50] * 120)
    shown = feed(f, [60] * 120, start=3600)
    assert set(shown[:-1]) == {50} and shown[-1] == 60


def test_steady_v9_keeps_level_across_reads():
    def level(*state):
        return run(FakeHandle(lambda p: [mc_reply(*state)]), [info(*V9)])[0].battery
    assert level(60, 2) == 60
    assert level(50, 2) == 60
    assert level(0, 0x1A) is None and list(mh._steady[V9[:2]].samples) == [60, 50]      # off: not a reading
    assert level(50, 3) == 50


def test_steady_x9_not_filtered():
    assert [run(FakeHandle(lambda p, lv=lv: [mc_reply(lv, 2)]), [info(*X9)])[0].battery for lv in (60, 50)] == [60, 50]


# ------------------------------------------------------------------ shared behaviour
@pytest.mark.parametrize("kw", [
    dict(vid=0x17EF, pid=0x0001, page=0xFF07, usage=0x222, n=61),   # unknown pid
    dict(vid=0x0951, pid=0xA07D, page=0xFF07, usage=0x222, n=61),   # wrong vendor
    dict(vid=0x17EF, pid=0xA07D, page=0xFF00, usage=0x222, n=61),   # wrong usage page
    dict(vid=0x17EF, pid=0xA07D, page=0xFF07, usage=1, n=61),       # wrong usage
    dict(vid=0x17EF, pid=0xA07D, page=0xFF07, usage=0x222, n=32),   # wrong report length
    dict(vid=0x3837, pid=0x385D, page=0xFF90, usage=1, n=64),       # V9 pid under X9 vendor
    dict(vid=0x047F, pid=0x02EE, page=0xFFA2, usage=3, n=64),       # Plantronics BT600: not handled
])
def test_collection_selection(kw):
    h = FakeHandle(lambda p: [mc_reply()])
    infos = [info(kw["vid"], kw["pid"], kw["page"], kw["usage"], kw["n"])]
    assert run(h, infos) == [] and h.sent == [] and h.features == []


def test_deadline_before_write():
    h = FakeHandle(lambda p: [mc_reply()])
    assert run(h, [info(*X9)], budget=-1) == [] and h.sent == []


def test_cancel_before_write():
    ev = threading.Event()
    ev.set()
    h = FakeHandle(lambda p: [mc_reply()])
    assert run(h, [info(*X9)], cancel=ev) == [] and h.sent == []


def test_cancel_while_waiting_yields_nothing():
    ev = threading.Event()

    def responder(pkt):
        ev.set()
        return []
    assert run(FakeHandle(responder), [info(*X9)], cancel=ev) == []


def test_multiple_models_in_one_scan():
    handles = {"a": FakeHandle(lambda p: [mc_reply(pct=30)]),
               "b": FakeHandle(lambda p: [len_reply(level=70)])}
    infos = [info(*X9, path="a"), info(*LEN, path="b", feat=61)]
    out = mh.read(infos, time.monotonic() + 2, None,
                  handle_factory=lambda path, in_len=64: handles[path])
    assert sorted((d.id, d.battery) for d in out) == [("lenovo:a07d", 70), ("mchose:6045", 30)]


def test_never_raises():
    def boom(path, in_len=64):
        raise RuntimeError("x")
    assert mh.read([info(*X9)], time.monotonic() + 1, None, handle_factory=boom) == []
    assert mh.read(None, time.monotonic() + 1, None, handle_factory=boom) == []
