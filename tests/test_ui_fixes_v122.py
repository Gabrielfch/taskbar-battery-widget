"""UI fixes of 1.22: taskbar child release, overlay order and icons, paint cost, menu and statistics memory."""
from __future__ import annotations

from test_attach_taskbar import TASKBAR_HWND, env  # noqa: F401 - pytest fixture

from taskbar_battery_widget import overlay
from taskbar_battery_widget.config import Config
from taskbar_battery_widget.models import Device, visibility_key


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


# ------------------------------------------------------------------ overlay
def _device(key: str, kind: str = "mouse", level: int = 70) -> Device:
    return Device(key, key, kind, level, True)


def test_overlay_rows_follow_the_user_order(tmp_path):
    cfg = Config(tmp_path / "order.json")
    cfg.set("device_order", [visibility_key("c"), visibility_key("a")])
    rows = overlay.build_rows([_device("a"), _device("b"), _device("c")], cfg)
    assert [r.name for r in rows] == ["c", "a", "b"]
