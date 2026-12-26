"""UI fixes of 1.22: taskbar child release, overlay order and icons, paint cost, menu and statistics memory."""
from __future__ import annotations

from test_attach_taskbar import TASKBAR_HWND, env  # noqa: F401 - pytest fixture

from taskbar_battery_widget.models import Device


# ------------------------------------------------------------------ attach to taskbar
def test_no_pills_releases_the_taskbar_child_and_pills_reattach_it(env):  # noqa: F811
    make, _state = env
    wd, _ = make()
    assert wd._attach_parent == TASKBAR_HWND
    wd.set_devices([])
    assert not wd.isVisible()
    assert wd._attach_parent == 0 and wd._child.hidden == 1
    frames = len(wd._child.frames)
    wd.set_devices([Device("1", "KB", "keyboard", 40, True)])
    assert wd._attach_parent == TASKBAR_HWND and len(wd._child.frames) > frames


def test_no_screen_releases_the_taskbar_child(env):  # noqa: F811
    make, _state = env
    wd, _ = make()
    wd._screens = lambda: []
    wd.update_position()
    assert wd._attach_parent == 0 and wd._child.hidden == 1
