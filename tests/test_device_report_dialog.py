import threading
import time

import pytest

from taskbar_battery_widget import about, device_report, device_report_dialog as mod, dialogs
from taskbar_battery_widget.config import Config
from taskbar_battery_widget.i18n import tr


class Build:
    """Stand-in for device_report.build_report: never touches HID; can be held until released."""

    def __init__(self, text="line one\nline two\n", hold=False, error=None, listening=False):
        self.text, self.error, self.listening = text, error, listening
        self.gate = threading.Event()
        if not hold:
            self.gate.set()
        self.calls = []

    def __call__(self, cfg, listen_too=False, cancel=None, on_listening=None):
        self.calls.append((cfg, listen_too, cancel))
        if self.listening:
            on_listening()
        assert self.gate.wait(10)
        if self.error:
            raise self.error
        return self.text


@pytest.fixture
def make(qapp, tmp_path):
    made = []

    def _make(build):
        d = mod.DeviceReportDialog(Config(tmp_path / "c.json"), build=build)
        made.append((d, build))
        return d

    yield _make
    for d, build in made:
        build.gate.set()
        if d._thread is not None:
            d._thread.join(10)
            assert not d._thread.is_alive()
        d.close()
    qapp.processEvents()


def pump(qapp, cond, timeout=5.0):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.005)


def finish(qapp, d):
    d._thread.join(10)
    qapp.processEvents()


def ready(qapp, d):
    d.create_button.click()
    finish(qapp, d)


def test_initial_state(make):
    d = make(Build())
    assert d.windowTitle() == tr("rep_title") and not d.isModal()
    assert not d.listen_check.isChecked()
    assert d.listen_check.accessibleDescription() == tr("rep_listen_tip") == d.tip_label.text()
    assert not d.copy_button.isEnabled() and not d.save_button.isEnabled()
    assert not d.preview.isEnabled() and d.preview.toPlainText() == ""
    assert d.preview.accessibleName() == tr("rep_preview")
    assert d.cancel_button.isHidden() and d.progress.isHidden()


def test_create_shows_preview(qapp, make):
    build = Build()
    d = make(build)
    ready(qapp, d)
    assert d.preview.toPlainText() == build.text
    assert d.preview.isEnabled() and not d.preview.isReadOnly()
    assert d.copy_button.isEnabled() and d.save_button.isEnabled() and d.create_button.isEnabled()
    assert d.status_label.text() == tr("rep_ready") == d.status_label.accessibleDescription()
    cfg, listen_too, _cancel = build.calls[0]
    assert listen_too is False and set(cfg) == set(mod.CFG_KEYS)
    with pytest.raises(TypeError):
        cfg["beta_readers"] = True


def test_checkbox_reaches_build_and_listening_status(qapp, make):
    build = Build(hold=True, listening=True)
    d = make(build)
    d.listen_check.setChecked(True)
    d.create_button.click()
    pump(qapp, lambda: d.status_label.text() == tr("rep_listening", n=int(device_report.LISTEN_S)))
    assert build.calls[0][1] is True
    build.gate.set()
    finish(qapp, d)


def test_does_not_block_the_ui(make):
    build = Build(hold=True)
    d = make(build)
    d.create_button.click()                      # returns while the build is still waiting
    assert d._thread.is_alive() and d._thread.daemon
    assert not d.create_button.isEnabled() and not d.listen_check.isEnabled()
    assert not d.cancel_button.isHidden() and not d.progress.isHidden()
    assert d.status_label.text() == tr("rep_working")


@pytest.mark.parametrize("how", ["cancel", "close", "hide", "escape", "shutdown"])
def test_cancel_and_close_drop_the_late_result(qapp, make, how):
    build = Build(hold=True)
    d = make(build)
    d.show()
    d.create_button.click()
    pump(qapp, lambda: build.calls)
    {"cancel": d.cancel_button.click, "close": d.close, "hide": d.hide, "escape": d.reject,
     "shutdown": d.shutdown}[how]()
    assert build.calls[0][2].is_set()
    assert d.create_button.isEnabled() and d.cancel_button.isHidden() and d.progress.isHidden()
    assert d.status_label.text() == tr("rep_cancelled")
    build.gate.set()
    finish(qapp, d)
    assert d.preview.toPlainText() == "" and not d.copy_button.isEnabled()
    assert d.status_label.text() == tr("rep_cancelled")


def test_old_run_cannot_reach_a_new_one(qapp, make):
    old, new = Build("old", hold=True), Build("new", hold=True)
    d = make(old)
    d.create_button.click()
    first = d._thread
    d.cancel_button.click()
    d._build_report = new
    d.create_button.click()
    pump(qapp, lambda: new.calls)
    old.gate.set()
    first.join(10)
    qapp.processEvents()
    assert d.preview.toPlainText() == "" and not d.create_button.isEnabled()
    assert not new.calls[0][2].is_set()
    new.gate.set()
    finish(qapp, d)
    assert d.preview.toPlainText() == "new"


def test_window_destroyed_while_working(qapp, tmp_path, monkeypatch):
    import shiboken6
    errors = []
    monkeypatch.setattr(threading, "excepthook", errors.append)
    build = Build(hold=True)
    d = mod.DeviceReportDialog(Config(tmp_path / "c.json"), build=build)
    d.create_button.click()
    thread = d._thread
    shiboken6.delete(d)
    build.gate.set()
    thread.join(10)
    assert not thread.is_alive() and errors == []


def test_failure(qapp, make, caplog):
    d = make(Build(error=ValueError("secret detail")))
    with caplog.at_level("INFO"):
        ready(qapp, d)
    assert d.status_label.text() == tr("rep_failed") and d.create_button.isEnabled()
    assert not d.copy_button.isEnabled() and not d.save_button.isEnabled()
    assert "ValueError" in caplog.text and "secret detail" not in caplog.text


def test_copy_and_save_use_the_edited_text(qapp, tmp_path, make, monkeypatch):
    target = tmp_path / "r.txt"
    seen = {}

    def pick(parent, title, default, filt):
        seen.update(default=default, filt=filt, guarded=dialogs.dialog_open())
        return str(target), filt

    monkeypatch.setattr(mod.QFileDialog, "getSaveFileName", pick)
    d = make(Build())
    ready(qapp, d)
    d.preview.setPlainText("edited ñ\n")
    assert not target.exists()                   # nothing is written without a click
    d.copy_button.click()
    assert qapp.clipboard().text() == "edited ñ\n" and d.status_label.text() == tr("rep_copied")
    d.save_button.click()
    assert target.read_text(encoding="utf-8") == "edited ñ\n"
    assert seen["guarded"] and seen["filt"] == f"{tr('rep_filter')} (*.txt)"
    assert "TaskbarBatteryWidget-device-report-" in seen["default"]
    assert d.status_label.text() == tr("rep_saved", name="r.txt")


def test_save_cancelled_and_failed(qapp, tmp_path, make, monkeypatch, caplog):
    d = make(Build())
    ready(qapp, d)
    monkeypatch.setattr(mod.QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    d.save_button.click()
    assert d.status_label.text() == tr("rep_ready")
    bad = tmp_path / "missing-folder" / "r.txt"
    monkeypatch.setattr(mod.QFileDialog, "getSaveFileName", lambda *a: (str(bad), ""))
    d.save_button.click()
    assert d.status_label.text() == tr("rep_save_failed")
    assert "FileNotFoundError" in caplog.text and "missing-folder" not in caplog.text


def test_issue_button_opens_the_bare_url(make, monkeypatch):
    opened = []
    monkeypatch.setattr(about, "open_url", opened.append)
    d = make(Build())
    d.issue_button.click()
    assert opened == [about.DEVICE_REPORT_URL]


def test_access_from_about_and_settings(qapp, tmp_path):
    from taskbar_battery_widget.tray import TrayController
    t = TrayController(Config(tmp_path / "c.json"))
    row = t._settings.find("logs").children[-1]
    assert row.id == "device_report" and row.label() == tr("rep_menu")
    row.run()
    first = t._report
    assert first is not None and first.isVisible()
    first.hide()
    t.show_about()
    assert t._about.report_button.text() == tr("rep_menu")
    t._about.report_button.click()
    assert t._report is first and first.isVisible()
    t._set_language("es")                        # visible windows are kept
    assert t._report is first
    first.hide()
    t._set_language("en")
    assert t._report is None
    t.open_device_report()
    cancel = t._report._cancel
    t.hide()
    assert cancel.is_set()
    t._report.close()
    t._about.close()


def test_status_is_not_hidden_by_a_name_and_is_announced(qapp, make, monkeypatch):
    events = []
    monkeypatch.setattr(mod, "QAccessibleAnnouncementEvent", lambda obj, text: (obj, text))
    monkeypatch.setattr(mod.QAccessible, "updateAccessibility", events.append)
    d = make(Build())
    assert d.status_label.accessibleName() == ""
    ready(qapp, d)
    assert [text for _obj, text in events] == [tr("rep_working"), tr("rep_ready")]
    assert all(obj is d.status_label for obj, _text in events)


def test_real_announcement_does_not_fail(make):
    d = make(Build())
    d._set_status("hello")
    assert d.status_label.text() == "hello"


@pytest.mark.parametrize("on_controls", [True, False])
def test_focus_moves_to_preview_only_from_the_run_buttons(qapp, make, on_controls):
    build = Build(hold=True)
    d = make(build)
    d.show()
    d.create_button.click()
    (d.cancel_button if on_controls else d.close_button).setFocus()
    build.gate.set()
    finish(qapp, d)
    assert d.focusWidget() is (d.preview if on_controls else d.close_button)


@pytest.mark.parametrize("size, expected", [((1920, 1080), (640, 560)), ((600, 500), (510, 410))])
def test_initial_size_fits_the_screen(make, monkeypatch, size, expected):
    from PySide6.QtCore import QRect

    class Screen:
        def availableGeometry(self):
            return QRect(0, 0, *size)

    monkeypatch.setattr(mod.DeviceReportDialog, "screen", lambda self: Screen())
    assert make(Build())._initial_size() == expected


def test_preview_placeholder(make):
    assert make(Build()).preview.placeholderText() == tr("rep_empty")


def test_edited_report_is_replaced_only_when_confirmed(qapp, make, monkeypatch):
    build = Build()
    d = make(build)
    answers, asked = [False, True], []
    monkeypatch.setattr(d, "_confirm_replace", lambda: asked.append(1) or answers.pop(0))
    ready(qapp, d)
    ready(qapp, d)                                   # untouched: no question
    assert asked == [] and len(build.calls) == 2 and not d.preview.document().isModified()
    d.preview.textCursor().insertText("mine ")
    edited = d.preview.toPlainText()
    d.create_button.click()                          # No: the edits stay
    assert len(build.calls) == 2 and d.preview.toPlainText() == edited and d.create_button.isEnabled()
    ready(qapp, d)                                   # Yes
    assert len(asked) == 2 and len(build.calls) == 3 and d.preview.toPlainText() == build.text


@pytest.mark.parametrize("answer", ["Yes", "No"])
def test_confirm_box_defaults_to_no_and_is_guarded(make, monkeypatch, answer):
    seen = {}

    def run(box):
        seen.update(default=box.standardButton(box.defaultButton()), guarded=dialogs.dialog_open(), text=box.text())
        return getattr(mod.QMessageBox.StandardButton, answer)

    monkeypatch.setattr(mod.QMessageBox, "exec", run)
    assert make(Build())._confirm_replace() is (answer == "Yes")
    assert seen == {"default": mod.QMessageBox.StandardButton.No, "guarded": True, "text": tr("rep_replace")}


@pytest.mark.parametrize("end", ["done", "cancel"])
def test_progress_advances_while_listening(qapp, make, end):
    total = int(device_report.LISTEN_S)
    build = Build(hold=True, listening=True)
    d = make(build)
    d.create_button.click()
    assert d.progress.maximum() == 0 and not d._listen_timer.isActive()
    pump(qapp, lambda: d._listen_timer.isActive())
    assert d._listen_timer.interval() == 1000 and (d.progress.maximum(), d.progress.value()) == (total, 0)
    d._tick_listening()
    assert d.progress.value() == 1 and d.progress.accessibleName() == tr("rep_listening", n=total - 1)
    for _ in range(total + 2):
        d._tick_listening()
    assert d.progress.value() == total and not d._listen_timer.isActive()
    d._listen_timer.start()
    if end == "cancel":
        d.cancel_button.click()
    build.gate.set()
    finish(qapp, d)
    assert not d._listen_timer.isActive() and d.progress.maximum() == 0
    assert d.progress.accessibleName() == tr("rep_working")
