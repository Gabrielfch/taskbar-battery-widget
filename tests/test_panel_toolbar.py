"""Panel toolbar (refresh / show all / settings / about / quit), state tooltips and tray wiring."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton

from taskbar_battery_widget import device_panel as dp
from taskbar_battery_widget.config import Config
from taskbar_battery_widget.i18n import set_language
from taskbar_battery_widget.icons import (about_icon, gear_icon, power_icon, refresh_icon,
                                          show_all_icon)
from taskbar_battery_widget.models import Device, visibility_key
from taskbar_battery_widget.panel_model import build_panel_model
from taskbar_battery_widget.tray import TrayController

ORDER = ["refresh", "show_all", "settings", "personalization", "about", "quit"]
LABELS = {"en": ["Refresh", "Show all in the taskbar", "Settings", "Personalization", "About", "Quit"],
          "es": ["Actualizar", "Mostrar todos en la barra", "Configuración", "Personalización", "Acerca de", "Salir"]}


def dev(i, name=None, battery=50, connected=True):
    return Device(id=i, name=name or f"Dev {i}", kind="mouse", battery=battery, connected=connected)


def model(devs, hidden=(), show_disc=True, lang="en"):
    return build_panel_model(devs, hidden, show_disc, 20, True, lang=lang)


@pytest.fixture
def panel(qapp):
    p = dp.DevicePanel(dark=True, show_logging=True)
    yield p
    p.close()
    p.deleteLater()


@pytest.mark.parametrize("lang", ["en", "es"])
def test_toolbar_buttons_icons_tooltips_names(qapp, lang):
    set_language(lang)
    p = dp.DevicePanel(dark=True)
    p.set_model(model([dev("a")], lang=lang))
    assert list(p._toolbar) == ORDER
    for key, label in zip(ORDER, LABELS[lang]):
        b = p._toolbar[key]
        assert (b.width(), b.height()) == (32, 32)
        assert not b.icon().isNull()
        assert b.toolTip() == label and b.accessibleName() == label
        assert b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    p.close()


def test_toolbar_actions_emit(panel):
    got = []
    panel.refresh_requested.connect(lambda: got.append("refresh"))
    panel.show_all_requested.connect(lambda: got.append("show_all"))
    panel.about_requested.connect(lambda: got.append("about"))
    panel.quit_requested.connect(lambda: got.append("quit"))
    panel.settings_requested.connect(lambda r: got.append(("settings", r.size().width())))
    panel.personalization_requested.connect(lambda: got.append("personalization"))
    panel.set_model(model([dev("a")], hidden=[visibility_key("a")]))
    for k in ORDER:
        panel._toolbar[k].click()
    assert got == ["refresh", "show_all", ("settings", 32), "personalization", "about", "quit"]


def test_show_all_disabled_when_nothing_hidden(panel):
    panel.set_model(model([dev("a")]))
    assert not panel._toolbar["show_all"].isEnabled()
    panel.set_model(model([dev("a")], hidden=[visibility_key("a")]))
    assert panel._toolbar["show_all"].isEnabled()


def wait_focus(widget, timeout_ms=2000):
    for _ in range(timeout_ms // 10):
        if widget.hasFocus():
            return True
        QTest.qWait(10)
    return widget.hasFocus()


def test_keyboard_toolbar(panel):
    got = []
    panel.refresh_requested.connect(lambda: got.append("refresh"))
    panel.set_model(model([dev("a")], hidden=[visibility_key("a")]))
    panel.show_at(QPoint(300, 300))
    assert QTest.qWaitForWindowActive(panel)
    t = panel._toolbar
    t["refresh"].setFocus()
    assert wait_focus(t["refresh"])
    QTest.keyClick(t["refresh"], Qt.Key.Key_Return)         # Enter activates
    QTest.keyClick(t["refresh"], Qt.Key.Key_Space)          # Space activates
    assert got == ["refresh", "refresh"]
    QTest.keyClick(t["refresh"], Qt.Key.Key_Right)
    assert t["show_all"].hasFocus()
    QTest.keyClick(t["show_all"], Qt.Key.Key_Right)
    assert t["settings"].hasFocus()
    QTest.keyClick(t["settings"], Qt.Key.Key_Right)
    assert t["personalization"].hasFocus()
    QTest.keyClick(t["personalization"], Qt.Key.Key_Right)
    assert t["about"].hasFocus()
    QTest.keyClick(t["about"], Qt.Key.Key_Left)
    assert t["personalization"].hasFocus()
    QTest.keyClick(t["personalization"], Qt.Key.Key_Left)
    assert t["settings"].hasFocus()
    QTest.keyClick(t["settings"], Qt.Key.Key_Up)             # back to the device rows
    assert panel._nav[-1].hasFocus()


def test_keyboard_skips_disabled_show_all(panel):
    panel.set_model(model([dev("a")]))
    panel.show_at(QPoint(300, 300))
    assert QTest.qWaitForWindowActive(panel)
    panel._toolbar["refresh"].setFocus()
    assert wait_focus(panel._toolbar["refresh"])
    QTest.keyClick(panel._toolbar["refresh"], Qt.Key.Key_Right)
    assert panel._toolbar["settings"].hasFocus()


def test_state_tooltips_update_after_toggle(panel):
    panel.set_model(model([dev("a", "Mouse"), dev("c", "Gone", connected=False)]))
    btns = panel.findChildren(QToolButton)
    eye = next(b for b in btns if b.accessibleName() == "Show Mouse in the taskbar")
    assert eye.toolTip() == "Hide"
    eye.click()
    assert eye.toolTip() == "Show"
    rec = next(b for b in btns if b.accessibleName() == "Record Mouse to the detailed log")
    assert rec.toolTip() == "Record"
    rec.click()
    assert rec.toolTip() == "Stop recording"
    known = next(b for b in btns if b.accessibleName() == "Show known devices in the taskbar")
    assert known.toolTip() == "Hide known"
    known.click()
    assert known.toolTip() == "Show known"


def test_open_log_tooltip_and_spanish(qapp):
    set_language("es")
    p = dp.DevicePanel(dark=True, show_logging=True)
    p.set_model(model([dev("a", "Raton"), dev("c", "Viejo", connected=False)], lang="es"),
                logging_keys=[visibility_key("a")])
    tips = {b.toolTip() for b in p.findChildren(QToolButton)}
    assert {"Ocultar", "Detener grabación", "Estadísticas", "Ocultar conocidos"} <= tips
    p.close()


def test_icons_render_1x_and_2x(qapp):
    for make in (refresh_icon, show_all_icon, gear_icon, about_icon, power_icon):
        ic = make(18, QColor(255, 255, 255))
        for side in (18, 36):
            pm = ic.pixmap(side, side)
            assert isinstance(pm, QPixmap) and not pm.isNull()
            img = pm.toImage()
            assert any(img.pixelColor(x, y).alpha() for x in range(img.width()) for y in range(img.height()))


# ---------------------------------------------------------------- tray wiring
def make_tray(tmp_path):
    t = TrayController(Config(tmp_path / "c.json"))
    t.set_devices([Device("a", "A", "mouse", 80, True)])
    return t


def test_tray_has_no_context_menu(qapp, tmp_path):
    t = make_tray(tmp_path)
    assert t._tray.contextMenu() is None


def test_tray_toolbar_actions(qapp, tmp_path, monkeypatch):
    t = make_tray(tmp_path)
    t.open_panel()
    p = t._panel
    got = []
    t.refresh_requested.connect(lambda: got.append("refresh"))
    t.quit_requested.connect(lambda: got.append("quit"))
    monkeypatch.setattr(t, "show_about", lambda: got.append("about"))
    p._toolbar["refresh"].click()
    assert got == ["refresh"] and p.isVisible()             # refresh keeps the panel open
    p._toolbar["about"].click()
    assert got[-1] == "about" and p.isVisible()             # About opens above; the panel stays
    t.open_panel()
    p._toolbar["quit"].click()
    assert got[-1] == "quit" and not p.isVisible()


def _wait_for(cond, timeout_ms: int = 3000) -> bool:
    """Process events until cond() is true (PySide6's QTest has no qWaitFor)."""
    waited = 0
    while not cond() and waited < timeout_ms:
        QTest.qWait(20)
        waited += 20
    return bool(cond())


def test_tray_gear_shows_settings_page_and_keeps_panel(qapp, tmp_path):
    set_language("es")
    t = make_tray(tmp_path)
    t.open_panel()
    t._panel._toolbar["settings"].click()
    assert t._panel.isVisible() and t._panel.in_settings
    v = t._panel.settings_view
    assert v.title_text() == "Configuración"
    assert [r.rid for r in v.rows().values()] == ["sources", "alerts", "logs", "integrations",
                                                   "start_with_windows",
                                                   "personalization", "overlay", "tutorial", "whats_new"]
    assert [r._label for r in v.rows().values()] == ["Fuentes de datos", "Alertas", "Registros", "Integraciones",
                                                     "Iniciar con Windows",
                                                     "Personalización", "Superposición", "Tutorial", "Novedades"]
    t._panel.close()


def test_show_settings_menu_opens_closed_panel(qapp, tmp_path):
    t = make_tray(tmp_path)
    t.show_settings_menu()
    assert t._panel.isVisible() and t._panel.in_settings
    t._panel.close()


def test_tooltips_are_short(qapp):
    """Floating labels stay short (<= 30 chars); the full text lives in the accessible name."""
    p = dp.DevicePanel(dark=True, show_logging=True)
    p.set_model(model([dev("a", "A very long wireless headset name"), dev("c", "Gone", connected=False)]),
                logging_keys=[visibility_key("a")])
    for b in p.findChildren(QToolButton):
        assert len(b.toolTip()) <= 30, b.toolTip()
    p.close()
