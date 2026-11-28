"""TaskbarWidget drives its taskbar move hook: refresh on start / tick, stop on stop / close / destroy."""
import pytest

from taskbar_battery_widget import widget as w
from taskbar_battery_widget.config import Config


class FakeWatch:
    def __init__(self, on_move):
        self.on_move = on_move
        self.refreshes = 0
        self.stops = 0

    def refresh(self):
        self.refreshes += 1

    def stop(self, *_):
        self.stops += 1


@pytest.fixture
def make(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(w, "_TaskbarMoveWatch", FakeWatch)
    monkeypatch.setattr(w.taskbar, "is_fullscreen_on_monitor", lambda name: False)
    monkeypatch.setattr(w.taskbar, "taskbar_icons_centered", lambda: True)
    made = []

    def _make():
        wd = w.TaskbarWidget(Config(tmp_path / "config.json"))
        made.append(wd)
        return wd, wd._tb_watch

    yield _make
    for wd in made:
        wd.stop()
        wd.deleteLater()


def test_start_and_tick_refresh_the_hook(make):
    wd, watch = make()
    assert isinstance(watch, FakeWatch) and watch.refreshes == 0
    wd.start()
    assert watch.refreshes == 1
    wd._on_tick()
    assert watch.refreshes == 2


def test_taskbar_move_queues_one_update_while_running(make):
    wd, watch = make()
    watch.on_move()
    assert not wd._move_timer.isActive()        # not started: no placement
    wd.start()
    watch.on_move()
    watch.on_move()
    assert wd._move_timer.isActive()


def test_stop_stops_the_hook_and_the_move_timer(make):
    wd, watch = make()
    wd.start()
    watch.on_move()
    wd.stop()
    assert watch.stops == 1
    assert not wd._move_timer.isActive()


def test_close_stops_the_hook_and_the_move_timer(make):
    wd, watch = make()
    wd.start()
    watch.on_move()
    wd.close()
    assert watch.stops >= 1
    assert not wd._move_timer.isActive()


def test_destroyed_stops_the_hook(make):
    wd, watch = make()
    wd.destroyed.emit()
    assert watch.stops == 1
