"""Settings switch for beta readers (`beta_readers`)."""
from types import SimpleNamespace

from taskbar_battery_widget.config import DEFAULTS, Config
from taskbar_battery_widget.settings_model import build_settings_model


def _sources(tmp_path):
    c = Config(tmp_path / "c.json")
    model = build_settings_model(c, SimpleNamespace(set_bool=lambda k, v: c.set(k, v)))
    return c, model.find("sources")


def test_default_off():
    assert DEFAULTS["beta_readers"] is False


def test_toggle_in_sources_after_razer_wake(tmp_path):
    _, page = _sources(tmp_path)
    ids = [n.id for n in page.children]
    assert "beta_readers" in ids
    assert ids.index("beta_readers") == ids.index("razer_dongle_wake") + 1


def test_toggle_flips_config(tmp_path):
    c, page = _sources(tmp_path)
    t = next(n for n in page.children if n.id == "beta_readers")
    assert t.get() is False and t.tip()
    t.set(True)
    assert t.get() is True and Config(tmp_path / "c.json").get("beta_readers") is True
    t.set(False)
    assert Config(tmp_path / "c.json").get("beta_readers") is False
