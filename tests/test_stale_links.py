"""Backlog 16: the stale wired-only Known entry goes away once the unit link is known."""
import time

from taskbar_battery_widget import device_history as dh
from taskbar_battery_widget.models import Device, visibility_key
from taskbar_battery_widget.stale_links import drop_stale_wired

T = time.time()
USB, RX = "logi:c33e:ff", "logi:c547:01"
KU, KR = visibility_key(USB), visibility_key(RX)


class FakeCfg:
    def __init__(self, **v):
        self.v = {"device_aliases": {}, "custom_icons_device": {}, "device_order": [],
                  "hidden_devices": [], **v}
        self.sets = 0

    def get(self, k):
        return self.v[k]

    def set(self, k, val):
        self.sets += 1
        self.v[k] = val


def dev(i, link="usb", connected=True):
    return Device(id=i, name="G915 X LS", kind="keyboard", battery=80, connected=connected, link=link)


def hist(tmp_path):
    h = dh.DeviceHistory(tmp_path)
    h.update([dev(USB)], T)            # the wired-only entry seen before the link was learned
    h.update([dev(RX, "2.4ghz")], T + 10)
    assert h.knows(KU) and h.knows(KR)
    return h


def test_stale_entry_dropped_and_settings_carried(tmp_path):
    h, cfg = hist(tmp_path), FakeCfg(device_aliases={KU: "Teclado"}, custom_icons_device={KU: "a.png"},
                                     device_order=[KU, "x"], hidden_devices=[KU])
    log_file = dh.device_log_path(tmp_path)
    before = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
    h.flush()
    assert drop_stale_wired(h, cfg, {USB: RX}, [dev(RX)]) == [KU]
    assert not h.knows(KU) and h.knows(KR)
    assert cfg.v["device_aliases"] == {KR: "Teclado"}
    assert cfg.v["custom_icons_device"] == {KR: "a.png"}
    assert cfg.v["device_order"] == [KR, "x"]
    assert cfg.v["hidden_devices"] == [KU]              # the hidden flag is never carried
    assert dh.DeviceHistory(tmp_path).knows(KU) is False        # persisted
    assert (log_file.read_text(encoding="utf-8") if log_file.exists() else "") == before


def test_target_own_settings_win(tmp_path):
    h = hist(tmp_path)
    cfg = FakeCfg(device_aliases={KU: "Old", KR: "Mine"}, custom_icons_device={KU: "a.png", KR: "b.png"},
                  device_order=["x", KR, KU])
    drop_stale_wired(h, cfg, {USB: RX}, [dev(RX)])
    assert cfg.v["device_aliases"] == {KR: "Mine"}
    assert cfg.v["custom_icons_device"] == {KR: "b.png"}
    assert cfg.v["device_order"] == ["x", KR]
    assert not h.knows(KU)


def test_connected_entry_is_never_removed(tmp_path):
    h, cfg = hist(tmp_path), FakeCfg(device_aliases={KU: "Teclado"})
    assert drop_stale_wired(h, cfg, {USB: RX}, [dev(USB), dev(RX)]) == []
    assert h.knows(KU) and cfg.v["device_aliases"] == {KU: "Teclado"}


def test_idempotent(tmp_path):
    h, cfg = hist(tmp_path), FakeCfg(device_aliases={KU: "Teclado"})
    assert drop_stale_wired(h, cfg, {USB: RX}, [dev(RX)]) == [KU]
    sets = cfg.sets
    snap = dict(cfg.v)
    assert drop_stale_wired(h, cfg, {USB: RX}, [dev(RX)]) == []
    assert cfg.sets == sets and cfg.v == snap and h.knows(KR)


def test_no_link_no_change(tmp_path):
    h, cfg = hist(tmp_path), FakeCfg(device_aliases={KU: "Teclado"})
    assert drop_stale_wired(h, cfg, {}, [dev(RX)]) == []
    assert h.knows(KU)

