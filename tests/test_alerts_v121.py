"""Per-device thresholds, stepped alerts, mute / snooze and the unplug reminder (alerts.py, config, panel)."""
import pytest
from PySide6.QtCore import QPoint

from taskbar_battery_widget import widget as w
from taskbar_battery_widget.alerts import AlertManager, muted_keys, set_mute, threshold_for
from taskbar_battery_widget.config import DEFAULTS, Config
from taskbar_battery_widget.i18n import set_language, tr
from taskbar_battery_widget.models import Device, visibility_key
from taskbar_battery_widget.panel_model import build_panel_model
from taskbar_battery_widget.settings_model import SettingsCallbacks, build_settings_model

KEY = visibility_key("d1")


def make(tmp_path, **settings):
    cfg = Config(tmp_path / "c.json")
    for k, v in settings.items():
        cfg.set(k, v)
    return cfg


def dev(level, i="d1", **kw):
    d = dict(id=i, name="Mouse", kind="mouse", battery=level, connected=True)
    d.update(kw)
    return Device(**d)


def setup_function(_):
    set_language("en")


# ------------------------------------------------------------------ threshold_for / config
def test_threshold_for_global_and_own(tmp_path):
    cfg = make(tmp_path)
    assert threshold_for(cfg, dev(50)) == 20
    cfg.set("device_thresholds", {KEY: 30})
    assert threshold_for(cfg, dev(50)) == 30
    assert threshold_for(cfg, dev(50, i="other")) == 20


def test_invalid_device_thresholds_are_ignored(tmp_path):
    cfg = make(tmp_path)
    with pytest.raises(ValueError):
        cfg.set("device_thresholds", "x")
    cfg.set("device_thresholds", {KEY: 4, "nonsense": 10, visibility_key("z"): 51, visibility_key("y"): True})
    assert cfg.get("device_thresholds") == {}
    path = tmp_path / "raw.json"
    path.write_text('{"device_thresholds": {"%s": 99, "%s": 25}}' % (KEY, visibility_key("k")), encoding="utf-8")
    assert Config(path).get("device_thresholds") == {visibility_key("k"): 25}
    assert threshold_for(Config(path), dev(50)) == 20      # bad value: back to the global one


def test_new_defaults(tmp_path):
    assert DEFAULTS["device_thresholds"] == {} and DEFAULTS["alert_mutes"] == {}
    assert DEFAULTS["stepped_alerts"] is True and DEFAULTS["unplug_reminder_pct"] == 0
    cfg = make(tmp_path)
    for bad in (70, 100, -1, True):
        with pytest.raises(ValueError):
            cfg.set("unplug_reminder_pct", bad)
    cfg.set("unplug_reminder_pct", 85)


def test_alert_mutes_validation(tmp_path):
    cfg = make(tmp_path)
    with pytest.raises(ValueError):
        cfg.set("alert_mutes", [1])
    cfg.set("alert_mutes", {KEY: {"until": None, "until_charged": False}, "zz": {"until": 5.0, "until_charged": False}})
    assert cfg.get("alert_mutes") == {}                     # never-ending / bad-key entries dropped
    cfg.set("alert_mutes", {KEY: {"until": 100, "until_charged": False}})
    assert cfg.get("alert_mutes") == {KEY: {"until": 100.0, "until_charged": False}}


# ------------------------------------------------------------------ per-device threshold in alerts / pills / panel
def test_per_device_threshold_alerts_only_that_device(tmp_path):
    am = AlertManager(make(tmp_path, device_thresholds={KEY: 30}))
    out = am.check([dev(28), dev(28, i="d2")], 0)
    assert len(out) == 1 and "28%" in out[0][1]


def test_pill_and_panel_follow_the_device_threshold(qapp, tmp_path):
    cfg = make(tmp_path, device_thresholds={KEY: 30}, animations="off")
    wd = w.TaskbarWidget(cfg)
    wd.set_devices([dev(28), dev(28, i="d2")])
    low = {p.device.id: p.low for p in wd._all_pills}
    assert low == {"d1": True, "d2": False}
    m = build_panel_model([dev(28), dev(28, i="d2")], [], True, lambda d: threshold_for(cfg, d), True, lang="en")
    assert [(r.device_id, r.status_text) for r in m.connected] == [("d1", "Low"), ("d2", "OK")]


# ------------------------------------------------------------------ stepped alerts
def test_stepped_sequence_20_10_5_without_duplicates(tmp_path):
    am = AlertManager(make(tmp_path))
    t = 0
    titles = []
    for level in (21, 20, 19, 15, 11, 10, 9, 6, 5, 4, 3):
        t += 60
        titles += [title for title, _ in am.check([dev(level)], t)]
    assert titles == ["Low battery", "Battery very low", "Battery very low"]


def test_stepped_off_gives_only_the_main_notice(tmp_path):
    am = AlertManager(make(tmp_path, stepped_alerts=False))
    n = sum(len(am.check([dev(b)], 60 * i)) for i, b in enumerate((20, 10, 5)))
    assert n == 1


def test_steps_only_below_the_threshold(tmp_path):
    am = AlertManager(make(tmp_path, device_thresholds={KEY: 8}))
    n = [len(am.check([dev(b)], 60 * i)) for i, b in enumerate((8, 5, 4))]
    assert n == [1, 1, 0]                                   # 10 is above 8: only the 5 % step is extra


def test_jump_below_all_steps_gives_one_notice(tmp_path):
    am = AlertManager(make(tmp_path))
    assert len(am.check([dev(4)], 0)) == 1
    assert am.check([dev(3)], 60) == []


def test_cooldown_repeats_only_the_main_step(tmp_path):
    am = AlertManager(make(tmp_path, notification_cooldown_min=60))
    assert len(am.check([dev(20)], 0)) == 1
    assert len(am.check([dev(10)], 10)) == 1                # new step, cooldown does not apply
    assert am.check([dev(10)], 3000) == []
    assert len(am.check([dev(9)], 3601)) == 1               # main step repeat after the cooldown


def test_rearm_after_charging(tmp_path):
    am = AlertManager(make(tmp_path))
    assert len(am.check([dev(5)], 0)) == 1
    assert am.check([dev(5, charging=True)], 10) == []
    assert am.check([dev(40, charging=True)], 20) == []     # above threshold + 5: everything re-armed
    assert len(am.check([dev(20)], 30)) == 1
    assert len(am.check([dev(10)], 40)) == 1
    assert len(am.check([dev(5)], 50)) == 1


# ------------------------------------------------------------------ mute
def test_mute_until_charged_survives_reload_and_clears_on_charging(tmp_path):
    cfg = make(tmp_path)
    set_mute(cfg, KEY, "charged", 0)
    cfg2 = Config(tmp_path / "c.json")                      # "restart"
    am = AlertManager(cfg2)
    assert muted_keys(cfg2, 0) == {KEY}
    assert am.check([dev(5)], 10) == []
    assert am.check([dev(6, charging=True)], 20) == []      # seen charging: mute ends
    assert cfg2.get("alert_mutes") == {} and muted_keys(cfg2, 20) == set()
    assert len(am.check([dev(5)], 30)) == 1


def test_timed_mute_expires(tmp_path):
    cfg = make(tmp_path)
    am = AlertManager(cfg)
    set_mute(cfg, KEY, "hour", 1000)
    assert am.check([dev(5)], 1000 + 3599) == []
    assert muted_keys(cfg, 1000 + 3599) == {KEY}
    assert len(am.check([dev(5)], 1000 + 3600)) == 1
    assert cfg.get("alert_mutes") == {}


def test_unmute_and_other_devices_unaffected(tmp_path):
    cfg = make(tmp_path)
    am = AlertManager(cfg)
    set_mute(cfg, KEY, "charged", 0)
    assert len(am.check([dev(5), dev(5, i="d2")], 0)) == 1
    set_mute(cfg, KEY, "off", 1)
    assert len(am.check([dev(5)], 2)) == 1


def test_muted_device_still_gets_the_full_charge_notice(tmp_path):
    cfg = make(tmp_path)
    am = AlertManager(cfg)
    set_mute(cfg, KEY, "hour", 0)
    am.check([dev(90, charging=True)], 1)
    out = am.check([dev(100, charging=True)], 2)
    assert [t for t, _ in out] == [tr("full_title")]


def test_panel_row_marks_muted():
    m = build_panel_model([dev(50), dev(50, i="d2")], [], True, 20, True, lang="en", muted=[KEY])
    assert [r.muted for r in m.connected] == [True, False]
    base = build_panel_model([dev(50)], [], True, 20, True, lang="en")
    assert base.signature != build_panel_model([dev(50)], [], True, 20, True, lang="en", muted=[KEY]).signature


# ------------------------------------------------------------------ unplug reminder
def test_unplug_reminder_once_per_session(tmp_path):
    am = AlertManager(make(tmp_path, unplug_reminder_pct=80, full_charge_alert=False))
    assert am.check([dev(70, charging=True)], 0) == []
    [(title, body)] = am.check([dev(80, charging=True)], 10)
    assert title == tr("al_unplug_title") and "80%" in body
    assert am.check([dev(85, charging=True)], 20) == []
    assert am.check([dev(85)], 30) == []                    # unplugged briefly: same session
    assert am.check([dev(86, charging=True)], 40) == []
    assert am.check([dev(70)], 100) == []
    assert am.check([dev(70)], 300) == []                   # not charging for > 2 min: session over
    assert len(am.check([dev(82, charging=True)], 400)) == 1


def test_unplug_reminder_off_and_not_charging(tmp_path):
    am = AlertManager(make(tmp_path))
    assert am.check([dev(95, charging=True)], 0) == []      # off by default
    am2 = AlertManager(make(tmp_path, unplug_reminder_pct=80))
    assert am2.check([dev(95)], 0) == []                    # not charging
    assert am2.check([dev(None, charging=True)], 1) == []


def test_unplug_reminder_is_independent_of_the_full_notice(tmp_path):
    am = AlertManager(make(tmp_path, unplug_reminder_pct=80))
    am.check([dev(70, charging=True)], 0)
    titles = [t for t, _ in am.check([dev(85, charging=True)], 1)]
    assert titles == [tr("al_unplug_title")]
    assert [t for t, _ in am.check([dev(100, charging=True)], 2)] == [tr("full_title")]


def test_unplug_reminder_respects_notifications_switch(tmp_path):
    am = AlertManager(make(tmp_path, unplug_reminder_pct=80, notifications_enabled=False))
    assert am.check([dev(90, charging=True)], 0) == []


# ------------------------------------------------------------------ settings nodes
def test_settings_nodes_exist_and_write():
    calls = []

    class C:
        d = {"stepped_alerts": True, "unplug_reminder_pct": 0}

        def get(self, k):
            return self.d[k]

    cb = SettingsCallbacks(
        set_bool=lambda k, v: calls.append((k, v)), set_threshold=lambda v: None, set_palette=lambda v: None,
        set_startup=lambda v: None, open_device_log=lambda: None, open_logs_folder=lambda: None,
        startup_enabled=lambda: False, set_value=lambda k, v: calls.append((k, v)))
    m = build_settings_model(C(), cb)
    assert m.find("stepped_alerts").get() is True
    ch = m.find("unplug_reminder_pct")
    assert [o.value for o in ch.options()] == [0, 80, 85, 90]
    assert ch.options()[0].label == "Off" and "voltage" in ch.options()[1].tip
    ch.set(85)
    m.find("stepped_alerts").set(False)
    assert calls == [("unplug_reminder_pct", 85), ("stepped_alerts", False)]


# ------------------------------------------------------------------ tray: forget drops the entries; menu
def test_forget_drops_threshold_and_mute(qapp, tmp_path):
    from taskbar_battery_widget.tray import TrayController
    cfg = make(tmp_path, show_disconnected=True)
    other = visibility_key("o")
    cfg.set("device_thresholds", {KEY: 30, other: 25})
    set_mute(cfg, KEY, "charged", 0)
    set_mute(cfg, other, "charged", 0)
    t = TrayController(cfg)
    t.set_devices([dev(50, connected=False)])
    t._on_forget(KEY, False)
    assert cfg.get("device_thresholds") == {other: 25}
    assert set(cfg.get("alert_mutes")) == {other}


def test_row_menu_sets_threshold_and_mute(qapp, tmp_path):
    from taskbar_battery_widget.tray import TrayController
    cfg = make(tmp_path)
    t = TrayController(cfg)
    t.set_devices([dev(50)])
    p = t._ensure_panel()
    p.show_at(QPoint(300, 300))
    t._refresh_panel()
    menu = p._row_menu(KEY)
    texts = [a.text() for a in menu.actions()]
    assert tr("al_menu_threshold") in texts and tr("al_mute_until_charged") in texts and tr("al_mute_1h") in texts
    sub = next(a for a in menu.actions() if a.text() == tr("al_menu_threshold")).menu()
    assert [a.text() for a in sub.actions()][0] == tr("al_use_global", pct=20)
    next(a for a in sub.actions() if a.text() == "30 %").trigger()
    assert cfg.get("device_thresholds") == {KEY: 30}
    menu = p._row_menu(KEY)                                 # the panel was rebuilt: take a fresh menu
    next(a for a in menu.actions() if a.text() == tr("al_mute_until_charged")).trigger()
    assert muted_keys(cfg, 0) == {KEY}
    t._refresh_panel()
    assert tr("al_unmute") in [a.text() for a in p._row_menu(KEY).actions()]
    sub = next(a for a in p._row_menu(KEY).actions() if a.text() == tr("al_menu_threshold")).menu()
    next(a for a in sub.actions() if a.text() == tr("al_use_global", pct=20)).trigger()
    assert cfg.get("device_thresholds") == {}
    p.close()
