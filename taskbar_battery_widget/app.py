"""Application wiring: single instance, monitor, alerts, widget, tray."""
from __future__ import annotations

import copy
import logging
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QPoint, QRect, QTimer
from PySide6.QtWidgets import QApplication

from . import visibility

log = logging.getLogger(__name__)

THEME_REFRESH_MS = 5000
APP_LOG_NAME = "app.log"
PKG_LOGGER = "taskbar_battery_widget"


class _RedactingFormatter(logging.Formatter):
    """Final safety net: MAC addresses, device/HID paths and user names never reach the log file.

    Newlines inside the message are escaped (no forged log lines); the traceback keeps its own lines
    but is redacted too (including a cached ``exc_text``).
    """

    def format(self, record: logging.LogRecord) -> str:
        from .device_history import redact_text
        rec = copy.copy(record)
        msg = redact_text(record.getMessage())
        rec.msg = msg.replace("\r", "\\r").replace("\n", "\\n")
        rec.args = None
        return redact_text(super().format(rec))


def setup_logging(logs_dir: Path | None = None) -> logging.Handler | None:
    """Rotating app.log (1 MB x 3) in the logs folder (see device_history); DEBUG with TBW_DEBUG=1."""
    from . import device_history
    try:
        folder = Path(logs_dir) if logs_dir else device_history.logs_dir()
        handler = device_history.make_file_handler(folder / APP_LOG_NAME)
    except OSError:
        return None
    handler.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    debug = os.environ.get("TBW_DEBUG") == "1"
    handler.setLevel(logging.DEBUG if debug else logging.INFO)
    # Only our own package logs to app.log: third-party libraries stay at the root default (WARNING)
    # and are never dumped into the file at DEBUG.
    for lg in (logging.getLogger(), logging.getLogger(PKG_LOGGER)):
        for h in list(lg.handlers):
            if getattr(h, "_tbw_app_log", False):
                lg.removeHandler(h)
                h.close()
    handler._tbw_app_log = True                                 # type: ignore[attr-defined]
    pkg = logging.getLogger(PKG_LOGGER)
    pkg.addHandler(handler)
    pkg.setLevel(logging.DEBUG if debug else logging.INFO)
    return handler


def install_excepthooks() -> None:
    """Log uncaught exceptions (main thread and worker threads) to app.log."""
    prev_hook = sys.excepthook

    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            prev_hook(exc_type, exc, tb)
            return
        log.critical("uncaught exception", exc_info=(exc_type, exc, tb))
        try:
            prev_hook(exc_type, exc, tb)
        except Exception:
            pass

    def thread_hook(args) -> None:
        if args.exc_type is SystemExit:
            return
        log.critical("uncaught exception in thread %s", getattr(args.thread, "name", "?"),
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = hook
    threading.excepthook = thread_hook


def run_shutdown(theme_timer, widget, tray, monitor, history, lock, detail=None) -> None:
    """Stop everything; the single-instance lock is released whatever fails along the way."""
    try:
        theme_timer.stop()
        if detail is not None:
            try:
                detail[0].stop()
                detail[1].close()
            except Exception:
                log.exception("detail log close failed")
        widget.stop()
        tray.hide()
        try:
            monitor.stop()
        except Exception:
            log.exception("monitor.stop failed")
        finally:
            history.close()
    finally:
        lock.unlock()


_BETA_KEYS: set[str] = set()     # visibility keys of devices that only a beta reader produced


def screen_menu_entries() -> list[tuple[str, str]]:
    """(monitor key, label) for Settings ▸ Personalization ▸ Position ▸ Monitor."""
    from .i18n import tr
    from . import taskbar
    from .widget import screen_keys
    names = {t.device_name for t in taskbar.get_taskbar_infos()}
    have_info = bool(names)             # no taskbar info at all (explorer restarting): no suffix anywhere
    out = []
    for i, (key, screen) in enumerate(screen_keys(), start=1):
        g = screen.geometry()
        label = f"{tr('monitor_label', n=i)} — {g.width()}×{g.height()}"
        if have_info and screen.name() not in names:
            label += tr("monitor_no_taskbar")
        out.append((key, label))
    return out


def monitor_has_taskbar(key) -> bool:
    """False only when the monitor `key` is known to have no taskbar; True when unsure."""
    if key is None:
        return True
    try:
        from . import taskbar
        from .widget import screen_keys
        names = {t.device_name for t in taskbar.get_taskbar_infos()}
        if not names:
            return True
        for k, screen in screen_keys():
            if k == key:
                return screen.name() in names
    except Exception:  # noqa: BLE001
        log.debug("monitor_has_taskbar failed", exc_info=True)
    return True


def widget_anchor(widget) -> QRect:
    """Global rect of the taskbar widget, used to anchor the device panel above (or beside) the pills."""
    tl = widget.mapToGlobal(QPoint(0, 0))
    return QRect(tl.x(), tl.y(), widget.width(), widget.height())


def full_device_list(history, devices, cfg, now: float) -> list:
    """History update that always keeps hidden and disconnected devices in the list.

    The device panel needs the complete list; the widget and the tray filter by `show_disconnected`
    and `hidden_devices` themselves and the alerts ignore hidden/stale/disconnected devices.
    """
    from . import wireless
    from .models import visibility_key
    devices, forgotten = visibility.drop_forgotten(cfg, devices)
    stable: set[str] = set()
    for d in devices:                   # remember which keys belong to beta readers: devices rebuilt
        if wireless.is_beta_device(d):  # from last_known only carry their hashed key as id
            _BETA_KEYS.add(visibility_key(d.id))
        else:                           # read by a stable reader (e.g. a promoted beta model)
            stable.add(visibility_key(d.id))
    _BETA_KEYS.difference_update(stable)
    out = history.update(devices, now, show_disconnected=True, hidden=(),
                         threshold=int(cfg.get("low_threshold")))
    out = [d for d in out if visibility_key(d.id) not in forgotten]
    unmark = getattr(history, "unmark_beta", None)
    if unmark is not None:
        for k in stable:
            unmark(k)
    mark = getattr(history, "mark_beta", None)
    if mark is not None:                # persisted in last_known, so the filter also works after a restart
        for k in _BETA_KEYS:
            mark(k)
    is_beta = getattr(history, "is_beta", lambda _k: False)
    if not cfg.get("beta_readers"):     # last_known must not bring beta devices back as Known
        out = [d for d in out if visibility_key(d.id) not in _BETA_KEYS and not is_beta(visibility_key(d.id))
               and not wireless.is_beta_device(d)]
    return out


def listed_devices(history, devices, cfg, now: float) -> list:
    """full_device_list with the user's names (history and logs keep the real ones)."""
    from .aliases import apply_aliases, get_aliases
    return apply_aliases(full_device_list(history, devices, cfg, now), get_aliases(cfg))


def check_alerts(alerts, tray, devices, cfg) -> None:
    """Run the alerts over the visible devices and show their notices. Never raises."""
    try:
        for title, body in alerts.check(visibility.visible_devices(devices, cfg), time.time()):
            tray.notify(title, body, on_click=tray.open_panel)
    except Exception:
        log.exception("alert check/notify failed")


HEARTBEAT_MIN_S = 60.0


class Heartbeat:
    """Keeps the history timestamps and the alerts moving while the readings do not change (the monitor only
    publishes changes). `record(raw)` returns the listed devices, `alert(devices)` checks them."""

    def __init__(self, record, alert, clock=time.monotonic):
        self._record = record
        self._alert = alert
        self._clock = clock
        self._last: float | None = None

    def mark(self) -> None:
        """The history and alerts have just been updated by another path."""
        self._last = self._clock()

    def beat(self, raw) -> None:
        """A scan confirmed `raw` (monitor.cycle_done): update at most once per HEARTBEAT_MIN_S."""
        if not raw or (self._last is not None and self._clock() - self._last < HEARTBEAT_MIN_S):
            return
        self.mark()
        try:
            self._alert(self._record(list(raw)))
        except Exception:
            log.exception("periodic history/alert update failed")


def apply_ui_settings(widget, cfg, raw, on_devices) -> None:
    """Visibility / recording changed: re-filter and redraw from the last scan, no device rescan."""
    if raw:
        on_devices(list(raw))
    else:
        widget.set_config(cfg)
    refresh = getattr(widget, "refresh_style", None)
    if refresh is not None:         # palette / icon style may have changed: re-lay out the pills
        refresh()


DETAIL_LOG_INTERVAL_MS = 60_000


def ms_to_next_minute(now: float) -> int:
    """Milliseconds from `now` (epoch seconds) to the next minute boundary (1..60000)."""
    ms = int(round((60.0 - (now % 60.0)) * 1000))
    return max(1, min(DETAIL_LOG_INTERVAL_MS, ms))


class DetailLogDriver(QObject):
    """Feeds the detailed logger once per minute, aligned to the minute boundary."""

    def __init__(self, logger, cfg, clock=time.time, parent=None):
        super().__init__(parent)
        self._logger = logger
        self._cfg = cfg
        self._clock = clock
        self._devices: list = []
        self._first = QTimer(self)
        self._first.setSingleShot(True)
        self._first.timeout.connect(self._on_first)
        self._periodic = QTimer(self)
        self._periodic.setInterval(DETAIL_LOG_INTERVAL_MS)
        self._periodic.timeout.connect(self.tick)

    def set_devices(self, devices) -> None:
        self._devices = list(devices)

    def start(self) -> None:
        self._first.setInterval(ms_to_next_minute(self._clock()))
        self._first.start()

    def stop(self) -> None:
        self._first.stop()
        self._periodic.stop()

    def _on_first(self) -> None:
        self.tick()
        self._periodic.start()

    def enabled_keys(self) -> set:
        if not self._cfg.get("detail_log_enabled"):
            return set()
        v = self._cfg.get("detail_log_devices")
        return {k for k in v if isinstance(k, str)} if isinstance(v, list) else set()

    def tick(self) -> None:
        try:
            self._logger.tick(self._devices, self.enabled_keys())
        except Exception:
            log.exception("detail log tick failed")


def open_detail_log(logger, devices, key: str, open_path, open_file=None) -> None:
    """Open the CSV of the device with visibility key `key` (its folder if it was not written yet).
    `open_file` opens it with the .csv program, or Notepad when none is associated."""
    from .models import visibility_key
    dev = next((d for d in devices if visibility_key(d.id) == key), None)
    if dev is None:
        return
    path = logger.path_for(dev)
    if path.exists():
        (open_file or open_path)(path)
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        log.exception("could not create the detailed logs folder")
        return
    open_path(path.parent)


STARTUP_GUIDE_DELAY_MS = 1500


def show_startup_guide(tray, plan) -> None:
    """First run: the tutorial. After an update: the notes of the new version. Never raises."""
    try:
        if plan.tutorial:
            tray.open_tutorial()
        elif plan.show_notes:
            tray.open_whats_new(plan.notes)
    except Exception:
        log.exception("startup guide failed")


APP_USER_MODEL_ID ="Gabrielfch.TaskbarBatteryWidget"


def set_app_identity(app) -> None:
    """Own taskbar identity and icon for the app's windows (statistics, About): without them Windows
    groups the windows under python.exe / shows a generic icon."""
    try:
        from . import halftone
        from .icons import make_tray_icon
        app.setWindowIcon(make_tray_icon(80, True))
        halftone.subscribe(lambda: app.setWindowIcon(make_tray_icon(80, True)))
    except Exception:  # noqa: BLE001 - cosmetic
        log.debug("could not set the window icon", exc_info=True)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:  # noqa: BLE001 - cosmetic
            log.debug("could not set the AppUserModelID", exc_info=True)


def main() -> int:
    if "--json" in sys.argv[1:]:        # print status.json and exit: before the lock and any Qt object
        from .integrations import run_cli
        return run_cli(sys.argv)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Taskbar Battery Widget")
    set_app_identity(app)

    lock = QLockFile(str(Path(tempfile.gettempdir()) / "TaskbarBatteryWidget.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return 0

    setup_logging()
    install_excepthooks()
    log.info("starting (debug=%s)", os.environ.get("TBW_DEBUG") == "1")

    from . import taskbar
    from .alerts import AlertManager
    from .config import Config
    from .detail_log import DetailLogger
    from .device_history import DeviceHistory
    from .monitor import DeviceMonitor
    from .remaining import RemainingEstimator
    from .stats_window import StatsWindows
    from .tray import TrayController, apply_appearance
    from .widget import TaskbarWidget

    from . import startup
    startup.migrate_legacy()
    cfg = Config()
    apply_appearance(cfg)
    try:
        # An entry that already launches this copy (e.g. just migrated from the legacy name) wins over a
        # stale config value, so sync() never removes it.
        if startup.is_enabled() and not cfg.get("start_with_windows"):
            cfg.set("start_with_windows", True)
        # Only packaged builds (installer/portable) re-point the Run value automatically; a source
        # checkout must not steal the startup entry from the installed app just by being launched.
        if getattr(sys, "frozen", False) and not getattr(cfg, "unreadable", False):
            startup.sync(bool(cfg.get("start_with_windows")))
    except Exception:
        log.exception("start-with-Windows sync failed")
    alerts = AlertManager(cfg)
    monitor = DeviceMonitor(cfg=cfg)
    widget = TaskbarWidget(cfg)
    tray = TrayController(cfg)
    # Right-click (or the Menu key) on the pills opens the device panel, like the tray icon does.
    widget.context_menu_requested.connect(lambda _gp: tray.open_panel(widget_anchor(widget)))

    try:
        history = DeviceHistory()
    except Exception:
        log.exception("device history unavailable; starting with an empty store")
        history = DeviceHistory(load=False)
    raw: list = []
    latest: list = []
    detail_logger = DetailLogger()
    detail_driver = DetailLogDriver(detail_logger, cfg)

    def recorded_targets() -> dict:
        """visibility key -> CSV path of the devices being recorded right now."""
        from .models import visibility_key
        keys = detail_driver.enabled_keys()
        return {visibility_key(d.id): detail_logger.path_for(d) for d in latest
                if visibility_key(d.id) in keys}

    estimator = RemainingEstimator(recorded_targets)
    from .integrations import Integrations
    integrations = Integrations(cfg)
    tray.set_integrations(integrations)
    estimator.updated.connect(lambda: integrations.update(latest, estimator.rates()))

    from .overlay import OverlayController
    overlay_ctl = OverlayController(cfg)
    tray.set_overlay_in_use_fn(lambda: overlay_ctl.in_use_by_other_app)
    tray.overlay_settings_changed.connect(overlay_ctl.apply_config)

    def push_rates(refresh: bool = False) -> None:
        keys = detail_driver.enabled_keys()
        rates = {k: v for k, v in estimator.rates().items() if k in keys}
        widget.set_rates(rates)
        tray.set_rates(rates, refresh)

    def on_rates() -> None:
        # Only the open panel's text changes; the pills read the rates when the hover popup opens.
        push_rates(refresh=True)

    estimator.updated.connect(on_rates)

    heartbeat = Heartbeat(lambda devs: listed_devices(history, devs, cfg, time.time()),
                          lambda devs: check_alerts(alerts, tray, devs, cfg))

    def on_devices(devices) -> None:
        raw[:] = devices
        try:
            from .hidpp import take_absorbed_map
            from .stale_links import drop_stale_wired
            drop_stale_wired(history, cfg, take_absorbed_map(), devices)
        except Exception:
            log.exception("could not drop the stale wired entry")
        devices = listed_devices(history, devices, cfg, time.time())
        heartbeat.mark()
        latest[:] = devices
        detail_driver.set_devices(devices)
        push_rates()
        estimator.refresh_if_new()
        widget.set_devices(devices)
        tray.set_devices(devices)
        try:
            overlay_ctl.set_devices(devices)
        except Exception:
            log.exception("overlay update failed")
        integrations.update(devices, estimator.rates())
        check_alerts(alerts, tray, devices, cfg)

    def on_radio(on: bool) -> None:
        widget.set_radio(on)
        tray.set_radio(on)

    def on_settings() -> None:
        widget.set_config(cfg)
        if raw:
            on_devices(list(raw))       # show_disconnected / hidden may have changed
        monitor.refresh()

    def refresh_theme() -> None:
        light = taskbar.taskbar_uses_light_theme()
        widget.set_light_theme(light)
        tray.set_dark(not light)

    monitor.devices_changed.connect(on_devices)
    monitor.cycle_done.connect(lambda: heartbeat.beat(raw))
    monitor.radio_changed.connect(on_radio)
    tray.refresh_requested.connect(monitor.refresh)
    tray.settings_changed.connect(on_settings)
    tray.ui_settings_changed.connect(lambda: apply_ui_settings(widget, cfg, raw, on_devices))
    tray.ui_settings_changed.connect(integrations.sync)        # file / server toggled in Settings
    tray.quit_requested.connect(app.quit)
    widget.panel_requested.connect(tray.open_panel)
    widget.placement_warning.connect(tray.show_placement_warning)
    monitor.razer_wake_hint.connect(tray.show_razer_wake_hint)
    tray.set_screen_lister(screen_menu_entries)
    if hasattr(widget, "current_screen_key"):
        tray.set_current_screen_key_fn(widget.current_screen_key)
        tray.set_monitor_has_taskbar_fn(lambda: monitor_has_taskbar(widget.current_screen_key()))
    if hasattr(widget, "set_floating_anchor"):
        tray.set_floating_anchor_fn(widget.set_floating_anchor)
    stats_windows = StatsWindows()

    def open_stats(key: str) -> None:
        """"…" on a recording row: statistics window of that device (reused if already open)."""
        from .models import visibility_key
        dev = next((d for d in latest if visibility_key(d.id) == key), None)
        if dev is None:
            return
        stats_windows.open(key, dev.name, detail_logger.path_for(dev), open_detail_folder)

    tray.open_detail_log_requested.connect(open_stats)

    def forget_device(key: str, delete_log: bool) -> None:
        """A known device was forgotten in the panel: drop it from the history, close its statistics window and,
        when asked, delete its CSV files."""
        try:
            history.forget(key)
        except Exception:
            log.exception("could not forget the device in the history")
        stats_windows.close_key(key)
        try:
            from .hidpp import forget_links_for
            forget_links_for(key)
        except Exception:
            log.exception("could not forget the unit links of the device")
        if delete_log:
            try:
                detail_logger.delete_for_key(key)
            except Exception:
                log.exception("could not delete the detailed log of a forgotten device")

    tray.device_forgotten.connect(forget_device)
    tray.set_detail_files_fn(lambda key: bool(detail_logger.files_for_key(key)))
    # first sample right away when recording starts (then one per minute)
    tray.detail_log_started.connect(lambda key: detail_logger.tick(latest, {key}))
    tray.detail_log_started.connect(lambda _key: estimator.refresh_if_new())

    def open_detail_folder() -> None:
        log.info("open detailed logs folder requested")
        try:
            detail_logger.base.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.exception("could not create the detailed logs folder")
            return
        tray.open_path(detail_logger.base)
    tray.open_detail_folder_requested.connect(open_detail_folder)

    theme_timer = QTimer()
    theme_timer.setInterval(THEME_REFRESH_MS)
    theme_timer.timeout.connect(refresh_theme)

    def shutdown() -> None:
        overlay_ctl.shutdown()
        integrations.stop()
        estimator.stop()
        stats_windows.close_all()
        run_shutdown(theme_timer, widget, tray, monitor, history, lock, (detail_driver, detail_logger))

    app.aboutToQuit.connect(shutdown)

    from .about import AutoUpdateChecker
    auto_updates = AutoUpdateChecker(cfg, tray)

    refresh_theme()
    tray.show()
    overlay_ctl.apply_config()
    widget.start()
    theme_timer.start()
    detail_driver.start()
    integrations.start()
    estimator.start()
    monitor.start()
    auto_updates.start()
    try:
        from . import whats_new
        plan = whats_new.plan_startup(cfg)
        if plan.tutorial or plan.show_notes:      # after the widget is up: never delays the start
            QTimer.singleShot(STARTUP_GUIDE_DELAY_MS, lambda: show_startup_guide(tray, plan))
    except Exception:
        log.exception("could not plan the startup guide")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
