import time

from taskbar_battery_widget import hidpp


class _Handle:
    """Fake collection: read() blocks for its timeout (like the real one) unless a report is queued."""

    def __init__(self):
        self.q, self.read_timeouts = [], []
        self.on_write = None

    def write(self, pkt, timeout_ms=1000):
        if self.on_write:
            self.on_write(bytes(pkt))
        return True

    def read(self, timeout_ms=0):
        self.read_timeouts.append(timeout_ms)
        if self.q:
            return self.q.pop(0)
        time.sleep(timeout_ms / 1000)
        return None

    def drain(self):
        self.q.clear()

    def close(self):
        pass


def _channel(short, long_):
    handles = {"s": short, "l": long_}
    g = {"short": type("I", (), {"path": "s"})(), "long": type("I", (), {"path": "l"})()}
    return hidpp.Channel(g, lambda path, _n: handles[path])


def test_empty_slot_short_error_does_not_wait_on_long():
    short, long_ = _Handle(), _Handle()
    ch = _channel(short, long_)
    # request goes out on the long collection; the receiver answers ERR_UNKNOWN_DEVICE on the short one
    long_.on_write = lambda pkt: short.q.append(bytes([0x10, pkt[1], 0x8F, pkt[2], pkt[3], 0x09, 0]))
    t0 = time.monotonic()
    state, _ = ch.ping(3, timeout=1.0)
    assert time.monotonic() - t0 < 0.015
    assert state == "absent"
    assert long_.read_timeouts == []            # long never blocked: short answered first
    assert short.read_timeouts[0] == 0          # short is a zero-wait poll


def test_normal_long_reply_still_parsed_and_long_wait_is_short_sliced():
    short, long_ = _Handle(), _Handle()
    ch = _channel(short, long_)
    long_.on_write = lambda pkt: long_.q.append(
        bytes([0x11, pkt[1], pkt[2], pkt[3], 4, 2, 0xA5] + [0] * 13))
    state, ver = ch.ping(1, timeout=1.0)
    assert state == "ok" and ver == (4, 2)
    assert all(t <= 5 for t in long_.read_timeouts)
