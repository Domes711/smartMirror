"""Rules of the distance sensor with a clock moved by hand."""

import pytest

from features.data import defaults
from features.distance import service
from features.distance.constants import DEFAULTS, STREAM_TIMEOUT_S
from features.distance.driver import cm_from_echo


class Setup:
    def __init__(self):
        self.now, self.states, self.streams = 100.0, [], []
        self.distance = service.DistanceService(self.states.append, self.streams.append)

    def window(self, *samples):
        """Measurements of one window of a second."""
        for cm in samples:
            self.distance.take(cm)
        self.now += 1
        self.distance.take(samples[-1])


@pytest.fixture
def m(monkeypatch):
    setup = Setup()
    monkeypatch.setattr(service, "_now", lambda: setup.now)
    return setup


def test_the_defaults_are_the_same_as_in_data():
    assert DEFAULTS == defaults.values("distance")


def test_the_way_of_the_sound():
    assert cm_from_echo(0.01) == pytest.approx(171.5)
    assert cm_from_echo(0) == 0


def test_coming_counts_at_once_and_leaving_after_several_windows(m):
    m.window(25)
    assert m.states == [{"active": True, "present": True}]
    m.window(200)
    m.window(None)
    assert len(m.states) == 1
    m.window(200)
    assert m.states[1:] == [{"active": True, "present": False}]


def test_one_far_window_in_between_does_not_matter(m):
    for cm in (25, 200, 200, 25, 200, 200):
        m.window(cm)
    assert m.states == [{"active": True, "present": True}]


@pytest.mark.parametrize("samples,average", [
    ((20, 30, 40, 30), 30), ((None, 20, None, 20), 20), ((0, -5, 500, None), None),
    ((400,), 400)])
def test_only_good_measurements_are_averaged(m, samples, average):
    m.distance.set_stream(True)
    m.window(*samples)
    assert m.streams == [{"cm": average}]


def test_settings_are_used(m):
    m.distance.set_settings({**DEFAULTS, "warnCm": 100, "absentAfterN": 1})
    m.window(90)
    m.window(110)
    assert [s["present"] for s in m.states] == [True, False]


def test_switched_off_it_sees_nobody(m):
    m.window(25)
    m.distance.set_active(False)
    m.window(25)
    assert m.states[-1] == {"active": False, "present": False} and len(m.states) == 2
    m.distance.set_active(True)
    m.window(25)
    assert m.states[-1] == {"active": True, "present": True}


def test_live_data_end_without_a_renewal(m):
    m.distance.set_stream(True)
    for _ in range(STREAM_TIMEOUT_S + 5):
        m.window(25)
    assert len(m.streams) == STREAM_TIMEOUT_S - 1
