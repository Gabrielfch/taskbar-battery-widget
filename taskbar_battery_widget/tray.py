"""System tray icon and menu."""
from __future__ import annotations

import logging
import os
import subprocess
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QSystemTrayIcon

from . import aliases
from . import alerts
from . import animation
from . import colors
from . import halftone
from . import custom_icons
from . import i18n
from . import icons
from . import startup
from . import taskbar
from . import device_order, visibility
from .colors import battery_color
from .i18n import tr
from .icons import make_tray_icon
from .models import visibility_key
from .panel_model import build_panel_model
from .settings_model import SettingsCallbacks, build_settings_model

log = logging.getLogger(__name__)

PANEL_REOPEN_GRACE_S = 0.3


def _windows_exe(name: str) -> str:
    """Full path of a program that comes with Windows.

    By its bare name Windows would first look in the app's own folder, which for the portable version may be
    Downloads: a file with that name there would run instead.
    """
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or "C:\\Windows"
    return os.path.join(root, name) if name == "explorer.exe" else os.path.join(root, "System32", name)


def has_file_association(ext: str) -> bool:
    """True if Windows has a program to open files with extension `ext` (e.g. ".csv")."""
    if not ext or os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        # ASSOCF_NONE=0, ASSOCSTR_EXECUTABLE=2; S_OK (0) when an executable is associated
        hr = ctypes.windll.shlwapi.AssocQueryStringW(0, 2, ext, "open", buf, ctypes.byref(size))
        exe = buf.value.lower()
        # with no real association Windows answers with the "Open with" chooser (OpenWith.exe)
        return hr == 0 and bool(exe) and not exe.endswith("openwith.exe")
    except Exception:  # noqa: BLE001 - fall back to Notepad
        return False


def apply_color_scheme(theme) -> None:
    """Give the Qt application the chosen light / dark scheme, so the windows that take their colours from the
    application palette (About, statistics, tutorial, dialogs) follow it; "auto" hands it back to Windows."""
    try:
        scheme = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}.get(theme, Qt.ColorScheme.Unknown)
        hints = QGuiApplication.styleHints()
        if hints is not None:
            # always set it: colorScheme() reports the EFFECTIVE scheme (Windows' own when nothing is pinned),
            # so comparing would skip pinning "dark" while Windows happens to be dark
            hints.setColorScheme(scheme)
    except Exception:  # noqa: BLE001 - an older Qt without the setter: the windows keep the Windows look
        log.debug("could not set the colour scheme", exc_info=True)


def apply_appearance(cfg) -> None:
    """Push the colour palette and icon style from the config into the drawing modules."""
    palette = cfg.get("color_palette")
    if cfg.get("color_mode") == "mono":
        palette = "mono"
    elif palette == "mono":
        palette = "classic"
    colors.set_palette(palette, cfg.get("custom_colors"))
    halftone.reassert()
    i18n.apply_language_setting(cfg.get("language"))
    setter = getattr(icons, "set_icon_style", None)
    if setter is not None:
        setter(cfg.get("icon_style"))
    custom_icons.set_maps(cfg.get("custom_icons_kind"), cfg.get("custom_icons_device"))
    animation.clock().set_mode(cfg.get("animations"))
    apply_color_scheme(cfg.get("app_theme"))


class TrayController(QObject):
    refresh_requested = Signal()
    quit_requested = Signal()
    settings_changed = Signal()
    ui_settings_changed = Signal()      # visibility / recording only: re-filter, no device rescan
    open_detail_log_requested = Signal(str)     # visibility key of the device whose log to open
    open_detail_folder_requested = Signal()
    device_forgotten = Signal(str, bool)        # visibility key, delete its detailed log: the app drops history / files
    detail_log_started = Signal(str)     # recording turned on for this visibility key: write a sample now
    overlay_settings_changed = Signal()  # an overlay_* setting changed: the app re-registers the hotkey

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self._cfg = cfg
        self._devices = []
        self._radio_on = True
        self._rates: dict | None = None     # key -> Rates (time-left estimates)
        self._integrations = None           # integrations.Integrations (set by app.py)
        self._dark = True
        self._tray = QSystemTrayIcon(self)
        self._panel = None
        self._about = None
        self._report = None            # device report window
        self._release = None            # newer release found by the automatic check, if any
        self._screen_lister = None      # () -> [(monitor key, label)], set by the app
        self._warned_placement = set()  # warning reasons already shown this session
        self._floating_hinted = False   # the "drag it" hint is shown once per session
        self._current_key_fn = None
        self._detail_files_fn = None    # key -> bool: the device has a detailed log on disk
        self._floating_anchor_fn = None
        self._has_taskbar_fn = None
        self._overlay_in_use_fn = lambda: False    # set by the app: the hotkey is taken by another app
        self._settings = self._build_settings()
        self._tray.activated.connect(self._on_activated)
        self._click_action = None       # what a click on the balloon being shown does (None: nothing)
        self._tray.messageClicked.connect(self._on_message_clicked)
        self._tray.setToolTip(tr("app_name"))
        self._update_icon()
        halftone.subscribe(self._retone)

    def _retone(self) -> None:
        if self._panel is not None:
            self._apply_panel_metrics()
            self._panel.set_dark(self._ui_dark())
            self._panel._apply_style()
            self._panel._sig = None
        self._update_icon()
        self._refresh_panel()
        self.ui_settings_changed.emit()

    def show(self) -> None:
        self._tray.show()

    def hide(self) -> None:
        if self._about is not None:
            self._about.shutdown()
        if self._report is not None:
            self._report.shutdown()
        self._tray.hide()

    # ---- about / updates
    def show_about(self) -> None:
        from .about import AboutDialog
        if self._about is None:
            self._about = AboutDialog(self._cfg, release=self._release)
            self._about.quit_requested.connect(self.quit_requested.emit)
            self._about.device_report_requested.connect(self.open_device_report)
        self._about.show()
        self._about.raise_()
        self._about.activateWindow()

    def open_device_report(self) -> None:
        from .device_report_dialog import DeviceReportDialog
        if self._report is None:
            self._report = DeviceReportDialog(self._cfg)
        self._report.show()
        self._report.raise_()
        self._report.activateWindow()

    # ---- tutorial / what's new
    def open_tutorial(self) -> None:
        """The six-step tour (first run, or Settings > Tutorial)."""
        from .tutorial import show_tutorial
        show_tutorial(self._cfg)

    def open_whats_new(self, notes: str | None = None) -> None:
        """Notes of the running version (read locally); a short message when this build has none."""
        from . import __version__, whats_new
        text = whats_new.local_notes(__version__) if notes is None else notes
        if text:
            whats_new.show_whats_new(__version__, text)
            return
        from PySide6.QtWidgets import QMessageBox
        from .dialogs import app_dialog_guard
        box = QMessageBox(QMessageBox.Icon.Information, tr("whatsnew_title", version=__version__),
                          tr("whatsnew_missing"), QMessageBox.StandardButton.Ok)
        with app_dialog_guard():
            box.exec()

    def set_available_release(self, rel) -> None:
        self._release = rel
        if self._about is not None:
            self._about.set_release(rel)

    # ------------------------------------------------------------------ menu
    def _build_settings(self):
        """The Settings tree shown inside the device panel (see settings_model / settings_view)."""
        return build_settings_model(self._cfg, SettingsCallbacks(
            set_bool=self._set_bool, set_threshold=self._set_threshold, set_value=self._set_value,
            set_palette=self._set_palette, set_icon_style=self._set_icon_style,
            set_panel_size=self._set_panel_size, set_animations=self._set_animations,
            set_app_theme=self._set_app_theme, set_pill_style=self._set_pill_style,
            set_pill_option=self._set_pill_option,
            set_overlay_option=self._set_overlay_option, overlay_in_use=lambda: self._overlay_in_use_fn(),
            set_ui_scale=self._set_ui_scale,
            set_language=self._set_language, set_startup=self._set_startup,
            open_device_log=self.open_device_log, open_logs_folder=self.open_logs_folder,
            open_detail_folder=self.open_detail_folder_requested.emit,
            startup_enabled=lambda: startup.is_enabled(),
            set_placement=self._set_placement, set_monitor=self._set_monitor,
            reset_position=self._reset_position, set_fullscreen_placement=self._set_fullscreen_placement,
            list_screens=self._list_screens,
            open_custom_icons=self.open_custom_icons,
            open_tutorial=lambda: self.open_tutorial(), open_whats_new=lambda: self.open_whats_new(),
            open_device_report=lambda: self.open_device_report(),
            set_floating_anchor=self._set_floating_anchor, current_key=self._current_key,
            icons_centered=self._icons_centered, monitor_has_taskbar=self._monitor_has_taskbar,
            set_integration_option=self._set_integration_option, copy_api_url=self.copy_api_url,
            open_status_folder=self.open_status_folder,
            api_busy=lambda: bool(getattr(self._integrations, "api_busy", False))))

    # ---- logs
    def open_path(self, path) -> None:
        """Open a file or folder with the shell. Folders go through explorer.exe directly: a
        ShellExecute from inside the popup's click handler can silently do nothing."""
        log.info("opening %s", getattr(path, "name", "path"))
        try:
            if os.path.isdir(str(path)):
                subprocess.Popen([_windows_exe("explorer.exe"), str(path)], close_fds=True)
            else:
                os.startfile(str(path))
        except (OSError, AttributeError):
            log.exception("could not open %s", getattr(path, "name", "path"))
            self.notify(tr("app_name"), getattr(path, "name", str(path)))

    def open_text_file(self, path) -> None:
        """Open a text/CSV file with its associated program, or Notepad when none is associated
        (otherwise Windows shows an error / "open with" prompt instead of the file)."""
        if has_file_association(getattr(path, "suffix", "")):
            self.open_path(path)
            return
        try:
            subprocess.Popen([_windows_exe("notepad.exe"), str(path)], close_fds=True)
        except OSError:
            log.exception("could not open %s in Notepad", getattr(path, "name", "file"))
            self.open_path(path.parent)

    def open_device_log(self) -> None:
        from . import device_history
        path = device_history.device_log_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(exist_ok=True)       # so the default program has something to open
        except OSError:
            log.exception("could not create the device log")
            return
        self.open_path(path)

    def open_logs_folder(self) -> None:
        from . import device_history
        path = device_history.logs_dir()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.exception("could not create the logs folder")
            return
        self.open_path(path)

    def _set_palette(self, name: str) -> None:
        if name == "custom":
            from .custom_colors_dialog import CustomColorsDialog
            from PySide6.QtWidgets import QDialog
            from .dialogs import app_dialog_guard
            dlg = CustomColorsDialog(self._cfg.get("custom_colors"))
            with app_dialog_guard():
                accepted = dlg.exec() == QDialog.DialogCode.Accepted
            if not accepted:
                return
            self._cfg.set("custom_colors", dlg.colors())
        self._cfg.set("color_palette", name)
        # widget.py still reads color_mode: keep it in step with the palette
        self._cfg.set("color_mode", "mono" if name == "mono" else "levels")
        self._appearance_changed()

    def _set_icon_style(self, style: str) -> None:
        self._cfg.set("icon_style", style)
        self._appearance_changed()

    def _set_panel_size(self, size: str) -> None:
        self._cfg.set("panel_size", size)
        self._metrics_changed()

    def _set_ui_scale(self, pct: int) -> None:
        self._cfg.set("ui_scale", int(pct))
        self._metrics_changed()

    def _set_language(self, lang: str) -> None:
        """Change the UI language live. Panel, Settings pages, pill tooltips and tray tooltip are redone
        now; an already open About / report / statistics window keeps its language until it is reopened."""
        self._cfg.set("language", lang)
        i18n.apply_language_setting(lang)
        if self._about is not None and not self._about.isVisible():
            self._about.deleteLater()
            self._about = None
        if self._report is not None and not self._report.isVisible():
            self._report.deleteLater()
            self._report = None
        if self._panel is not None:
            self._panel.retranslate()
        self._update_icon()
        self._refresh_panel()
        self.ui_settings_changed.emit()

    def _metrics_changed(self) -> None:
        """Panel size / interface scale changed: reshape the open panel now and re-lay out the pills."""
        self._apply_panel_metrics()
        self.ui_settings_changed.emit()

    def _apply_panel_metrics(self) -> None:
        if self._panel is not None:
            self._panel.set_metrics(self._cfg.get("panel_size"), halftone.scale(self._cfg.get("ui_scale")))

    def open_custom_icons(self) -> None:
        """Custom icons dialog: OK saves both maps and redraws; Cancel only removes orphan imports."""
        from PySide6.QtWidgets import QDialog
        from .custom_icons_dialog import CustomIconsDialog
        from .dialogs import app_dialog_guard
        from .models import visibility_key
        devices = [(visibility_key(d.id), d.name, d.kind) for d in self._devices]
        dlg = CustomIconsDialog(self._cfg.get("custom_icons_kind"), self._cfg.get("custom_icons_device"),
                                devices, tr=tr)
        with app_dialog_guard():
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
        if accepted:
            by_kind, by_device = dlg.result_maps()
            try:
                self._cfg.set("custom_icons_kind", by_kind)
                self._cfg.set("custom_icons_device", by_device)
            except ValueError:
                log.exception("could not save the custom icons")
                from PySide6.QtWidgets import QMessageBox
                with app_dialog_guard():
                    QMessageBox.warning(None, tr("custom_icons_title"), tr("icon_err_unreadable"))
            self._appearance_changed()
        custom_icons.cleanup_for(self._cfg)

    def _on_icon_change(self, key: str) -> None:
        """Panel asked to give one device its own image (alias editor): pick, import, save, redraw."""
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from .custom_icons_dialog import IMAGE_FILTER
        from .dialogs import app_dialog_guard
        parent = self._panel
        with app_dialog_guard():
            path, _ = QFileDialog.getOpenFileName(parent, tr("custom_icons_choose"), "", IMAGE_FILTER)
        if not path:
            return
        try:
            name = custom_icons.import_image_busy(path)
        except custom_icons.IconImportError as e:
            with app_dialog_guard():
                QMessageBox.warning(parent, tr("custom_icons_title"), tr(e.code))
            return
        self._save_device_icon(key, name)

    def _on_icon_reset(self, key: str) -> None:
        self._save_device_icon(key, None)

    def _save_device_icon(self, key: str, name: str | None) -> None:
        by_device = dict(self._cfg.get("custom_icons_device"))
        if name is None:
            by_device.pop(key, None)
        else:
            by_device[key] = name
        try:
            self._cfg.set("custom_icons_device", by_device)
        except ValueError:
            log.exception("could not save the custom icon")
            from PySide6.QtWidgets import QMessageBox
            from .dialogs import app_dialog_guard
            with app_dialog_guard():
                QMessageBox.warning(self._panel, tr("custom_icons_title"), tr("icon_err_unreadable"))
        self._appearance_changed()
        custom_icons.cleanup_for(self._cfg)

    def set_detail_files_fn(self, fn) -> None:
        """`fn(visibility key) -> bool`, set by the app: does the device have a detailed log on disk."""
        self._detail_files_fn = fn

    def _has_detail_files(self, key: str) -> bool:
        fn = self._detail_files_fn
        return bool(fn(key)) if fn is not None else False

    def _on_forget(self, key: str, delete_log: bool) -> None:
        """Forget a known device: its alias, icon, hidden / recording flags and (via the app) its history."""
        if not isinstance(key, str) or not key:
            return
        if any(d.connected and visibility_key(d.id) == key for d in self._devices):
            return                                  # it connected while the question was open
        cfg = self._cfg
        try:
            aliases_ = dict(cfg.get("device_aliases"))
            if aliases_.pop(key, None) is not None:
                cfg.set("device_aliases", aliases_)
            for setting in ("device_thresholds", "alert_mutes"):
                own = dict(cfg.get(setting))
                if own.pop(key, None) is not None:
                    cfg.set(setting, own)
            icons_ = dict(cfg.get("custom_icons_device"))
            if icons_.pop(key, None) is not None:
                cfg.set("custom_icons_device", icons_)
            order = cfg.get("device_order")
            if key in order:
                cfg.set("device_order", device_order.forget(order, key))
            hidden = [k for k in cfg.get("hidden_devices") if k != key]
            if len(hidden) != len(cfg.get("hidden_devices")):
                cfg.set("hidden_devices", hidden)
            recording = self._detail_keys()
            if key in recording:
                recording = [k for k in recording if k != key]
                cfg.set("detail_log_devices", recording)
                if not recording and cfg.get("detail_log_enabled"):
                    cfg.set("detail_log_enabled", False)
        except ValueError:
            log.exception("could not clean the settings of a forgotten device")
        custom_icons.cleanup_for(cfg)
        visibility.add_forgotten(cfg, key)      # a paired Bluetooth device is listed again by the next scan
        self.device_forgotten.emit(key, bool(delete_log))       # history first: the refresh below must not re-add it
        self._appearance_changed()

    def _alert_info(self, key: str):
        """(own threshold or None, global threshold) of a device, for the row menu."""
        own = self._cfg.get("device_thresholds").get(key)
        return (own if isinstance(own, int) else None), int(self._cfg.get("low_threshold"))

    def _on_alert_threshold(self, key: str, pct: int) -> None:
        """Row menu: own low-battery threshold for a device (0 = back to the global one)."""
        if not isinstance(key, str) or not key:
            return
        own = dict(self._cfg.get("device_thresholds"))
        if pct:
            own[key] = int(pct)
        else:
            own.pop(key, None)
        try:
            self._cfg.set("device_thresholds", own)
        except ValueError:
            log.exception("could not save the device threshold")
            return
        self._appearance_changed()
        self.settings_changed.emit()        # the pills re-colour with the new level

    def _on_alert_mute(self, key: str, mode: str) -> None:
        """Row menu: mute the alerts of a device until it is charged / for one hour / unmute."""
        if not isinstance(key, str) or not key:
            return
        try:
            alerts.set_mute(self._cfg, key, mode, time.time())
        except ValueError:
            log.exception("could not save the alert mute")
            return
        self._appearance_changed()

    def _on_order(self, order: list) -> None:
        """The panel reordered the devices: save the new order and redraw (pills and panel), no device rescan."""
        try:
            self._cfg.set("device_order", [k for k in order if isinstance(k, str)][:device_order.MAX_ORDER])
        except ValueError:
            log.exception("could not save the device order")
            return
        self._update_icon()
        self.ui_settings_changed.emit()
        self._refresh_panel()

    def _appearance_changed(self) -> None:
        apply_appearance(self._cfg)
        self._update_icon()
        self._refresh_panel()
        self.ui_settings_changed.emit()     # redraw only, no device rescan

    # ---- device panel
    def _detail_keys(self) -> list[str]:
        v = self._cfg.get("detail_log_devices")
        return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []

    def _ensure_panel(self):
        if self._panel is None:
            from .device_panel import DevicePanel
            self._panel = DevicePanel(dark=self._ui_dark(), show_logging=True)
            self._panel.set_settings_model(self._settings)
            self._apply_panel_metrics()
            self._panel.visibility_toggled.connect(self._on_visibility)
            self._panel.show_disconnected_toggled.connect(self._on_show_disconnected)
            self._panel.show_all_requested.connect(self._on_show_all)
            self._panel.logging_toggled.connect(self._on_logging)
            self._panel.alias_changed.connect(self._on_alias)
            self._panel.icon_change_requested.connect(self._on_icon_change)
            self._panel.icon_reset_requested.connect(self._on_icon_reset)
            self._panel.forget_requested.connect(self._on_forget)
            self._panel.order_changed.connect(self._on_order)
            self._panel.alert_threshold_requested.connect(self._on_alert_threshold)
            self._panel.alert_mute_requested.connect(self._on_alert_mute)
            self._panel.set_alert_info_fn(self._alert_info)
            self._panel.set_log_exists_fn(self._has_detail_files)
            self._panel.open_log_requested.connect(self.open_detail_log_requested)
            self._panel.refresh_requested.connect(self.refresh_requested)
            self._panel.settings_requested.connect(self.show_settings_menu)
            self._panel.personalization_requested.connect(self.show_personalization)
            self._panel.theme_toggle_requested.connect(self._on_theme_toggle)
            self._panel.about_requested.connect(self._on_panel_about)
            self._panel.quit_requested.connect(self._on_panel_quit)
        return self._panel

    def _refresh_panel(self) -> None:
        p = self._panel
        if p is None or not p.isVisible():
            return
        self._push_model(p)
        p.refresh_settings()        # an open Settings page re-reads the config / monitors

    def _push_model(self, p) -> None:
        model = build_panel_model(
            self._devices, visibility.hidden_keys(self._cfg), bool(self._cfg.get("show_disconnected")),
            lambda d: alerts.threshold_for(self._cfg, d), self._ui_dark(), self._cfg.get("color_mode") != "mono",
            radio_on=self._radio_on, rates=self._rates, order=device_order.order_keys(self._cfg),
            muted=alerts.muted_keys(self._cfg, time.time()))
        p.set_model(model, self._detail_keys())

    def open_panel(self, anchor=None) -> None:
        """Open the device panel at `anchor` (QRect/QPoint); default: the tray icon, else the cursor."""
        p = self._ensure_panel()
        p.set_dark(self._ui_dark())
        self._push_model(p)
        if anchor is None:
            g = self._tray.geometry()
            anchor = g if g.isValid() and not g.isEmpty() else QCursor.pos()
        p.show_at(anchor)

    def _on_panel_about(self) -> None:
        self.show_about()       # the panel stays open but drops its topmost band, so the dialog is drawn in front

    def _on_panel_quit(self) -> None:
        if self._panel is not None:
            self._panel.hide()
        self.quit_requested.emit()

    def show_settings_menu(self, anchor=None) -> None:
        """Show the Settings page inside the device panel (opening the panel first if it is closed).

        `anchor` (the gear button's rect) is only used when the panel has to be opened."""
        p = self._ensure_panel()
        p.set_settings_model(self._settings)
        if not p.isVisible():
            self.open_panel()
        p.show_settings()

    def show_personalization(self) -> None:
        """Settings > Personalization inside the device panel, opened from the toolbar: Back returns to the
        device list."""
        p = self._ensure_panel()
        p.set_settings_model(self._settings)
        if not p.isVisible():
            self.open_panel()
        p.show_settings("personalization", direct=True)

    def _on_activated(self, reason) -> None:
        # on Windows the right click arrives as Context (no context menu is set): same as a left click
        if reason not in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.Context):
            return
        p = self._panel
        if p is not None:
            if p.isVisible():
                p.hide()
                return
            hidden_at = getattr(p, "hidden_at", None)
            if hidden_at is not None and 0 <= time.monotonic() - hidden_at < PANEL_REOPEN_GRACE_S:
                return      # this click is the one that just closed the popup
        self.open_panel()

    def _on_visibility(self, key: str, visible: bool) -> None:
        visibility.set_hidden(self._cfg, key, not visible)
        self._changed(ui_only=True)

    def _on_alias(self, key: str, alias: str) -> None:
        if not aliases.set_alias(self._cfg, key, alias):
            self._refresh_panel_force()
            return
        self._changed(ui_only=True)

    def _on_show_disconnected(self, value: bool) -> None:
        self._cfg.set("show_disconnected", bool(value))
        self._changed(ui_only=True)

    def _on_show_all(self) -> None:
        visibility.show_all(self._cfg)
        self._changed(ui_only=True)

    def _on_logging(self, key: str, on: bool) -> None:
        """Record / stop recording one device; the global switch follows the device list."""
        keys = [k for k in self._detail_keys() if k != key]
        if on:
            keys.append(key)
        try:
            self._cfg.set("detail_log_devices", keys)
        except ValueError:
            log.exception("could not save the detailed log devices")
            self._refresh_panel_force()
            return
        # enabling a device turns the global switch on; removing the last one turns it off
        enabled = True if on else (False if not keys else bool(self._cfg.get("detail_log_enabled")))
        try:
            if bool(self._cfg.get("detail_log_enabled")) != enabled:
                self._cfg.set("detail_log_enabled", enabled)
        except ValueError:
            log.exception("could not save the detailed log switch")
        self._changed(ui_only=True)
        if on:
            self.detail_log_started.emit(key)

    def _refresh_panel_force(self) -> None:
        """Redraw the panel from the config (a failed save must not leave the toggle out of step)."""
        p = self._panel
        if p is not None and p.isVisible():
            p._sig = None
            self._push_model(p)

    def _changed(self, ui_only: bool = False) -> None:
        self._update_icon()
        (self.ui_settings_changed if ui_only else self.settings_changed).emit()
        self._refresh_panel()

    def set_integrations(self, controller) -> None:
        self._integrations = controller

    def _set_integration_option(self, key: str, value) -> None:
        self._cfg.set(key, value)
        if key == "local_api_port" and self._integrations is not None:
            self._integrations.retry_api()
        self.ui_settings_changed.emit()         # app.py re-syncs the file / server: no device rescan
        self._refresh_panel()

    def copy_api_url(self) -> None:
        from . import integrations
        QGuiApplication.clipboard().setText(integrations.api_url(self._cfg))
        self.notify(tr("app_name"), tr("int_copied"), info=True)

    def open_status_folder(self) -> None:
        from . import integrations
        folder = integrations.status_path().parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.exception("could not create the status.json folder")
            return
        self.open_path(folder)

    def _set_bool(self, key: str, value: bool) -> None:
        self._cfg.set(key, bool(value))
        if key in ("status_json_enabled", "local_api_enabled"):
            self.ui_settings_changed.emit()     # app.py writes / removes the file and starts / stops the server
            self._refresh_panel()
        elif key == "stack_devices":
            self.ui_settings_changed.emit()     # layout only: no device rescan
        else:
            self.settings_changed.emit()

    def set_overlay_in_use_fn(self, fn) -> None:
        self._overlay_in_use_fn = fn

    def _set_overlay_option(self, key: str, value) -> None:
        self._cfg.set(key, value)
        self.overlay_settings_changed.emit()    # the app re-registers first, then the page is redrawn
        self._refresh_panel()

    def _set_value(self, key: str, value) -> None:
        """Generic config setter for the settings tree (validated by Config); same effect as a toggle."""
        self._cfg.set(key, value)
        self.settings_changed.emit()

    def _set_animations(self, mode: str) -> None:
        self._cfg.set("animations", str(mode))
        animation.clock().set_mode(mode)        # live: the widget and the panel pause / resume at once
        self.settings_changed.emit()

    def _ui_dark(self) -> bool:
        """Dark look of the panel and its Settings pages: the chosen theme, or the taskbar's when "auto"."""
        theme = "dark" if halftone.engaged() else self._cfg.get("app_theme")
        return self._dark if theme == "auto" else theme == "dark"

    def _set_app_theme(self, theme: str) -> None:
        """Light / dark / automatic, applied live: the panel is restyled now, the app windows follow the new
        colour scheme and the (floating) pills are redrawn."""
        self._cfg.set("app_theme", str(theme))
        apply_color_scheme(self._cfg.get("app_theme"))
        if self._panel is not None:
            self._panel.set_dark(self._ui_dark())
            self._refresh_panel()
        self.ui_settings_changed.emit()     # redraw the pills only: no device rescan

    def _set_pill_option(self, key: str, value) -> None:
        """Text / bar / divider options of the pills, applied live (pills only, no device rescan)."""
        self._cfg.set(key, value)
        self.ui_settings_changed.emit()

    def _set_pill_style(self, style: str) -> None:
        """Classic / soft / transparent / compact pills, applied live (pills only, no device rescan)."""
        self._cfg.set("pill_style", str(style))
        self.ui_settings_changed.emit()

    def _on_theme_toggle(self) -> None:
        """The sun / moon button: switch to the other look and remember it (leaves "auto")."""
        self._set_app_theme("light" if self._ui_dark() else "dark")

    def _set_threshold(self, value: int) -> None:
        self._cfg.set("low_threshold", int(value))
        self.settings_changed.emit()

    # ---- widget position
    def set_screen_lister(self, fn) -> None:
        """`fn() -> [(monitor key, label)]`, used to fill Position > Monitor when the menu opens."""
        self._screen_lister = fn

    def _list_screens(self) -> list:
        fn = self._screen_lister
        return list(fn()) if fn is not None else []

    def set_current_screen_key_fn(self, fn) -> None:
        """`fn() -> str | None`: key of the monitor the widget is on (for reset / anchor checks)."""
        self._current_key_fn = fn

    def set_floating_anchor_fn(self, fn) -> None:
        """`fn(anchor)`: moves the floating widget to one of the 8 anchors."""
        self._floating_anchor_fn = fn

    def set_monitor_has_taskbar_fn(self, fn) -> None:
        """`fn() -> bool`: does the widget's current monitor have a taskbar."""
        self._has_taskbar_fn = fn

    def _current_key(self):
        try:
            return self._current_key_fn() if self._current_key_fn is not None else None
        except Exception:  # noqa: BLE001
            log.exception("current screen key failed")
            return None

    def _monitor_has_taskbar(self) -> bool:
        if self._has_taskbar_fn is None:
            return True
        try:
            return bool(self._has_taskbar_fn())
        except Exception:  # noqa: BLE001
            return True

    def _icons_centered(self):
        try:
            return taskbar.taskbar_icons_centered()
        except Exception:  # noqa: BLE001
            return None

    def _set_placement(self, choice: str) -> None:
        if choice == "floating":
            self._cfg.set("placement_mode", "floating")
            if not self._floating_hinted:
                self._floating_hinted = True
                self.notify(tr("app_name"), tr("floating_hint"), info=True)
        else:
            self._cfg.set("placement_mode", "taskbar")
            self._cfg.set("taskbar_anchor", "left" if choice == "left" else "right")
            if choice == "left" and self._icons_centered() is not True:
                # explicit pick: warn right now, and keep the widget's own one-per-session warning quiet
                self._warned_placement.add("left_needs_centered_icons")
                self.notify(tr("app_name"), tr("warn_left_needs_centered"))
        self.settings_changed.emit()

    def _set_floating_anchor(self, anchor: str) -> None:
        switched = self._cfg.get("placement_mode") != "floating"
        if switched:
            self._cfg.set("placement_mode", "floating")
        fn = self._floating_anchor_fn
        if fn is not None:
            try:
                fn(anchor)
            except Exception:  # noqa: BLE001
                log.exception("could not set the floating anchor")
        if switched:
            self.settings_changed.emit()

    def _set_fullscreen_placement(self, choice: str) -> None:
        self._cfg.set("fullscreen_placement", str(choice))
        self.settings_changed.emit()

    def _set_monitor(self, key: str) -> None:
        self._cfg.set("placement_monitor", str(key))
        self.settings_changed.emit()

    def _reset_position(self) -> None:
        """Forget the stored floating position of the current monitor (and the "primary" default entry)
        so the widget falls back to the default one."""
        positions = dict(self._cfg.get("floating_positions") or {})
        key = self._current_key()
        for k in {"primary", str(key) if key is not None else "primary"}:
            positions.pop(k, None)
        self._cfg.set("floating_positions", positions)
        fs = dict(self._cfg.get("fullscreen_floating_positions") or {})    # the fullscreen spot too
        for k in {"primary", str(key) if key is not None else "primary"}:
            fs.pop(k, None)
        self._cfg.set("fullscreen_floating_positions", fs)
        self.settings_changed.emit()

    def show_placement_warning(self, reason: str) -> None:
        """Tell the user, once per session and reason, why the chosen position is not in use."""
        if reason != "left_needs_centered_icons" or reason in self._warned_placement:
            return
        self._warned_placement.add(reason)
        self.notify(tr("app_name"), tr("warn_left_needs_centered"))

    def _set_startup(self, enabled: bool) -> None:
        try:
            startup.set_enabled(bool(enabled))
        except Exception:
            log.exception("could not change start-with-Windows")
            self._set_start_checked(not enabled)    # revert the check, do not persist
            return
        self._cfg.set("start_with_windows", bool(enabled))
        self.settings_changed.emit()

    def _set_start_checked(self, value: bool) -> None:
        """The startup entry could not be changed: the open page re-reads the real state."""
        if self._panel is not None:
            self._panel.refresh_settings()

    # ------------------------------------------------------------------ state
    def set_devices(self, devices) -> None:
        self._devices = list(devices)
        self._update_icon()
        self._refresh_panel()

    def set_rates(self, rates, refresh: bool = False) -> None:
        """key -> log_stats.Rates for recorded devices (time-left estimates). With `refresh`, an open
        panel is redrawn (cheap: the icon and the pills do not change)."""
        self._rates = dict(rates) if rates else None
        if refresh:
            self._refresh_panel()

    def set_radio(self, on: bool) -> None:
        self._radio_on = bool(on)
        self._update_icon()
        self._refresh_panel()

    def set_dark(self, dark: bool) -> None:
        if dark != self._dark:
            self._dark = dark
            self._update_icon()
            if self._panel is not None:
                self._panel.set_dark(self._ui_dark())
                self._refresh_panel()

    def _update_icon(self) -> None:
        vis = [d for d in visibility.visible_devices(self._devices, self._cfg)
               if d.connected or self._cfg.get("show_disconnected")]
        levels = [d.battery for d in vis
                  if d.connected and d.battery is not None and not getattr(d, "stale", False)]
        lowest = min(levels) if levels else None
        color = None
        if lowest is not None and self._cfg.get("color_mode") != "mono":
            low_dev = next(d for d in vis if d.connected and d.battery == lowest
                           and not getattr(d, "stale", False))
            color = battery_color(lowest, bool(low_dev.charging), alerts.threshold_for(self._cfg, low_dev),
                                  self._dark)
        self._tray.setIcon(make_tray_icon(lowest, self._dark, color))
        tip = tr("app_name")
        if lowest is not None:
            tip += f" - {lowest}%"
        self._tray.setToolTip(tip)

    def show_razer_wake_hint(self) -> None:
        """One tray notice, ever: a Razer dongle is silent and the opt-in to activate it is off."""
        if (self._cfg.get("razer_wake_hint_shown") or self._cfg.get("razer_dongle_wake")
                or not self._cfg.get("notifications_enabled")):
            return
        self._cfg.set("razer_wake_hint_shown", True)
        self.notify(tr("razer_wake_hint_title"), tr("razer_wake_hint_body"))
        self._click_action = self.show_sources_settings

    def show_sources_settings(self) -> None:
        """Settings > Sources inside the device panel (opened if closed)."""
        p = self._ensure_panel()
        p.set_settings_model(self._settings)
        if not p.isVisible():
            self.open_panel()
        p.show_settings("sources", direct=True)

    def _on_message_clicked(self) -> None:
        action = self._click_action
        self._click_action = None
        if action is not None:
            action()

    def notify(self, title: str, body: str, info: bool = False, on_click=None) -> None:
        self._click_action = None
        icon = QSystemTrayIcon.MessageIcon.Information if info else QSystemTrayIcon.MessageIcon.Warning
        self._tray.showMessage(title, body, icon, 8000)
        self._click_action = on_click       # a click on the balloon runs it (alerts: open the panel)
