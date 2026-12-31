"""Unit tests for the LAMZU / Scyrox Compx mouse reader (fake handles only)."""
import threading
import time
from types import SimpleNamespace

import pytest

from taskbar_battery_widget import hid_win, lamzu, wireless
from taskbar_battery_widget.models import Device

from tests._wireless_helpers import real_scan, rig  # noqa: F401  (rig is a fixture)

REQUEST = bytes.fromhex("0804" + "00" * 14 + "49")


def reply(level=0x64, state=1, mv=4197, length=2, status=0, cmd=4):
    b = bytearray(17)
    b[0], b[1], b[2], b[5], b[6], b[7] = 8, cmd, status, length, level, state
    b[8], b[9] = mv >> 8, mv & 0xFF
    b[16] = (0x55 - sum(b)) & 0xFF
    return bytes(b)


def info(pid=0xF50F, page=0xFF02, usage=2, in_len=17, out_len=17, product="LAMZU MAYA", n=0):
    return SimpleNamespace(vid=0x3554, pid=pid, path=f"hid#vid_3554&pid_{pid:04x}&mi_01&col05#{n}", usage_page=page,
                           usage=usage, in_len=in_len, out_len=out_len, feat_len=0, product=product)


class Factory:
    """Fake handles: `replies` maps a PID to the reports sent after the query."""

    def __init__(self, replies, write_ok=True):
        self.replies, self.write_ok, self.sent, self.opened = replies, write_ok, [], []

    def __call__(self, path, in_len=64):
        self.opened.append(path)
        pid, queue, outer = int(path.split("pid_")[1][:4], 16), [], self

        class H:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def drain(self):
                pass

            def write(self, data, timeout_ms=1000):
                outer.sent.append(bytes(data))
                queue.extend(outer.replies.get(pid, []))
                return outer.write_ok

            def read(self, timeout_ms=0):
                return queue.pop(0) if queue else None
        return H()


@pytest.fixture(autouse=True)
def _short_waits(monkeypatch):
    monkeypatch.setattr(lamzu, "REPLY_WAIT_S", 0.05)
    monkeypatch.setattr(lamzu, "_logged", set())


def run(infos, replies, cancel=None, deadline_s=5.0, **kw):
    f = Factory(replies, **kw)
    return lamzu.read(infos, time.monotonic() + deadline_s, cancel, handle_factory=f), f


# battery payloads published for a real Maya: cable (charging) and 4K receiver (discharging)
MAYA_CABLE = bytes.fromhex("080400000002640110650000000000006d")
MAYA_RECEIVER = bytes.fromhex("0804000000026400105d00000000000076")


def test_published_frames():
    assert len(MAYA_CABLE) == len(MAYA_RECEIVER) == 17
    assert lamzu.parse_reply(MAYA_CABLE) == (100, True)
    assert lamzu.parse_reply(MAYA_RECEIVER) == (100, False)


def test_maya_on_its_cable():
    (d,), f = run([info()], {0xF50F: [MAYA_CABLE]})
    assert (d.id, d.name, d.kind, d.battery, d.charging, d.connected, d.link) == \
        ("lamzu:f50f", "LAMZU MAYA", "mouse", 100, True, True, "usb")
    assert f.sent == [REQUEST]


@pytest.mark.parametrize("state,charging", [(0, False), (1, True), (2, False)])
def test_charging_state(state, charging):
    assert lamzu.parse_reply(reply(55, state)) == (55, charging)


def test_declared_length_is_not_trusted():
    assert lamzu.parse_reply(reply(length=4)) == lamzu.parse_reply(reply(length=2)) == (100, True)


@pytest.mark.parametrize("raw", [
    None, b"", reply()[:16], bytes(17), REQUEST, reply(level=0), reply(level=101), reply(state=3), reply(status=1),
    reply(cmd=3), reply()[:16] + bytes([reply()[16] ^ 1]), b"\x09" + reply()[1:]])
def test_invalid_replies(raw):
    assert lamzu.parse_reply(raw) is None


def test_only_the_battery_request_can_be_sent():
    assert lamzu.ALLOWED_REQUESTS == {REQUEST}
    f = Factory({})
    for frame in (b"", REQUEST[:-1], REQUEST + b"\0", bytes.fromhex("0807" + "00" * 14 + "46")):
        with pytest.raises(ValueError):
            lamzu._send(f("pid_f50f"), frame, 100)
    assert f.sent == []


def test_unrelated_reports_are_skipped():
    out, _ = run([info()], {0xF50F: [bytes([8, 10]) + bytes(15), reply(42, 0)]})
    assert out[0].battery == 42


@pytest.mark.parametrize("kw", [{}, {"write_ok": False}])
def test_no_answer_gives_no_reading(kw):
    out, f = run([info(0xF510, product="LAMZU 4K Receiver")], {}, **kw)
    assert out == [] and f.sent == [REQUEST]


def test_the_collection_layout_must_match():
    others = [info(page=0xFF04), info(usage=1), info(in_len=20), info(out_len=0), info(pid=0xFA09), info(pid=0xF58A)]
    out, f = run(others, {0xF50F: [reply()]})
    assert out == [] and f.opened == []


def test_receiver_name_is_neutral():
    (d,), _ = run([info(0xF510, product="LAMZU 4K Receiver")], {0xF510: [reply(80, 0)]})
    assert (d.id, d.name, d.link, d.charging) == ("lamzu:f510", "LAMZU mouse", "2.4ghz", False)


def test_cable_and_receiver_are_one_mouse():
    infos = [info(), info(0xF510, product="LAMZU 4K Receiver")]
    (d,), f = run(infos, {0xF50F: [reply(70, 1)], 0xF510: [reply(65, 0)]})
    assert (d.id, d.battery, d.charging) == ("lamzu:f510", 70, True)
    assert lamzu.take_absorbed_ids() == {"lamzu:f50f"} and len(f.opened) == 2
    (d,), _ = run(infos, {0xF50F: [reply(70, 1)]})              # its mouse is on the cable: silent receiver
    assert (d.id, d.battery, d.charging) == ("lamzu:f510", 70, True)
    (d,), _ = run(infos, {0xF510: [reply(65, 0)]})              # the cable does not answer
    assert (d.id, d.battery) == ("lamzu:f510", 65) and not lamzu.take_absorbed_ids()


def test_two_mice_with_different_levels_stay_apart():
    out, _ = run([info(), info(0xF510)], {0xF50F: [reply(20, 1)], 0xF510: [reply(90, 0)]})
    assert {d.id: d.battery for d in out} == {"lamzu:f50f": 20, "lamzu:f510": 90}
    assert not lamzu.take_absorbed_ids()


def test_failures_are_logged_once(caplog):
    caplog.set_level("INFO", logger=lamzu.__name__)

    def factory(path, in_len=64):
        raise OSError("private path")
    for _ in range(2):
        lamzu.read([info()], time.monotonic() + 5, handle_factory=factory)
        run([info(0xF510)], {}, write_ok=False)
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["lamzu: f50f could not be read: OSError",
                     "lamzu: f510 could not be read: the request could not be written"]


def test_two_receivers_are_never_merged():
    infos = [info(), info(0xF510), info(0xF50D)]
    out, _ = run(infos, {p: [reply(50, 0)] for p in lamzu.PIDS})
    assert {d.id for d in out} == {"lamzu:f50f", "lamzu:f510", "lamzu:f50d"} and not lamzu.take_absorbed_ids()


def test_cancel_and_deadline_send_nothing():
    ev = threading.Event()
    ev.set()
    for kw in ({"cancel": ev}, {"deadline_s": -1}):
        out, f = run([info()], {0xF50F: [reply()]}, **kw)
        assert out == [] and f.sent == []


def test_a_failing_handle_does_not_stop_the_others():
    good = Factory({0xF510: [reply(33, 0)]})

    def factory(path, in_len=64):
        if "f50f" in path:
            raise OSError("busy")
        return good(path, in_len)
    out = lamzu.read([info(), info(0xF510)], time.monotonic() + 5, handle_factory=factory)
    assert [(d.id, d.battery) for d in out] == [("lamzu:f510", 33)]


def test_enumeration_lets_only_the_listed_ids_through():
    for pid in lamzu.PIDS:
        assert hid_win._path_matches_vendor(rf"\\?\hid#vid_3554&pid_{pid:04x}&mi_01&col05#x", (0x3554,))
    assert not hid_win._path_matches_vendor(r"\\?\hid#vid_3554&pid_f58a&mi_01#x", (0x3554,))


@pytest.mark.parametrize("beta,expected", [(True, ["lamzu"]), (False, [])])
def test_runs_only_with_beta_readers(rig, monkeypatch, beta, expected):  # noqa: F811
    state, calls = rig
    monkeypatch.setattr(wireless, "_beta", beta)
    state["infos"] = [info(), info(pid=0xFA09)]
    real_scan()
    assert [c for c in calls if c[0] == "lamzu"] == [(n, [(0x3554, 0xF50F)]) for n in expected]


def test_a_merged_cable_entry_leaves_the_cache(rig, monkeypatch):  # noqa: F811
    state, _ = rig
    cable = Device(id="lamzu:f50f", name="LAMZU MAYA", kind="mouse", battery=60, connected=True, link="usb")
    both = Device(id="lamzu:f510", name="LAMZU mouse", kind="mouse", battery=61, connected=True, link="2.4ghz")
    state["infos"] = [info()]
    monkeypatch.setattr(lamzu, "read", lambda *a, **k: [cable])
    assert [d.id for d in real_scan()] == ["lamzu:f50f"]
    state["infos"] = [info(), info(0xF510)]
    monkeypatch.setattr(lamzu, "read", lambda *a, **k: [both])
    monkeypatch.setattr(lamzu, "take_absorbed_ids", lambda: frozenset({"lamzu:f50f"}))
    assert [d.id for d in real_scan()] == ["lamzu:f510"]


# battery frame published for a real Scyrox V6: 90 %, discharging
SCYROX_V6 = bytes.fromhex("080400000002" "5a000fec000000000000f2")


def test_published_scyrox_frame():
    assert lamzu.parse_reply(SCYROX_V6) == (90, False)


def test_scyrox_ids_names_and_links():
    (d,), f = run([info(0xF5F7, product="SCYROX 8K Dongle")], {0xF5F7: [SCYROX_V6]})
    assert (d.id, d.name, d.battery, d.charging, d.link) == ("lamzu:f5f7", "SCYROX mouse", 90, False, "2.4ghz")
    assert f.sent == [REQUEST]
    (d,), _ = run([info(0xF5F6, product="")], {0xF5F6: [reply(40, 1)]})
    assert (d.id, d.name, d.link, d.charging) == ("lamzu:f5f6", "SCYROX mouse", "usb", True)


@pytest.mark.parametrize("cable,receiver", [(0xF50F, 0xF5F7), (0xF5F6, 0xF510)])
def test_brands_are_never_merged(cable, receiver):
    out, _ = run([info(cable), info(receiver)], {cable: [reply(50, 1)], receiver: [reply(50, 0)]})
    assert {d.id for d in out} == {f"lamzu:{cable:04x}", f"lamzu:{receiver:04x}"}
    assert not lamzu.take_absorbed_ids()


def test_each_brand_merges_its_own_pair():
    infos = [info(p) for p in (0xF50F, 0xF510, 0xF5F6, 0xF5F7)]
    out, _ = run(infos, {0xF50F: [reply(70, 1)], 0xF510: [reply(70, 0)],
                         0xF5F6: [reply(30, 1)], 0xF5F7: [reply(30, 0)]})
    assert {d.id: d.battery for d in out} == {"lamzu:f510": 70, "lamzu:f5f7": 30}
    assert lamzu.take_absorbed_ids() == {"lamzu:f50f", "lamzu:f5f6"}


def test_the_other_brand_does_not_block_a_merge():
    out, _ = run([info(0xF50F), info(0xF510), info(0xF5F7)], {p: [reply(60, 0)] for p in lamzu.PIDS})
    assert {d.id for d in out} == {"lamzu:f510", "lamzu:f5f7"}
    assert lamzu.take_absorbed_ids() == {"lamzu:f50f"}
