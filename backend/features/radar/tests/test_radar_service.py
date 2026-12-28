"""Rules of the radar with a clock moved by hand."""

import pytest

from features.data import defaults
from features.radar import service
from features.radar.constants import (
    ABSENCE_TIMEOUT_S, BACKGROUND_TIME_S, DEFAULTS, STREAM_TIMEOUT_S,
)

PERSON = [(0, 1000, 5)]


class Setup:
    def __init__(self):
        self.now, self.states, self.streams, self.saved = 100.0, [], [], []
        self.radar = service.RadarService(
            self.states.append, self.streams.append, self.saved.append)

    def frames(self, targets, count=3, every=0.1):
        for _ in range(count):
            self.now += every
            self.radar.take(targets)


@pytest.fixture
def m(monkeypatch):
    setup = Setup()
    monkeypatch.setattr(service, "_now", lambda: setup.now)
    return setup


def test_the_defaults_are_the_same_as_in_data():
    assert DEFAULTS == defaults.values("radar")


def test_state_is_sent_only_when_it_changes(m):
    m.radar.report()
    m.frames(PERSON, 20)
    assert m.states == [{"active": True, "present": False}, {"active": True, "present": True}]
    m.frames([], 10)
    m.now += ABSENCE_TIMEOUT_S
    m.frames([], 10)
    assert m.states[2:] == [{"active": True, "present": False}]


def test_new_settings_are_used(m):
    m.radar.set_settings({**DEFAULTS, "zone": {"x": 400, "y": 500}})
    m.frames(PERSON)
    assert m.states == []
    m.radar.set_settings(DEFAULTS)
    m.frames(PERSON)
    assert m.states[-1]["present"] is True


def test_switched_off_it_sees_nobody(m):
    m.frames(PERSON)
    m.radar.set_active(False)
    assert m.states[-1] == {"active": False, "present": False}
    m.frames(PERSON, 10)
    assert m.states[-1] == {"active": False, "present": False}
    m.radar.set_active(True)
    assert m.states[-1] == {"active": True, "present": False}
    m.frames(PERSON)
    assert m.states[-1] == {"active": True, "present": True}


def test_live_data_end_without_a_renewal(m):
    m.frames(PERSON, 5)
    assert m.streams == []
    m.radar.set_stream(True)
    m.frames(PERSON, 1)
    assert m.streams == [{"targets": [[0, 1000, 5]]}]
    m.now += STREAM_TIMEOUT_S - 1
    m.radar.set_stream(True)
    m.now += STREAM_TIMEOUT_S - 1
    m.frames(PERSON, 1)
    assert len(m.streams) == 2
    m.now += 1
    m.frames(PERSON, 5)
    assert len(m.streams) == 2


def test_live_data_can_be_stopped_and_are_not_too_fast(m):
    m.radar.set_stream(True)
    m.frames(PERSON, 100, every=0.01)
    assert 5 <= len(m.streams) <= 11
    m.radar.set_stream(False)
    m.streams.clear()
    m.frames(PERSON, 5)
    assert m.streams == []


# --------------------------------------------------------------------------- #
# calibration
# --------------------------------------------------------------------------- #
def shown_x(m, raw_x):
    """Where a person is shown with the last settings."""
    radar = service.RadarService(m.states.append, m.streams.append, m.saved.append)
    radar.set_settings(m.settings)
    radar.take([(raw_x, 1000, 0)])
    return radar._targets[0][0]


def apply(m, action, raw_x):
    m.settings = getattr(m, "settings", dict(DEFAULTS))
    m.radar.set_active(True)
    m.radar.set_settings(m.settings)
    m.frames([(raw_x, 1000, 0)])
    assert m.radar.calibrate(action)
    if m.saved:
        m.settings = {**m.settings, **m.saved.pop()}


def test_after_calibrating_the_center_a_person_there_is_at_zero(m):
    apply(m, "center", 120)
    assert m.settings["xOffset"] == 120 and shown_x(m, 120) == 0
    apply(m, "center", 90)      # a second time it is only corrected
    assert m.settings["xOffset"] == 90 and shown_x(m, 90) == 0


def test_the_axis_is_swapped_when_somebody_on_the_right_appears_on_the_left(m):
    apply(m, "center", 120)
    apply(m, "axis", -200)
    assert m.settings["invertX"] is True
    assert shown_x(m, 120) == 0 and shown_x(m, -200) == 320
    apply(m, "axis", -200)      # now it is right, so nothing changes
    assert m.settings["invertX"] is True and m.saved == []


def test_the_center_is_exact_even_after_a_small_move(m):
    """The smoothed position stays behind by up to the deadband, and must hide
    neither the measured one nor the correction."""
    m.frames([(0, 1000, 0)], 10)
    m.frames([(130, 1000, 0)], 30)
    assert abs(m.radar._targets[0][0] - 130) > 30
    m.radar.calibrate("center")
    assert m.saved == [{"xOffset": 130}]
    m.radar.set_settings({**DEFAULTS, **m.saved[0]})
    m.frames([(130, 1000, 0)], 1)
    assert m.radar._targets[0][0] == 0


def test_noise_is_averaged_out(m):
    for x in (100, 140) * 5:
        m.frames([(x, 1000, 0)], 1)
    m.radar.calibrate("center")
    assert m.saved == [{"xOffset": 120}]


def test_a_calibration_is_not_used_until_it_comes_back(m):
    m.frames([(120, 1000, 0)])
    m.radar.calibrate("center")
    assert m.saved == [{"xOffset": 120}]
    m.radar.set_stream(True)
    m.frames([(120, 1000, 0)], 1)
    assert m.streams[-1]["targets"][0][0] == 120


@pytest.mark.parametrize("action", ["center", "axis"])
def test_nobody_to_calibrate_with(m, action):
    assert m.radar.calibrate(action) is False and m.saved == []


def test_ghosts_of_an_empty_room_are_learned(m):
    ghost = [(300, 1200, 0)]
    m.radar.calibrate("background")
    m.frames(ghost, 5, every=1)
    assert m.saved == []
    m.now += BACKGROUND_TIME_S
    m.frames(ghost, 1)
    assert m.saved == [{"exclusions": [[300, 1200]]}]
    m.radar.set_settings({**DEFAULTS, **m.saved[0]})
    m.radar.set_active(True)
    m.frames(ghost, 10)
    assert m.states[-1]["present"] is False


def test_an_empty_room_without_ghosts_forgets_the_old_ones(m):
    m.radar.calibrate("background")
    m.now += BACKGROUND_TIME_S
    m.frames([], 1)
    assert m.saved == [{"exclusions": []}]
