"""Blue-noise tile: decoding and refresh pacing."""
import pytest

from taskbar_battery_widget import colors, custom_icons, halftone, icons


@pytest.fixture(autouse=True)
def fresh():
    halftone._set(False)
    halftone._state["runs"] = 0
    halftone._taps.clear()
    yield
    halftone._set(False)
    halftone._state["runs"] = 0
    halftone._taps.clear()
    halftone._timer = None


def taps(n, t0=100.0, gap=0.2):
    out = False
    for i in range(n):
        out = halftone.tap(t0 + i * gap)
    return out


def test_tile_decodes(qapp):
    img = halftone.tile()
    assert (img.width(), img.height()) == (128, 128)
    assert img.pixelColor(64, 64).alpha() == 255 and img.pixelColor(0, 0).alpha() == 0
    assert halftone.note("es") and halftone.note("xx") == halftone.note("en")


def test_five_quick_taps_flip_slow_ones_do_not(qapp):
    assert not taps(4)
    assert not halftone.engaged()
    assert not taps(5, t0=200.0, gap=0.6)
    assert not halftone.engaged()
    assert taps(5, t0=300.0) and halftone.engaged()
    assert taps(5, t0=400.0) and not halftone.engaged()


def test_first_run_ends_by_itself_later_ones_stay(qapp):
    taps(5)
    assert halftone.engaged() and halftone._timer.isActive()
    assert halftone._timer.interval() == 15_000
    halftone._timer.timeout.emit()
    assert not halftone.engaged()
    taps(5, t0=200.0)
    assert halftone.engaged()
    halftone._timer.timeout.emit()      # the first run's timer never ends a later run
    assert halftone.engaged()
    taps(5, t0=300.0)
    assert not halftone.engaged()


def test_first_run_timer_does_not_end_a_new_run(qapp):
    taps(5)
    first = halftone._timer
    taps(5, t0=200.0)                   # off by hand, then on again
    taps(5, t0=300.0)
    first.timeout.emit()
    assert halftone.engaged()


def test_overrides_are_in_memory_and_restored(qapp, tmp_path):
    from taskbar_battery_widget.config import Config
    cfg = Config(tmp_path / "c.json")
    before = dict(cfg.data) if hasattr(cfg, "data") else None
    base, tints = dict(colors.TASKBAR_BASE), {k: dict(v) for k, v in colors._TINTS.items()}
    green = colors.band_color("green", True).name()
    seen = []
    def listener():
        seen.append(halftone.engaged())
    halftone.subscribe(listener)
    try:
        taps(5)
        assert seen[-1] is True
        assert custom_icons.file_for("mouse", "h:0") == halftone.NAME
        assert custom_icons.usable(halftone.NAME)
        assert custom_icons.pixmap_for(halftone.NAME, 24, 1.0).width() == 24
        assert halftone.scale(100) == 200
        assert colors.band_color("green", True).name() != green
        assert icons.make_tray_icon(50, True).pixmap(64, 64).toImage() == halftone.pixmap(64).toImage()
        taps(5, t0=200.0)
        assert seen[-1] is False
    finally:
        halftone.unsubscribe(listener)
    assert custom_icons.file_for("mouse", "h:0") is None and halftone.scale(100) == 100
    assert colors.band_color("green", True).name() == green
    assert dict(colors.TASKBAR_BASE) == base and {k: dict(v) for k, v in colors._TINTS.items()} == tints
    if before is not None:
        assert dict(cfg.data) == before
    assert not (tmp_path / "c.json").exists() or "halftone" not in (tmp_path / "c.json").read_text()


def test_palette_picked_meanwhile_is_kept(qapp):
    from taskbar_battery_widget.tray import apply_appearance
    from taskbar_battery_widget.config import Config
    import tempfile, pathlib
    taps(5)
    tone = colors.band_color("green", True).name()
    cfg = Config(pathlib.Path(tempfile.mkdtemp()) / "c.json")
    cfg.set("color_palette", "pastel")
    apply_appearance(cfg)                       # a settings change while engaged keeps the tones
    assert colors.band_color("green", True).name() == tone
    taps(5, t0=200.0)
    assert colors.get_palette() == "pastel"
    assert colors.band_color("green", True).name() == colors.QColor(*colors._PASTEL["green"][0]).name()
    colors.set_palette("classic")
