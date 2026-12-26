import logging
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Never let unit tests write into the user's real profile (config.json, app.log, devices.log,
# last_known.json): point %APPDATA% / %LOCALAPPDATA% at a throwaway folder for the whole session.
_TEST_PROFILE = tempfile.mkdtemp(prefix="tbw-tests-")
os.environ["APPDATA"] = os.path.join(_TEST_PROFILE, "Roaming")
os.environ["LOCALAPPDATA"] = os.path.join(_TEST_PROFILE, "Local")
os.makedirs(os.environ["APPDATA"], exist_ok=True)
os.makedirs(os.environ["LOCALAPPDATA"], exist_ok=True)

import pytest
from PySide6.QtWidgets import QApplication


def pytest_unconfigure(config):
    """Remove this session's throwaway profile (only the folder created above)."""
    root = os.path.normcase(os.path.abspath(_TEST_PROFILE)) + os.sep
    for ref in list(logging._handlerList):      # app.log / devices.log handlers keep files open on Windows
        h = ref()
        if isinstance(h, logging.FileHandler) and os.path.normcase(h.baseFilename).startswith(root):
            h.close()
    shutil.rmtree(_TEST_PROFILE, ignore_errors=True)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _destroy_top_level_widgets() -> None:
    """Delete every top-level widget the tests left behind while the QApplication is still alive.

    Tests create hundreds of panels, menus and widgets without closing them. Left alone, their C++
    objects are torn down during interpreter finalization, after (or while) the QApplication goes away,
    which intermittently aborts the process with an access violation once all tests have passed
    (CI: "1944 passed" followed by exit code 1).
    """
    import gc
    from PySide6.QtCore import QCoreApplication, QEvent

    app = QApplication.instance()
    if app is None:
        return
    gc.collect()
    for w in app.topLevelWidgets():
        try:
            w.hide()
            w.deleteLater()
        except RuntimeError:            # already deleted on the C++ side
            pass
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    gc.collect()


@pytest.fixture(scope="session", autouse=True)
def _clean_qt_shutdown():
    yield
    _destroy_top_level_widgets()


_FULL_GC_EVERY = 50
_gc_tests = 0


@pytest.fixture(scope="session", autouse=True)
def _gc_only_on_main_thread():
    """Keep Python's cyclic garbage collector off worker threads.

    Automatic collection runs in whichever thread happens to allocate, and the suite's worker threads
    (DeviceMonitor, wireless scans, asyncio helpers) do. Garbage from earlier tests includes Qt widgets
    and QObjects caught in reference cycles; collecting them there destroys Qt objects off the GUI
    thread, which intermittently hung CI (timeout mid-suite) or crashed the process. Automatic
    collection is switched off for the session and done explicitly on the main thread between tests.
    """
    import gc
    was_enabled = gc.isenabled()
    gc.collect()
    gc.disable()
    yield
    gc.collect()
    if was_enabled:
        gc.enable()


@pytest.fixture(autouse=True)
def _collect_garbage_between_tests(_gc_only_on_main_thread):
    yield
    import gc
    global _gc_tests
    _gc_tests += 1
    gc.collect() if _gc_tests % _FULL_GC_EVERY == 0 else gc.collect(1)


@pytest.fixture(autouse=True)
def _english_ui():
    """The PC's own language must not decide test outcomes; a test may still switch it."""
    from taskbar_battery_widget import i18n
    i18n.set_language("en")
    yield
    i18n.set_language("en")


@pytest.fixture(autouse=True)
def _close_device_logs(monkeypatch):
    """Close the devices.log handlers a test opened (a DeviceHistory is rarely closed by its test).
    The handlers are held here so they are not garbage collected, still open, before the teardown."""
    from taskbar_battery_widget import device_history
    make = device_history.make_file_handler
    opened = []

    def tracked(path):
        handler = make(path)
        if os.path.basename(path) == "devices.log":
            opened.append(handler)
        return handler

    monkeypatch.setattr(device_history, "make_file_handler", tracked)
    yield
    for handler in opened:
        handler.close()


@pytest.fixture(autouse=True)
def _isolate_module_state():
    """Reset module-level registries so a deliberately hung thread or a cache entry from one test
    cannot leak into the next (e.g. a 'logitech' call still in-flight makes later scans skip it)."""
    from taskbar_battery_widget import hid_win, hidpp, razer, wireless

    def _reset():
        wireless._inflight.clear()
        hidpp._group_inflight.clear()
        hidpp._info_cache.clear()
        hid_win._info_cache.clear()
        hid_win._probe_tries.clear()
        for seen in (razer._last, razer._answered, razer._silent):
            seen.clear()
        wireless.reset_cache()
        wireless.set_sources(True, True)
        from taskbar_battery_widget import unit_links
        unit_links.default().reset(clear_disk=True)
        from taskbar_battery_widget import colors, icons
        colors.set_palette("classic")
        icons.set_icon_style("outline")
        from taskbar_battery_widget import custom_icons
        custom_icons.set_maps({}, {})
        custom_icons.clear_cache()
        from taskbar_battery_widget import animation
        animation.reset()
        app = sys.modules.get("taskbar_battery_widget.app")     # never import it just to reset it
        if app is not None:
            app._BETA_KEYS.clear()

    _reset()
    yield
    _reset()


@pytest.fixture(autouse=True)
def _no_real_taskbar(request, monkeypatch):
    """Widgets must not size themselves against the machine's real taskbar (it differs between
    developer PCs and CI runners and can collapse pills into a '+N' overflow pill). Tests that
    exercise the live Win32 calls opt out with @pytest.mark.live_taskbar."""
    if request.node.get_closest_marker("live_taskbar"):
        return
    from taskbar_battery_widget import taskbar
    monkeypatch.setattr(taskbar, "get_taskbar_info", lambda: None)
    monkeypatch.setattr(taskbar, "get_taskbar_infos", lambda: [])
    monkeypatch.setattr(taskbar, "monitor_devices", lambda: [])
    monkeypatch.setattr(taskbar, "monitor_stable_id", lambda name: "")
    # the real foreground app (a game, a presentation) must not decide test outcomes
    monkeypatch.setattr(taskbar, "is_fullscreen_foreground", lambda *a, **k: False)


@pytest.fixture(autouse=True)
def _windows_animations_on(monkeypatch):
    """The developer's own "Show animations in Windows" setting must not decide test outcomes."""
    from taskbar_battery_widget import animation
    monkeypatch.setattr(animation, "system_animations_enabled", lambda: True)


@pytest.fixture(autouse=True)
def _no_real_wireless_scan(monkeypatch):
    """Never touch real HID dongles from unit tests."""
    from taskbar_battery_widget import wireless
    monkeypatch.setattr(wireless, "scan_wireless", lambda: [])

