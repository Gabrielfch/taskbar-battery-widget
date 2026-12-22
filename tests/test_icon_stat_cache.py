"""An animated icon must not hit the disk on every frame, and changes on disk are still noticed."""
import os

import pytest
from PySide6.QtGui import QColor, QImage

from taskbar_battery_widget import custom_icons as ci

NAME = "0123456789abcdef.png"


@pytest.fixture
def icon(tmp_path, monkeypatch, qapp):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    clock = [100.0]
    monkeypatch.setattr(ci.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(ci, "STAT_TTL_S", 5.0)
    ci.clear_cache()
    ci.icons_dir().mkdir(parents=True)
    path = ci.icons_dir() / NAME
    paint(path, "red")
    yield path, clock
    ci.clear_cache()


def paint(path, color):
    img = QImage(16, 16, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    assert img.save(str(path), "PNG")


def color_of(pm):
    return pm.toImage().pixelColor(8, 8).name()


def test_disk_is_checked_once_per_period(icon, monkeypatch):
    _path, clock = icon
    calls = []
    real = ci._mtime
    monkeypatch.setattr(ci, "_mtime", lambda p: (calls.append(p), real(p))[1])
    for _ in range(100):
        assert ci.usable(NAME) and ci.pixmap_for(NAME, 16, 1.0) is not None
    assert len(calls) == 1
    clock[0] += 5.1
    assert ci.usable(NAME)
    assert len(calls) == 2


def test_a_change_shows_after_the_period(icon):
    path, clock = icon
    assert color_of(ci.pixmap_for(NAME, 16, 1.0)) == "#ff0000"
    paint(path, "blue")
    os.utime(path, ns=(1, 1))
    clock[0] += 5.1
    assert color_of(ci.pixmap_for(NAME, 16, 1.0)) == "#0000ff"


def test_missing_file_is_picked_up_at_once(icon):
    path, _clock = icon
    data = path.read_bytes()
    path.unlink()
    assert not ci.usable(NAME) and ci.pixmap_for(NAME, 16, 1.0) is None
    path.write_bytes(data)
    assert ci.usable(NAME) and ci.pixmap_for(NAME, 16, 1.0) is not None


def test_file_replaced_while_remembered_recovers(icon):
    """Deleted within the period: the failed load is not pinned to the old stamp when the file returns."""
    path, _clock = icon
    data, st = path.read_bytes(), path.stat()
    assert ci.usable(NAME)
    path.unlink()
    assert ci.pixmap_for(NAME, 16, 1.0) is None
    path.write_bytes(data)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert ci.pixmap_for(NAME, 16, 1.0) is not None
