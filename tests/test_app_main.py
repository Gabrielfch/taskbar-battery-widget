"""`app.main()` wiring, with every collaborator replaced: no devices, network, registry, tray or real app."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from taskbar_battery_widget import (about, alerts, app as app_mod, config, detail_log, device_history, hidpp,
                                    integrations, monitor, overlay, remaining, stale_links, startup, stats_window,
                                    taskbar, tray as tray_mod, whats_new, widget as widget_mod)
from taskbar_battery_widget.models import Device, visibility_key


class FakeSignal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


DEVICES = [Device("bt:a", "Keyboard", "keyboard", 80, True), Device("bt:b", "Mouse", "mouse", 5, True)]


@pytest.fixture
def wired(tmp_path, monkeypatch):
    """Doubles for everything `main()` builds; `scenario` is what runs inside the fake event loop."""
    h = SimpleNamespace(scenario=lambda: None, built=[])

    def install(module, name, instance):
        def factory(*_args, **_kwargs):
            h.built.append(name)
            return instance
        monkeypatch.setattr(module, name, factory)
        return instance

    def double(module, name, **signals):
        mock = MagicMock(spec=getattr(module, name))
        for attr, value in signals.items():
            setattr(mock, attr, value)
        return install(module, name, mock)

    h.cfg = config.Config(tmp_path / "config.json")
    install(config, "Config", h.cfg)
    h.monitor = double(monitor, "DeviceMonitor", devices_changed=FakeSignal(), radio_changed=FakeSignal())
    h.widget = double(widget_mod, "TaskbarWidget")
    h.tray = double(tray_mod, "TrayController", device_forgotten=FakeSignal())
    h.overlay = double(overlay, "OverlayController")
    h.integrations = double(integrations, "Integrations")
    h.alerts = double(alerts, "AlertManager")
    h.alerts.check.return_value = []
    h.estimator = double(remaining, "RemainingEstimator", updated=FakeSignal())
    h.estimator.rates.return_value = {}
    h.history = double(device_history, "DeviceHistory")
    h.history.update.side_effect = lambda devices, *_a, **_k: list(devices)
    h.history.is_beta.return_value = False
    h.logger = double(detail_log, "DetailLogger")
    h.stats = double(stats_window, "StatsWindows")
    double(about, "AutoUpdateChecker")

    h.lock = MagicMock()
    h.lock.tryLock.return_value = True
    monkeypatch.setattr(app_mod, "QLockFile", lambda _path: h.lock)

    h.app = MagicMock()
    h.app.aboutToQuit = FakeSignal()

    def run_loop():
        h.scenario()
        h.app.aboutToQuit.emit()
        return 7

    h.app.exec.side_effect = run_loop
    monkeypatch.setattr(app_mod, "QApplication", SimpleNamespace(instance=lambda: h.app))
    monkeypatch.setattr(app_mod.sys, "argv", ["taskbar-battery-widget"])
    monkeypatch.setattr(app_mod.sys, "frozen", False, raising=False)
    h.setup_logging = MagicMock()
    monkeypatch.setattr(app_mod, "setup_logging", h.setup_logging)
    monkeypatch.setattr(app_mod, "set_app_identity", MagicMock())
    monkeypatch.setattr(app_mod, "install_excepthooks", MagicMock())

    monkeypatch.setattr(startup, "migrate_legacy", MagicMock())
    monkeypatch.setattr(startup, "is_enabled", lambda: False)
    h.sync = MagicMock()
    monkeypatch.setattr(startup, "sync", h.sync)
    monkeypatch.setattr(tray_mod, "apply_appearance", MagicMock())
    monkeypatch.setattr(taskbar, "taskbar_uses_light_theme", lambda: False)
    monkeypatch.setattr(whats_new, "plan_startup", lambda _cfg: whats_new.StartupPlan())
    monkeypatch.setattr(stale_links, "drop_stale_wired", MagicMock())
    h.forget_links = MagicMock()
    monkeypatch.setattr(hidpp, "forget_links_for", h.forget_links)
    return h


def ids(call):
    return [d.id for d in call.args[0]]


def test_second_instance_exits_without_building_anything(wired):
    wired.lock.tryLock.return_value = False
    assert app_mod.main() == 0
    assert wired.built == []                    # no monitor, no tray, not even the config
    wired.setup_logging.assert_not_called()
    wired.app.exec.assert_not_called()


def test_a_scan_reaches_widget_tray_overlay_integrations_and_alerts(wired):
    wired.scenario = lambda: wired.monitor.devices_changed.emit(list(DEVICES))
    assert app_mod.main() == 7
    wired.monitor.start.assert_called_once()
    wired.tray.show.assert_called_once()
    wired.widget.start.assert_called_once()
    for consumer in (wired.widget.set_devices, wired.tray.set_devices, wired.overlay.set_devices,
                     wired.integrations.update):
        assert ids(consumer.call_args) == ["bt:a", "bt:b"]
    assert ids(wired.alerts.check.call_args) == ["bt:a", "bt:b"]


@pytest.mark.parametrize("broken", ["overlay", "notify"])
def test_a_failing_consumer_does_not_stop_the_others(wired, broken, caplog):
    wired.alerts.check.return_value = [("title", "body")]
    if broken == "overlay":
        wired.overlay.set_devices.side_effect = RuntimeError("boom")
    else:
        wired.tray.notify.side_effect = RuntimeError("boom")

    def scenario():
        wired.monitor.devices_changed.emit(list(DEVICES))
        wired.monitor.devices_changed.emit(DEVICES[:1])     # the next scan is handled too

    wired.scenario = scenario
    assert app_mod.main() == 7
    for consumer in (wired.widget.set_devices, wired.tray.set_devices, wired.integrations.update):
        assert consumer.call_count == 2 and ids(consumer.call_args) == ["bt:a"]
    assert wired.alerts.check.call_count == 2 and wired.tray.notify.call_count == 2
    expected = "overlay update failed" if broken == "overlay" else "alert check/notify failed"
    assert expected in caplog.text


@pytest.mark.parametrize("delete_log", [False, True])
def test_forget_device_drops_history_and_links_and_the_csv_only_on_request(wired, delete_log):
    key = visibility_key("bt:a")
    wired.scenario = lambda: wired.tray.device_forgotten.emit(key, delete_log)
    app_mod.main()
    wired.history.forget.assert_called_once_with(key)
    wired.stats.close_key.assert_called_once_with(key)
    wired.forget_links.assert_called_once_with(key)
    if delete_log:
        wired.logger.delete_for_key.assert_called_once_with(key)
    else:
        wired.logger.delete_for_key.assert_not_called()


@pytest.mark.parametrize("frozen", [False, True])
def test_start_with_windows_is_synced_only_when_frozen(wired, monkeypatch, frozen):
    monkeypatch.setattr(app_mod.sys, "frozen", frozen, raising=False)
    app_mod.main()
    if frozen:
        wired.sync.assert_called_once_with(bool(wired.cfg.get("start_with_windows")))
    else:
        wired.sync.assert_not_called()


def test_quitting_stops_everything_and_releases_the_lock(wired):
    stops = (wired.overlay.shutdown, wired.integrations.stop, wired.estimator.stop, wired.monitor.stop,
             wired.stats.close_all, wired.widget.stop, wired.tray.hide, wired.history.close, wired.logger.close,
             wired.lock.unlock)

    def running():
        for stop in stops:
            stop.assert_not_called()        # nothing is torn down while the loop runs

    wired.scenario = running
    app_mod.main()
    for stop in stops:
        stop.assert_called_once()
