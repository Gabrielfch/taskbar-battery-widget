"""UI fixes of 1.22: taskbar child release, overlay order and icons, paint cost, menu and statistics memory."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QContextMenuEvent, QImage, QRegion
from PySide6.QtWidgets import QMenu, QWidget
from test_attach_taskbar import TASKBAR_HWND, env  # noqa: F401 - pytest fixture
from test_stats_window import make_csv, wait_loaded

from taskbar_battery_widget import custom_icons, icons, overlay, stats_window
from taskbar_battery_widget import device_panel as dp
from taskbar_battery_widget import widget as w
from taskbar_battery_widget.colors import battery_color
from taskbar_battery_widget.config import Config
from taskbar_battery_widget.models import Device, visibility_key
from taskbar_battery_widget.panel_model import build_panel_model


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


# ------------------------------------------------------------------ paint cost
def _pills(tmp_path, devices, **values):
    cfg = Config(tmp_path / "paint.json")
    for key, value in values.items():
        cfg.set(key, value)
    wd = w.TaskbarWidget(cfg)
    wd.set_devices(devices)
    return wd, cfg


def test_a_full_battery_on_charge_does_not_pulse(qapp, tmp_path):
    icons.set_icon_style("outline")
    wd, _ = _pills(tmp_path, [Device("a", "a", "mouse", 100, True, charging=True),
                              Device("b", "b", "mouse", 99, True, charging=True)])
    try:
        assert [i for i, _ms in wd._anim_plan(0)] == [1]
        wd._anim_live = lambda: True
        now = [0]
        wd._clock.now_ms = lambda: now[0]
        x, y, width, h = wd._rects[0]
        full = wd._render_image().copy(x, y, width, h)
        now[0] = 1000       # trough of the charging pulse
        assert wd._render_image().copy(x, y, width, h) == full
    finally:
        del wd._clock.now_ms        # the clock is shared
        wd.close()


@pytest.mark.parametrize("style", ["classic", "soft", "transparent", "compact"])
def test_partial_repaint_draws_only_the_touched_pill_and_looks_the_same(qapp, tmp_path, monkeypatch, style):
    wd, _ = _pills(tmp_path, [_device("a"), _device("b", level=15), _device("c")], pill_style=style)
    try:
        drawn = []
        real = w.draw_kind_icon
        monkeypatch.setattr(w, "draw_kind_icon", lambda *args: drawn.append(1) or real(*args))
        full = wd.grab().toImage()
        for x, y, width, h in wd._rects:
            drawn.clear()
            area = QRect(x - 1, y - 1, width + 2, h + 2)
            part = QImage(full.size(), full.format())
            part.setDevicePixelRatio(full.devicePixelRatio())
            part.fill(Qt.GlobalColor.transparent)
            wd.render(part, area.topLeft(), QRegion(area))
            assert len(drawn) == 1
            assert part.copy(x, y, width, h) == full.copy(x, y, width, h)
    finally:
        wd.close()


def test_painting_does_not_re_read_the_per_device_thresholds(qapp, tmp_path, monkeypatch):
    wd, cfg = _pills(tmp_path, [_device("a", level=33), _device("b")],
                     device_thresholds={visibility_key("a"): 40})
    try:
        assert wd._pills[0].alert
        read = []
        real = cfg.get
        monkeypatch.setattr(cfg, "get", lambda key: read.append(key) or real(key))
        wd.grab()
        assert "device_thresholds" not in read
        assert wd.pill_color(wd._pills[0]) == battery_color(33, False, 40, wd._pill_dark())
    finally:
        wd.close()


# ------------------------------------------------------------------ panel row menus
@pytest.mark.parametrize("how", ["mouse", "keyboard"])
def test_row_menus_are_deleted_after_use(qapp, tmp_path, monkeypatch, how):
    panel = dp.DevicePanel(dark=True)
    try:
        panel.set_model(build_panel_model([_device("a"), _device("b")], (), True, 20, True))
        build = panel._row_menu

        def closing_menu(key):
            menu = build(key)
            QTimer.singleShot(0, menu.close)       # exec() returns at once
            return menu

        monkeypatch.setattr(panel, "_row_menu", closing_menu)
        row = next(r for r in panel.findChildren(QWidget) if getattr(r, "key", None) == visibility_key("a"))
        for _ in range(3):
            if how == "mouse":
                row.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(1, 1), QPoint(1, 1)))
            else:
                button = panel._buttons[(visibility_key("a"), "alias")]
                monkeypatch.setattr(panel, "focusWidget", lambda b=button: b)
                assert panel._open_focused_row_menu()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert panel.findChildren(QMenu) == []
    finally:
        panel.close()
        panel.deleteLater()


# ------------------------------------------------------------------ statistics
def test_a_closed_statistics_window_drops_the_log_and_reloads_on_reopen(qapp, tmp_path):
    path = tmp_path / "log.csv"
    make_csv(path)
    windows = stats_window.StatsWindows()
    try:
        win = windows.open("a", "Mouse", path)
        wait_loaded(qapp, win)
        total = len(win._samples)
        assert total and win.level_chart._series
        win.close()
        assert win._samples == [] and win._stats is None
        assert win.level_chart._series == [] and win.drop_chart._bars == [] and win.charges_chart._bars == []
        for reopen in (lambda: windows.open("a", "Mouse", path), win.show):
            win.close()
            reopen()
            wait_loaded(qapp, win)
            assert len(win._samples) == total and win.level_chart._series
    finally:
        windows.close_all()
