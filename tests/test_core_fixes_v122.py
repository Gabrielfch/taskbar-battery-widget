"""Heartbeat for alerts/history, config safety, forgotten devices and start-with-Windows."""
import asyncio
import contextlib
import logging
import sys
import types
from pathlib import Path

import pytest

from taskbar_battery_widget import app, config, scanner, startup, visibility, whats_new
from taskbar_battery_widget import custom_icons as ci
from taskbar_battery_widget import device_history as dh
from taskbar_battery_widget import monitor as mon
from taskbar_battery_widget.alerts import AlertManager
from taskbar_battery_widget.config import Config
from taskbar_battery_widget.models import Device, visibility_key
from taskbar_battery_widget.tray import TrayController

KEY = visibility_key("bt-1")


def D(id_="bt-1", battery=10, connected=True, **kw):
    return Device(id_, "Headset", "headset", battery, connected, **kw)


# ---- 1. heartbeat --------------------------------------------------------------------------------
def test_monitor_signals_only_fresh_unchanged_cycles(qapp, monkeypatch):
    state = {"bt_fails": False, "hid_fails": False}

    async def is_on():
        return True

    async def scan():
        if state["bt_fails"]:
            raise OSError("boom")
        return []

    def hid():
        if state["hid_fails"]:
            raise OSError("boom")
        return [D("razer:1", 40, link="2.4ghz")]

    monkeypatch.setattr(scanner, "is_radio_on", is_on)
    monkeypatch.setattr(scanner, "scan", scan)
    m = mon.DeviceMonitor(use_watchers=False, wireless_scan=hid)
    published, done = [], []
    m.devices_changed.connect(published.append)
    m.cycle_done.connect(lambda: done.append(1))

    def cycle():
        asyncio.run(m._cycle())

    cycle()
    assert published and not done           # a change is published, not signalled twice
    cycle()
    assert len(done) == 1
    state["hid_fails"] = True
    cycle()
    state.update(hid_fails=False, bt_fails=True)
    cycle()
    assert len(done) == 1                   # cached data is never confirmed as new


def test_heartbeat_is_throttled_and_never_raises():
    clock = [100.0]
    calls = []

    def alert(devices):
        calls.append(devices)
        raise RuntimeError("boom")

    beat = app.Heartbeat(lambda raw: raw, alert, clock=lambda: clock[0])
    beat.beat([])
    beat.mark()                             # on_devices just ran
    beat.beat([1])
    assert not calls
    clock[0] += app.HEARTBEAT_MIN_S
    beat.beat([1])
    beat.beat([1])
    assert calls == [[1]]


def test_stable_reading_repeats_the_alert_and_keeps_the_history_recent(tmp_path):
    cfg = Config(tmp_path / "c.json")
    cfg.set("notification_cooldown_min", 1)
    history, alerts = dh.DeviceHistory(tmp_path), AlertManager(cfg)
    clock, sent = [1_000_000.0], []

    def alert(devices):
        sent.extend(alerts.check(devices, clock[0]))

    beat = app.Heartbeat(lambda raw: app.listed_devices(history, raw, cfg, clock[0]), alert,
                         clock=lambda: clock[0])
    raw = [D()]
    beat.beat(raw)
    clock[0] += 61
    beat.beat(raw)
    assert len(sent) == 2 and history._known[KEY]["ts"] == clock[0]
    history.close()


def test_idle_device_timestamp_does_not_advance(tmp_path):
    history = dh.DeviceHistory(tmp_path)
    history.update([D()], 1_000_000.0)
    history.update([D(idle=True)], 1_000_600.0)          # no `updated` on the reading
    assert history._known[KEY]["ts"] == 1_000_000.0
    history.close()


# ---- 2. config -----------------------------------------------------------------------------------
def test_invalid_config_is_backed_up(tmp_path, caplog):
    path = tmp_path / "config.json"
    path.write_text("{broken", encoding="utf-8")
    (tmp_path / "config.json.bad").write_text("older", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        cfg = Config(path)
    assert not cfg.is_new and cfg.get("low_threshold") == 20
    assert (tmp_path / "config.json.bad").read_text(encoding="utf-8") == "{broken"
    assert "config.json.bad" in caplog.text and str(tmp_path) not in caplog.text


def test_missing_config_is_new_and_bom_is_not_corruption(tmp_path):
    assert Config(tmp_path / "none.json").is_new
    path = tmp_path / "config.json"
    path.write_bytes(b'\xef\xbb\xbf{"low_threshold": 33}')
    assert Config(path).get("low_threshold") == 33 and not (tmp_path / "config.json.bad").exists()


def _locked(monkeypatch, path, failures):
    """read_bytes of `path` raises while failures[0] > 0."""
    real = Path.read_bytes

    def read_bytes(self):
        if self == path and failures[0] > 0:
            failures[0] -= 1
            raise PermissionError("locked")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(config, "READ_RETRY_S", 0)


def test_transient_read_error_is_retried(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"low_threshold": 33}', encoding="utf-8")
    _locked(monkeypatch, path, [config.READ_ATTEMPTS - 1])
    cfg = Config(path)
    assert cfg.get("low_threshold") == 33 and not cfg.unreadable


def test_unreadable_config_is_not_overwritten(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    original = '{"low_threshold": 33, "show_disconnected": true}'
    path.write_text(original, encoding="utf-8")
    failures = [10_000]
    _locked(monkeypatch, path, failures)
    cfg = Config(path)
    assert cfg.unreadable and not cfg.is_new
    assert whats_new.plan_startup(cfg) == whats_new.StartupPlan()
    cfg.set("notifications_enabled", False)
    assert path.read_text(encoding="utf-8") == original
    failures[0] = 0
    cfg.set("stack_devices", True)
    again = Config(path)
    assert (again.get("low_threshold"), again.get("show_disconnected")) == (33, True)
    assert again.get("notifications_enabled") is False and again.get("stack_devices") is True


def test_recovered_config_keeps_the_stored_entries(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    old, new = visibility_key("bt:old"), visibility_key("bt:new")
    stored = Config(path)
    stored.set("device_aliases", {old: "Old"})
    stored.set("hidden_devices", [old])
    failures = [10_000]
    _locked(monkeypatch, path, failures)
    cfg = Config(path)
    cleaned = []
    monkeypatch.setattr(ci, "cleanup_unused", cleaned.append)
    ci.cleanup_for(cfg)
    assert cfg.unreadable and cleaned == []         # its images are not known: delete none
    cfg.set("device_aliases", {new: "New"})         # built on the defaults: the stored alias is not in it
    failures[0] = 0
    cfg.set("hidden_devices", [new])
    again = Config(path)
    assert again.get("device_aliases") == {old: "Old", new: "New"}
    assert again.get("hidden_devices") == [new, old]
    ci.cleanup_for(cfg)
    assert len(cleaned) == 1


def test_save_error_is_logged_once_without_paths(tmp_path, monkeypatch, caplog):
    cfg = Config(tmp_path / "config.json")

    def fail(*_a):
        raise PermissionError(13, "denied", str(tmp_path))

    monkeypatch.setattr(config.os, "replace", fail)
    with caplog.at_level(logging.WARNING):
        cfg.save()
        cfg.save()
    assert caplog.text.count("could not save config.json") == 1 and str(tmp_path) not in caplog.text


# ---- 3. forget a paired Bluetooth device ---------------------------------------------------------
def test_forgotten_device_stays_out_until_it_connects(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(ci, "icons_dir", lambda: tmp_path / "icons")
    cfg = Config(tmp_path / "c.json")
    history = dh.DeviceHistory(tmp_path)
    gone = D(connected=False)
    app.full_device_list(history, [D()], cfg, 1_000_000.0)
    tray = TrayController(cfg)
    tray.set_devices(app.full_device_list(history, [gone], cfg, 1_000_100.0))
    tray.device_forgotten.connect(lambda key, _log: history.forget(key))
    tray._on_forget(KEY, False)
    assert cfg.get("forgotten_devices") == [KEY]
    assert app.full_device_list(history, [gone], cfg, 1_000_200.0) == [] and not history.knows(KEY)
    back = app.full_device_list(history, [D()], cfg, 1_000_300.0)
    assert [d.id for d in back] == ["bt-1"] and cfg.get("forgotten_devices") == [] and history.knows(KEY)
    history.close()


def test_forgotten_list_is_validated_and_bounded(tmp_path):
    cfg = Config(tmp_path / "c.json")
    with pytest.raises(ValueError):
        cfg.set("forgotten_devices", "x")
    for i in range(visibility.FORGOTTEN_MAX + 1):
        visibility.add_forgotten(cfg, visibility_key(f"d{i}"))
    keys = Config(tmp_path / "c.json").get("forgotten_devices")
    assert len(keys) == visibility.FORGOTTEN_MAX and visibility_key("d0") not in keys


# ---- 4. start with Windows -----------------------------------------------------------------------
@pytest.fixture
def registry(monkeypatch):
    """Tiny in-memory stand-in for winreg; the real registry is never touched."""
    values = {(startup.RUN_KEY, startup.VALUE_NAME): "OLD",
              (startup.APPROVED_KEY, startup.VALUE_NAME): bytes([0x03] + [0] * 11)}

    def query(key, name):
        if (key, name) not in values:
            raise FileNotFoundError(name)
        return values[(key, name)], 1

    def delete(key, name):
        query(key, name)
        del values[(key, name)]

    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1, REG_BINARY=3,
        OpenKey=lambda _root, key, *_a: contextlib.nullcontext(key),
        QueryValueEx=query, DeleteValue=delete,
        SetValueEx=lambda key, name, _r, _t, value: values.__setitem__((key, name), value))
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(startup, "build_command", lambda: "NEW")
    return values


def test_sync_updates_the_path_but_keeps_task_manager_off(registry):
    assert startup.sync(True) is False
    assert registry[(startup.RUN_KEY, startup.VALUE_NAME)] == "NEW"
    assert startup.approved_disabled()


def test_legacy_migration_keeps_task_manager_off(registry):
    registry[(startup.RUN_KEY, startup.LEGACY_VALUE_NAME)] = "LEGACY"
    startup.migrate_legacy()
    assert startup.approved_disabled()


def test_explicit_enable_clears_task_manager_off(registry):
    startup.set_enabled(True)
    assert startup.is_enabled()


# ---- 5. dead tray menu ---------------------------------------------------------------------------
def test_tray_has_no_unused_menu(qapp, tmp_path):
    tray = TrayController(Config(tmp_path / "c.json"))
    assert not hasattr(tray, "menu") and tray._tray.contextMenu() is None
