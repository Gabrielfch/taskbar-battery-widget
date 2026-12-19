"""Global hotkey + overlay: spec parsing, registration paths, window flags, timing, settings and config."""
import re

import pytest
from PySide6.QtCore import QCoreApplication, Qt

from taskbar_battery_widget import hotkey as hk
from taskbar_battery_widget import i18n, i18n_overlay, overlay
from taskbar_battery_widget.config import (Config, DEFAULTS, OVERLAY_CORNERS, OVERLAY_HOTKEYS,
                                           OVERLAY_SECONDS, _valid)
from taskbar_battery_widget.models import Device, visibility_key


class FakeUser32:
    def __init__(self, ok=True):
        self.ok = ok
        self.registered = []
        self.unregistered = []

    def RegisterHotKey(self, hwnd, hid, mods, vk):
        if self.ok:
            self.registered.append((hid, mods, vk))
        return self.ok

    def UnregisterHotKey(self, hwnd, hid):
        self.unregistered.append(hid)
        return True


@pytest.fixture
def fake_u32(monkeypatch):
    f = FakeUser32()
    monkeypatch.setattr(hk, "_user32", lambda: f)
    monkeypatch.setattr(hk.sys, "platform", "win32")
    return f


class Cfg:
    def __init__(self, **kw):
        self.d = dict(DEFAULTS)
        self.d.update(kw)

    def get(self, k):
        return self.d[k]


def dev(name="Mouse", level=80, **kw):
    return Device(id=kw.pop("id", name), name=name, kind=kw.pop("kind", "mouse"), battery=level,
                  connected=kw.pop("connected", True), **kw)


# ---------------------------------------------------------------- spec parsing
@pytest.mark.parametrize("spec", list(OVERLAY_HOTKEYS) + ["Ctrl+Shift+Alt+Win+F24", "Ctrl+9"])
def test_spec_round_trip(spec):
    mods, vk = hk.parse_spec(spec)
    assert hk.format_spec(mods, vk) == hk.normalize_spec(spec)


def test_spec_is_case_and_order_insensitive():
    assert hk.normalize_spec("alt + ctrl + b") == "Ctrl+Alt+B"
    assert hk.parse_spec("Ctrl+Alt+B") == (hk.MOD_CONTROL | hk.MOD_ALT, ord("B"))
    assert hk.parse_spec("Ctrl+Alt+F12") == (hk.MOD_CONTROL | hk.MOD_ALT, 0x7B)


@pytest.mark.parametrize("bad", ["", "B", "Ctrl", "Ctrl+", "Ctrl+Alt", "Ctrl+Ctrl+B", "Ctrl+B+C", "Ctrl+F25",
                                 "Ctrl+F0", "Ctrl+é", "Ctrl+Enter", None, 5, "x" * 100, "+Ctrl+B"])
def test_invalid_specs_rejected(bad):
    assert hk.parse_spec(bad) is None
    assert hk.normalize_spec(bad) is None


# ---------------------------------------------------------------- registration
def test_register_and_unregister(qapp, fake_u32):
    m = hk.HotkeyManager()
    assert m.register("Ctrl+Alt+B") is True
    assert m.spec == "Ctrl+Alt+B" and m.registered
    assert fake_u32.registered == [(hk.HOTKEY_ID, hk.MOD_CONTROL | hk.MOD_ALT | hk.MOD_NOREPEAT, ord("B"))]
    m.unregister()
    assert not m.registered and fake_u32.unregistered == [hk.HOTKEY_ID]
    m.unregister()                                  # idempotent
    assert fake_u32.unregistered == [hk.HOTKEY_ID]


def test_register_without_qapp_reserves_nothing(fake_u32, monkeypatch):
    monkeypatch.setattr(hk.QCoreApplication, "instance", staticmethod(lambda: None))
    m = hk.HotkeyManager()
    assert m.register("Ctrl+Alt+B") is False
    assert fake_u32.registered == [] and not m.registered


def test_register_failure_is_false_and_harmless(qapp, fake_u32):
    fake_u32.ok = False
    m = hk.HotkeyManager()
    assert m.register("Ctrl+Alt+B") is False
    assert not m.registered
    m.unregister()
    assert fake_u32.unregistered == []


def test_register_invalid_spec_or_dll_error(qapp, monkeypatch, fake_u32):
    m = hk.HotkeyManager()
    assert m.register("nonsense") is False

    def boom():
        raise OSError("no user32")
    monkeypatch.setattr(hk, "_user32", boom)
    assert m.register("Ctrl+Alt+B") is False


def test_reregister_replaces_previous(qapp, fake_u32):
    m = hk.HotkeyManager()
    m.register("Ctrl+Alt+B")
    m.register("Ctrl+Shift+B")
    assert m.spec == "Ctrl+Shift+B" and fake_u32.unregistered == [hk.HOTKEY_ID]


# ---------------------------------------------------------------- controller
class FakeHotkey:
    def __init__(self, ok=True):
        from PySide6.QtCore import QObject, Signal

        class _S(QObject):
            pressed = Signal()
        self._s = _S()
        self.pressed = self._s.pressed
        self.ok = ok
        self.calls = []

    def register(self, spec):
        self.calls.append(("register", spec))
        return self.ok

    def unregister(self):
        self.calls.append(("unregister",))


def make_ctl(qapp, ok=True, **cfg):
    fh = FakeHotkey(ok)
    ctl = overlay.OverlayController(Cfg(**cfg), hotkey_manager=fh)
    return ctl, fh


def test_apply_config_registers_and_flags_busy(qapp):
    ctl, fh = make_ctl(qapp)
    ctl.apply_config()
    assert fh.calls == [("unregister",), ("register", "Ctrl+Alt+B")] and not ctl.in_use_by_other_app
    ctl2, fh2 = make_ctl(qapp, ok=False)
    ctl2.apply_config()
    assert ctl2.in_use_by_other_app
    ctl2.toggle()                                       # still works, no crash
    assert ctl2.visible
    ctl2.shutdown()


def test_disabled_setting_only_unregisters(qapp):
    ctl, fh = make_ctl(qapp, overlay_hotkey_enabled=False)
    ctl.apply_config()
    assert fh.calls == [("unregister",)] and not ctl.in_use_by_other_app


def test_unregister_on_shutdown(qapp):
    ctl, fh = make_ctl(qapp)
    ctl.apply_config()
    ctl.toggle()
    ctl.shutdown()
    assert fh.calls[-1] == ("unregister",) and ctl.window is None


def test_hotkey_press_toggles_and_timer_hides(qapp):
    ctl, fh = make_ctl(qapp, overlay_seconds=10)
    ctl.set_devices([dev()])
    fh.pressed.emit()
    assert ctl.visible and ctl._timer.isActive() and ctl._timer.interval() == 10_000
    fh.pressed.emit()                                   # second press hides
    assert not ctl.visible and not ctl._timer.isActive()
    fh.pressed.emit()
    ctl._timer.timeout.emit()                           # duration elapsed
    assert not ctl.visible
    ctl.shutdown()


@pytest.mark.parametrize("secs", OVERLAY_SECONDS)
def test_duration_setting(qapp, secs):
    ctl, _ = make_ctl(qapp, overlay_seconds=secs)
    ctl.show()
    assert ctl._timer.interval() == secs * 1000
    ctl.shutdown()


def test_window_flags_never_take_focus(qapp):
    w = overlay.OverlayWindow()
    f = w.windowFlags()
    for flag in (Qt.WindowType.WindowTransparentForInput, Qt.WindowType.WindowStaysOnTopHint,
                 Qt.WindowType.FramelessWindowHint, Qt.WindowType.Tool, Qt.WindowType.WindowDoesNotAcceptFocus):
        assert f & flag
    assert w.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert w.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_rows_for_devices_respect_visibility_and_alias(qapp):
    hidden = visibility_key("hid")
    devs = [dev("Alias Name", 55, id="a", charging=True, kind="headset"), dev("Hidden", 10, id="hid"),
            dev("Off", None, id="off", connected=False)]
    rows = overlay.build_rows(devs, Cfg(hidden_devices=[hidden]))
    assert [(r.name, r.level, r.charging, r.kind) for r in rows] == [("Alias Name", 55, True, "headset")]
    rows = overlay.build_rows(devs, Cfg(hidden_devices=[hidden], show_disconnected=True))
    assert [r.name for r in rows] == ["Alias Name", "Off"]


def test_window_sizes_and_places_by_corner(qapp):
    from PySide6.QtCore import QRect
    w = overlay.OverlayWindow()
    w.set_rows(overlay.build_rows([dev("A"), dev("B", 20)], Cfg()))
    one = overlay.OverlayWindow()
    one.set_rows(overlay.build_rows([dev("A")], Cfg()))
    assert w.height() > one.height()
    screen = QRect(0, 0, 1920, 1080)
    w.place("top-left", screen)
    assert w.pos().x() < 100 and w.pos().y() < 100
    w.place("bottom-right", screen)
    assert w.geometry().right() < 1920 and w.geometry().bottom() < 1080 and w.pos().x() > 1500
    big = overlay.OverlayWindow()
    big.set_rows(overlay.build_rows([dev("A")], Cfg()), 1.3)
    assert big.height() > one.height()


def test_empty_overlay_renders(qapp):
    ctl, _ = make_ctl(qapp)
    ctl.show()
    assert ctl.window.rows == [] and ctl.visible
    ctl.window.grab()
    ctl.shutdown()


def test_painting_with_rows_does_not_fail(qapp):
    ctl, _ = make_ctl(qapp)
    ctl.set_devices([dev("Mouse", 80), dev("Headset", 15, kind="headset", charging=True), dev("Pad", None)])
    ctl.show()
    assert not ctl.window.grab().isNull() and len(ctl.window.rows) == 3
    ctl.shutdown()


# ---------------------------------------------------------------- config
def test_config_defaults_and_validation(tmp_path):
    assert DEFAULTS["overlay_hotkey_enabled"] is True and DEFAULTS["overlay_hotkey"] == "Ctrl+Alt+B"
    assert DEFAULTS["overlay_seconds"] == 5 and DEFAULTS["overlay_corner"] == "top-left"
    for v in OVERLAY_HOTKEYS:
        assert _valid("overlay_hotkey", v)
    assert not _valid("overlay_hotkey", "Ctrl+Q") and not _valid("overlay_hotkey", 3)
    assert all(_valid("overlay_seconds", n) for n in OVERLAY_SECONDS)
    assert not _valid("overlay_seconds", 7) and not _valid("overlay_seconds", True)
    assert all(_valid("overlay_corner", c) for c in OVERLAY_CORNERS)
    assert not _valid("overlay_corner", "middle") and not _valid("overlay_hotkey_enabled", "yes")
    cfg = Config(tmp_path / "c.json")
    cfg.set("overlay_seconds", 10)
    with pytest.raises(ValueError):
        cfg.set("overlay_corner", "bogus")
    assert cfg.get("overlay_seconds") == 10 and cfg.get("overlay_corner") == "top-left"
    (tmp_path / "bad.json").write_text('{"overlay_corner": "x", "overlay_seconds": 99, "overlay_hotkey": "Q"}')
    bad = Config(tmp_path / "bad.json")
    assert (bad.get("overlay_corner"), bad.get("overlay_seconds"), bad.get("overlay_hotkey")) == \
        ("top-left", 5, "Ctrl+Alt+B")


# ---------------------------------------------------------------- settings + strings
def test_settings_page_nodes_and_busy_row(qapp):
    from taskbar_battery_widget.settings_model import SettingsCallbacks, build_settings_model
    i18n.set_language("en")
    calls, busy = [], [False]
    cb = SettingsCallbacks(
        set_bool=lambda *a: None, set_threshold=lambda *a: None, set_palette=lambda *a: None,
        set_startup=lambda *a: None, open_device_log=lambda: None, open_logs_folder=lambda: None,
        startup_enabled=lambda: False, set_overlay_option=lambda k, v: calls.append((k, v)),
        overlay_in_use=lambda: busy[0])
    m = build_settings_model(Cfg(), cb)
    page = m.find("overlay")
    assert page.title() == "Overlay"
    assert [o.value for o in m.find("overlay_hotkey").options()] == list(OVERLAY_HOTKEYS)
    assert [o.label for o in m.find("overlay_seconds").options()] == ["3 s", "5 s", "10 s"]
    assert "fullscreen" in m.find("overlay_hotkey_enabled").tip().lower()
    note = m.find("overlay_in_use")
    assert not note.visible() and not note.enabled()
    busy[0] = True
    assert note.visible()
    m.find("overlay_hotkey_enabled").set(False)
    m.find("overlay_hotkey").set("Win+Alt+B")
    m.find("overlay_seconds").set(3)
    m.find("overlay_corner").set("bottom-left")
    assert calls == [("overlay_hotkey_enabled", False), ("overlay_hotkey", "Win+Alt+B"), ("overlay_seconds", 3),
                     ("overlay_corner", "bottom-left")]


def test_overlay_strings_complete_and_consistent():
    ph = re.compile(r"\{(\w+)\}")
    assert set(i18n_overlay.STRINGS) == set(i18n.LANGUAGES)
    en = i18n_overlay.STRINGS["en"]
    assert all(k.startswith("ov_") for k in en)
    for lang, table in i18n_overlay.STRINGS.items():
        assert set(table) == set(en), lang
        for k, text in table.items():
            assert text.strip() and set(ph.findall(text)) == set(ph.findall(en[k])), (lang, k)
            assert i18n._TABLES[lang][k] == text
    for k in ("ov_enable", "ov_in_use"):
        assert len({t[k] for t in i18n_overlay.STRINGS.values()}) == len(i18n.LANGUAGES)
