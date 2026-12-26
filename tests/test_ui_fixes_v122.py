"""UI fixes of 1.22: taskbar child release, overlay order and icons, paint cost, menu and statistics memory."""
from __future__ import annotations

from PySide6.QtGui import QColor, QImage
from test_attach_taskbar import TASKBAR_HWND, env  # noqa: F401 - pytest fixture

from taskbar_battery_widget import custom_icons, icons, overlay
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


def _painted(rows):
    card = overlay.OverlayWindow()
    card.set_rows(rows)
    return card, card.grab().toImage()


def test_overlay_draws_the_device_then_kind_image_even_without_an_icon_style(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(custom_icons, "icons_dir", lambda: tmp_path)
    for name, colour in (("00000000000000aa.png", "#ff0000"), ("00000000000000bb.png", "#0000ff")):
        img = QImage(32, 32, QImage.Format.Format_ARGB32)
        img.fill(QColor(colour))
        assert img.save(str(tmp_path / name))
    custom_icons.clear_cache()
    custom_icons.set_maps({"mouse": "00000000000000bb.png"}, {visibility_key("a"): "00000000000000aa.png"})
    icons.set_icon_style("none")
    try:
        card, shot = _painted(overlay.build_rows([_device("a"), _device("b")], Config(tmp_path / "c.json")))
        pad, row_h = 12, 30
        first, second = (shot.pixelColor(pad + 10, pad + i * row_h + row_h // 2).name() for i in (0, 1))
        assert (first, second) == ("#ff0000", "#0000ff")
    finally:
        custom_icons.set_maps({}, {})
        custom_icons.clear_cache()
        icons.set_icon_style("outline")


def test_overlay_without_icons_leaves_no_gap(qapp, tmp_path):
    rows = overlay.build_rows([_device("a")], Config(tmp_path / "c.json"))
    icons.set_icon_style("outline")
    with_icon, _ = _painted(rows)
    icons.set_icon_style("none")
    try:
        without, _ = _painted(rows)
    finally:
        icons.set_icon_style("outline")
    assert with_icon.width() - without.width() == 26
