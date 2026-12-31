"""Window of the device report (Qt side; the text is built by device_report.py).

The report is built in a daemon thread and shown in an editable preview. Nothing is saved or sent without a
click: copy and save take the text as it is in the preview, and the issue button only opens the web page.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from types import MappingProxyType

from PySide6.QtCore import QObject, QStandardPaths, QTimer, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QVBoxLayout)

from . import about, device_report
from .dialogs import app_dialog_guard
from .i18n import tr

log = logging.getLogger(__name__)

# the only settings the report reads: the worker thread gets a copy, never the live Config
CFG_KEYS = ("wireless_enabled", "bluetooth_enabled", "beta_readers", "razer_dongle_wake",
            "dualsense_bt_extended")


class _Bridge(QObject):
    """Signals emitted from the worker thread and delivered (queued) in the Qt thread."""
    listening = Signal(int)           # run number
    done = Signal(int, str)           # run number, report text
    failed = Signal(int)              # run number


def _emit(bridge: _Bridge, name: str, *args) -> None:
    try:
        getattr(bridge, name).emit(*args)
    except RuntimeError:              # the window was destroyed while the report was being built
        pass


def _start(build, cfg, listen_too: bool, cancel: threading.Event, bridge: _Bridge, run: int) -> threading.Thread:
    """Build the report off the UI thread (deliberately holds no reference to the window)."""
    def work() -> None:
        try:
            text = build(cfg, listen_too=listen_too, cancel=cancel,
                         on_listening=lambda: _emit(bridge, "listening", run))
        except Exception as exc:  # noqa: BLE001 - any failure ends in the status line
            log.info("device report failed (%s)", type(exc).__name__)
            _emit(bridge, "failed", run)
        else:
            _emit(bridge, "done", run, text)
    t = threading.Thread(target=work, daemon=True, name="tbw-report")
    t.start()
    return t


class DeviceReportDialog(QDialog):
    def __init__(self, cfg, parent=None, build=device_report.build_report):
        super().__init__(parent)
        self._cfg = cfg
        self._build_report = build
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._run = 0                 # results of any other run are dropped
        self._busy = False
        self._listen_timer = QTimer(self)             # a child: it stops with the window
        self._listen_timer.setInterval(1000)
        self._listen_timer.timeout.connect(self._tick_listening)
        self._bridge = _Bridge(self)
        self._bridge.listening.connect(self._on_listening)
        self._bridge.done.connect(self._on_done)
        self._bridge.failed.connect(self._on_failed)
        self.setWindowTitle(tr("rep_title"))
        self.setModal(False)
        self._build()
        self.resize(*self._initial_size())

    def _initial_size(self) -> tuple[int, int]:
        """640x560, but never larger than the screen minus a margin."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return 640, 560
        avail = screen.availableGeometry()
        return min(640, avail.width() - 90), min(560, avail.height() - 90)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)

        self.intro_label = QLabel(tr("rep_intro"))
        self.intro_label.setWordWrap(True)
        root.addWidget(self.intro_label)

        self.listen_check = QCheckBox(tr("rep_listen", n=int(device_report.LISTEN_S)))
        self.listen_check.setAccessibleDescription(tr("rep_listen_tip"))
        root.addWidget(self.listen_check)
        self.tip_label = QLabel(tr("rep_listen_tip"))
        self.tip_label.setWordWrap(True)
        font = self.tip_label.font()
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 0.9)
            self.tip_label.setFont(font)
        root.addWidget(self.tip_label)

        run_row = QHBoxLayout()
        self.create_button = QPushButton(tr("rep_create"))
        self.create_button.setDefault(True)
        self.create_button.clicked.connect(self.create_report)
        self.cancel_button = QPushButton(tr("rep_cancel"))
        self.cancel_button.clicked.connect(self.cancel_report)
        self.cancel_button.hide()
        run_row.addWidget(self.create_button)
        run_row.addWidget(self.cancel_button)
        run_row.addStretch(1)
        root.addLayout(run_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)                  # indeterminate
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName(tr("rep_working"))
        self.progress.hide()
        root.addWidget(self.progress)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)            # no accessible name: it would hide the message
        root.addWidget(self.status_label)

        self.preview = QPlainTextEdit()               # editable: lines can be deleted before sharing
        self.preview.setAccessibleName(tr("rep_preview"))
        self.preview.setPlaceholderText(tr("rep_empty"))
        self.preview.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setTabChangesFocus(True)         # Tab must not get trapped in the text
        self.preview.setEnabled(False)
        root.addWidget(self.preview, 1)

        buttons = QHBoxLayout()
        self.copy_button = QPushButton(tr("rep_copy"))
        self.copy_button.clicked.connect(self.copy_report)
        self.save_button = QPushButton(tr("rep_save"))
        self.save_button.clicked.connect(self.save_report)
        self.issue_button = QPushButton(tr("rep_issue"))
        self.issue_button.clicked.connect(self.open_issue)
        self.close_button = QPushButton(tr("rep_close"))
        self.close_button.clicked.connect(self.close)
        for b in (self.copy_button, self.save_button):
            b.setEnabled(False)
        for b in (self.copy_button, self.save_button, self.issue_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

        order = (self.listen_check, self.create_button, self.cancel_button, self.preview, self.copy_button,
                 self.save_button, self.issue_button, self.close_button)
        for first, second in zip(order, order[1:]):
            self.setTabOrder(first, second)

    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.status_label.setAccessibleDescription(text)
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self.status_label, text))

    # ------------------------------------------------------------------ building the report
    def _confirm_replace(self) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, tr("rep_title"), tr("rep_replace"),
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        with app_dialog_guard():
            return box.exec() == QMessageBox.StandardButton.Yes

    def create_report(self) -> None:
        if self._busy:
            return
        if self.preview.document().isModified() and self.preview.toPlainText() and not self._confirm_replace():
            return
        self._busy = True
        self._run += 1
        self._cancel = threading.Event()              # a cancelled run keeps its own, already set
        self.preview.clear()
        self.preview.setEnabled(False)
        self.copy_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.create_button.setEnabled(False)
        self.listen_check.setEnabled(False)
        self.cancel_button.show()
        self.cancel_button.setFocus()
        self.progress.show()
        self._set_status(tr("rep_working"))
        cfg = MappingProxyType({k: self._cfg.get(k) for k in CFG_KEYS})
        self._thread = _start(self._build_report, cfg, self.listen_check.isChecked(), self._cancel,
                              self._bridge, self._run)

    def _end_run(self) -> None:
        self._busy = False
        self.create_button.setEnabled(True)
        self.listen_check.setEnabled(True)
        if self.cancel_button.hasFocus():
            self.create_button.setFocus()
        self.cancel_button.hide()
        self.progress.hide()
        self._reset_progress()

    def _reset_progress(self) -> None:
        """Back to the indeterminate bar (everything but the listening phase)."""
        self._listen_timer.stop()
        self.progress.setRange(0, 0)
        self.progress.setAccessibleName(tr("rep_working"))

    def cancel_report(self) -> None:
        self._cancel.set()
        if not self._busy:
            return
        self._run += 1
        self._end_run()
        self._set_status(tr("rep_cancelled"))

    def shutdown(self) -> None:
        self.cancel_report()

    def _current(self, run: int) -> bool:
        return self._busy and run == self._run

    def _on_listening(self, run: int) -> None:
        if not self._current(run):
            return
        total = int(device_report.LISTEN_S)
        self.progress.setRange(0, total)
        self.progress.setValue(0)
        self.progress.setAccessibleName(tr("rep_listening", n=total))
        self._listen_timer.start()
        self._set_status(tr("rep_listening", n=total))

    def _tick_listening(self) -> None:
        total = self.progress.maximum()
        value = min(self.progress.value() + 1, total)
        self.progress.setValue(value)
        self.progress.setAccessibleName(tr("rep_listening", n=total - value))
        if value >= total:
            self._listen_timer.stop()

    def _on_done(self, run: int, text: str) -> None:
        if not self._current(run):
            return
        had_focus = self.focusWidget() in (self.cancel_button, self.create_button)
        self._end_run()
        self.preview.setPlainText(text)
        self.preview.document().setModified(False)
        self.preview.setEnabled(True)
        if had_focus:
            self.preview.setFocus()
        self.copy_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self._set_status(tr("rep_ready"))

    def _on_failed(self, run: int) -> None:
        if not self._current(run):
            return
        self._end_run()
        self._set_status(tr("rep_failed"))

    # ------------------------------------------------------------------ sharing (only on a click)
    def copy_report(self) -> None:
        QGuiApplication.clipboard().setText(self.preview.toPlainText())
        self._set_status(tr("rep_copied"))

    def save_report(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        default = os.path.join(folder, device_report.default_file_name())
        with app_dialog_guard():
            path, _filter = QFileDialog.getSaveFileName(self, tr("rep_save"), default,
                                                        f"{tr('rep_filter')} (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(self.preview.toPlainText(), encoding="utf-8")
        except OSError as exc:
            log.warning("could not save the device report (%s)", type(exc).__name__)     # never the path
            self._set_status(tr("rep_save_failed"))
            return
        self._set_status(tr("rep_saved", name=Path(path).name))

    def open_issue(self) -> None:
        about.open_url(about.DEVICE_REPORT_URL)       # nothing attached, nothing in the URL

    # ------------------------------------------------------------------ closing
    def closeEvent(self, event) -> None:
        self.cancel_report()
        super().closeEvent(event)

    def hideEvent(self, event) -> None:
        if not event.spontaneous():                   # minimizing (system-driven hide) must not cancel
            self.cancel_report()
        super().hideEvent(event)
