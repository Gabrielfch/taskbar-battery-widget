"""UI review round 2: wrapping notices, overlay per-device threshold / dim / marker, row menu by keyboard,
earbuds parts line, overlay glyph, hotkey list."""
import re

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from taskbar_battery_widget import device_panel as dp
from taskbar_battery_widget import hotkey, i18n, icons, overlay
from taskbar_battery_widget import i18n_alerts, i18n_overlay
from taskbar_battery_widget.config import DEFAULTS, OVERLAY_HOTKEYS, Config
from taskbar_battery_widget.models import Device, visibility_key
from taskbar_battery_widget.panel_model import build_panel_model
from taskbar_battery_widget.settings_model import Notice, SettingsCallbacks, build_settings_model
from taskbar_battery_widget.settings_view import WARN_DARK, WARN_LIGHT


class Cfg:
    def __init__(self, **kw):
        self.d = dict(DEFAULTS)
        self.d.update(kw)

    def get(self, k):
        return self.d[k]


def dev(name="Mouse", level=80, **kw):
    return Device(id=kw.pop("id", name), name=name, kind=kw.pop("kind", "mouse"), battery=level,
                  connected=kw.pop("connected", True), **kw)


def lum(c: QColor) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def contrast(a: QColor, b: QColor) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ---------------------------------------------------------------- notices
def make_model(busy_api=False, busy_key=False, **cfg):
    i18n.set_language("en")
    c = Cfg(**cfg)
    cb = SettingsCallbacks(
        set_bool=lambda *a: None, set_threshold=lambda *a: None, set_palette=lambda *a: None,
        set_startup=lambda *a: None, open_device_log=lambda: None, open_logs_folder=lambda: None,
        startup_enabled=lambda: False, overlay_in_use=lambda: busy_key, api_busy=lambda: busy_api)
    return c, build_settings_model(c, cb)


def test_notices_are_notices_in_place():
    c, m = make_model(busy_api=True, busy_key=True, local_api_enabled=True, overlay_hotkey_enabled=True)
    ov = [n.id for n in m.find("overlay").children]
    assert ov.index("overlay_in_use") == ov.index("overlay_hotkey") + 1
    assert "overlay_fullscreen_note" not in ov
    it = [n.id for n in m.find("integrations").children]
    assert it.index("int_port_busy") == it.index("local_api_enabled") + 1
    for nid in ("overlay_in_use", "int_port_busy"):
        assert isinstance(m.find(nid), Notice) and m.find(nid).visible()
    assert "Ctrl+Alt+B" in m.find("overlay_in_use").label()
    assert "47210" in m.find("int_port_busy").label()


def test_notice_hidden_when_not_busy_and_not_searchable():
    c, m = make_model(busy_api=False, busy_key=False, local_api_enabled=True)
    assert not m.find("overlay_in_use").visible() and not m.find("int_port_busy").visible()
    c, m = make_model(busy_api=True, busy_key=True, local_api_enabled=True)
    assert not any(isinstance(h.node, Notice) for h in m.search("port") + m.search("shortcut"))


def test_notice_row_wraps_with_warning_colour(qapp):
    c, m = make_model(busy_api=True, busy_key=True, local_api_enabled=True, overlay_hotkey_enabled=True)
    p = dp.DevicePanel(dark=True)
    p.set_model(build_panel_model([dev("Mouse")], set(), False, 20, True, True))
    p.set_settings_model(m)
    p.show_at(QPoint(400, 400))
    try:
        p.show_settings()
        v = p.settings_view
        for page in ("integrations", "overlay"):
            v._enter(m.find(page))
            labs = [lb for lb in v.findChildren(QLabel) if lb.objectName() == "notice"]
            assert len(labs) == 1
            lb = labs[0]
            assert lb.wordWrap() and lb.accessibleName() == lb.text() and lb.accessibleDescription()
            assert lb.minimumSizeHint().width() <= 300       # never forces the panel wider
            v.go_back()
    finally:
        p.close()


def test_warning_colours_have_enough_contrast():
    assert contrast(WARN_DARK, QColor(32, 32, 32)) >= 4.5
    assert contrast(WARN_LIGHT, QColor(243, 243, 243)) >= 4.5
    assert contrast(WARN_LIGHT, QColor(255, 255, 255)) >= 4.5


def test_strings_parity_new_keys():
    ph = re.compile(r"\{(\w+)\}")
    en = i18n_overlay.STRINGS["en"]
    assert "ov_fullscreen_note" not in en
    for lang, t in i18n_overlay.STRINGS.items():
        assert "ov_fullscreen_note" not in t
        assert set(ph.findall(t["ov_in_use"])) == {"spec"}, lang
        assert t["ov_warning"].strip()
    for lang, t in i18n_alerts.STRINGS.items():
        assert len(t["al_stepped_tip"]) > 40, lang


# ---------------------------------------------------------------- hotkeys / icon
def test_hotkey_list_and_parse():
    assert "Win+Alt+B" not in OVERLAY_HOTKEYS and "Ctrl+Shift+Alt+B" in OVERLAY_HOTKEYS
    for spec in OVERLAY_HOTKEYS:
        assert hotkey.parse_spec(spec) is not None, spec


def test_old_hotkey_in_config_falls_back(tmp_path):
    (tmp_path / "c.json").write_text('{"overlay_hotkey": "Win+Alt+B"}')
    assert Config(tmp_path / "c.json").get("overlay_hotkey") == "Ctrl+Alt+B"


def test_overlay_page_has_own_glyph(qapp):
    _c, m = make_model()
    assert m.find("overlay").icon == "overlay" and "overlay" in icons._GLYPHS
    assert icons._GLYPHS["overlay"] is not icons._GLYPHS["position"]
    assert not icons.glyph_icon("overlay", 18, QColor(255, 255, 255)).isNull()


# ---------------------------------------------------------------- overlay rows
def test_overlay_uses_per_device_threshold():
    key = visibility_key("A")
    cfg = Cfg(low_threshold=20, device_thresholds={key: 50})
    rows = overlay.build_rows([dev("A", 40, id="A"), dev("B", 40, id="B")], cfg)
    assert [r.low for r in rows] == [True, False]


def test_overlay_low_marker_not_when_charging_or_disconnected():
    rows = overlay.build_rows([dev("A", 10, charging=True), dev("B", 10, id="B", connected=False)],
                              Cfg(show_disconnected=True))
    assert [r.low for r in rows] == [False, False] and rows[1].dimmed


def test_overlay_renders_marker_dim_and_border(qapp):
    rows = overlay.build_rows([dev("A", 10), dev("B", 60, id="B", connected=False)], Cfg(show_disconnected=True))
    w = overlay.OverlayWindow()
    w.set_rows(rows)
    img = w.grab().toImage()
    assert not img.isNull() and overlay.BG_ALPHA >= 235
    assert w._dim(QColor(255, 255, 255), rows[1]).alpha() < 255 and w._dim(QColor(255, 255, 255), rows[0]).alpha() == 255
    empty = overlay.OverlayWindow()
    empty.set_rows([])
    assert not empty.grab().toImage().isNull()


# ---------------------------------------------------------------- panel
def test_earbuds_parts_on_own_line_and_nbsp(qapp):
    i18n.set_language("en")
    d = dev("Buds", 80, kind="headset", parts=((100, False), (80, True), (None, False)))
    pm = build_panel_model([d], set(), False, 20, True, True)
    row = pm.connected[0]
    assert row.parts_text and row.parts_text not in row.status_text
    assert "L\u00a0100\u00a0%" in row.parts_text
    p = dp.DevicePanel(dark=True)
    p.set_model(pm)
    p.show_at(QPoint(300, 300))
    try:
        texts = [lb.text() for lb in p.findChildren(QLabel)]
        assert row.parts_text in texts
        assert any(t.endswith(row.status_text) and row.parts_text not in t for t in texts)
    finally:
        p.close()


def test_row_menu_by_keyboard_and_muted_description(qapp, monkeypatch):
    i18n.set_language("en")
    d = dev("Mouse", 50, id="d1")
    key = visibility_key("d1")
    p = dp.DevicePanel(dark=True)
    p.set_model(build_panel_model([d], set(), True, 20, True, muted=[key]))
    p.show_at(QPoint(300, 300))
    opened = []

    class FakeMenu:
        def exec(self, pos):
            opened.append(pos)

        def deleteLater(self):
            pass

    monkeypatch.setattr(p, "_row_menu", lambda k: FakeMenu() if k == key else None)
    try:
        btn = p._buttons[(key, "alias")]
        assert i18n.tr("al_muted_tip") in btn.accessibleDescription()
        btn.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(btn, Qt.Key.Key_Menu)
        QTest.keyClick(btn, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClick(btn, Qt.Key.Key_F10)            # plain F10 must not open it
        assert len(opened) == 2
    finally:
        p.close()
