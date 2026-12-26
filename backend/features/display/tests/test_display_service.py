"""Rules of `display`, with a pretend monitor and a clock moved by hand."""

import pytest

from features.display.constants import (
    POWER_ON, POWER_STANDBY, VCP_BLUE_GAIN, VCP_BRIGHTNESS, VCP_COLOR_PRESET,
    VCP_CONTRAST, VCP_DISPLAY_MODE, VCP_POWER,
)
from features.display.fake_driver import FakeDriver
from features.display.service import Display

SETTINGS = {"profileId": 1, "brightnessDay": 80, "offDelayS": 30}


class Clock:
    """Stands for call_soon and call_later of Bus."""

    def __init__(self):
        self.now = 0
        self.timers = []
        self.soon = []

    def call_soon(self, function):
        self.soon.append(function)

    def run_soon(self):
        while self.soon:
            self.soon.pop(0)()

    def call_later(self, seconds, function):
        timer = [self.now + seconds, function]
        self.timers.append(timer)
        clock = self

        class Handle:
            def cancel(self):
                if timer in clock.timers:
                    clock.timers.remove(timer)
        return Handle()

    def move(self, seconds):
        self.now += seconds
        for timer in [t for t in self.timers if t[0] <= self.now]:
            self.timers.remove(timer)
            timer[1]()


class Monitor(FakeDriver):
    """Remembers what it was asked to do, and can refuse."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.broken = False

    def ddcutil_setvcp(self, feature, value):
        self.calls.append((feature, value))
        return False if self.broken else super().ddcutil_setvcp(feature, value)


class Setup:
    def __init__(self):
        self.clock, self.monitor, self.states = Clock(), Monitor(), []
        self.display = Display(self.monitor, self.states.append,
                               self.clock.call_soon, self.clock.call_later)
        self.display.start()
        self.display.set_settings(SETTINGS)

    @property
    def is_on(self):
        assert self.states[-1]["active"] == (
            self.monitor.values[VCP_POWER] == int(POWER_ON, 16))
        return self.states[-1]["active"]


@pytest.fixture
def m():
    return Setup()


# --------------------------------------------------------------------------- #
# somebody comes and leaves
# --------------------------------------------------------------------------- #
def test_the_monitor_is_really_switched_off_at_the_start(m):
    assert m.states == [{"active": False}]
    assert m.monitor.calls == [(VCP_POWER, POWER_STANDBY)]


def test_somebody_switches_it_on_and_it_reports_real_values(m):
    m.display.set_present(True)
    assert m.is_on
    assert m.states[-1] == {"active": True, "brightness": 80, "contrast": 70,
                            "red": 100, "green": 100, "blue": 100}


def test_it_switches_off_some_time_after_leaving(m):
    m.display.set_present(True)
    m.display.set_present(False)
    m.clock.move(29)
    assert m.is_on
    m.clock.move(1)
    assert m.states[-1] == {"active": False}


def test_coming_back_in_time_cancels_the_countdown(m):
    m.display.set_present(True)
    before = len(m.states)
    m.display.set_present(False)
    m.clock.move(20)
    m.display.set_present(True)
    m.clock.move(1000)
    assert m.is_on and len(m.states) == before


def test_the_same_presence_again_does_not_prolong_the_countdown(m):
    m.display.set_present(True)
    m.display.set_present(False)
    m.clock.move(20)
    m.display.set_present(False)
    m.clock.move(10)
    assert not m.is_on


def test_settings_of_the_next_profile_do_not_change_a_running_countdown(m):
    m.display.set_present(True)
    m.display.set_present(False)
    m.display.set_settings({**SETTINGS, "offDelayS": 300})
    m.clock.move(30)
    assert not m.is_on


def test_nobody_at_the_start_changes_nothing(m):
    m.display.set_present(False)
    assert len(m.states) == 1 and m.clock.timers == []


# --------------------------------------------------------------------------- #
# switched by hand
# --------------------------------------------------------------------------- #
def test_woken_with_nobody_there_it_switches_off_again(m):
    m.display.set_active(True)
    assert m.is_on
    m.clock.move(30)
    assert not m.is_on


def test_woken_and_then_somebody_comes(m):
    m.display.set_active(True)
    m.display.set_present(True)
    m.clock.move(1000)
    assert m.is_on


def test_put_to_sleep_with_somebody_there_it_stays_off_until_they_return(m):
    m.display.set_present(True)
    m.display.set_active(False)
    assert not m.is_on
    m.display.set_present(True)          # still the same person
    assert not m.is_on
    m.display.set_present(False)
    m.display.set_present(True)
    assert m.is_on


def test_waking_somebody_who_is_there_starts_no_countdown(m):
    m.display.set_present(True)
    m.display.set_active(False)
    m.display.set_active(True)
    m.clock.move(1000)
    assert m.is_on


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def test_changed_settings_are_used_and_reported(m):
    m.display.set_present(True)
    m.display.set_settings({**SETTINGS, "brightnessDay": 60})
    m.clock.run_soon()
    assert m.states[-1]["brightness"] == 60


def test_settings_that_change_nothing_are_not_reported(m):
    m.display.set_present(True)
    before = len(m.states), len(m.monitor.calls)
    m.display.set_settings({**SETTINGS, "profileId": 2, "offDelayS": 90})
    m.clock.run_soon()
    assert (len(m.states), len(m.monitor.calls)) == before


def test_settings_for_a_switched_off_monitor_wait(m):
    m.display.set_settings({**SETTINGS, "brightnessDay": 15})
    m.clock.run_soon()
    assert len(m.monitor.calls) == 1 and len(m.states) == 1
    m.display.set_present(True)
    assert m.states[-1]["brightness"] == 15


def test_of_many_settings_at_once_only_the_last_one_is_used(m):
    m.display.set_present(True)
    m.monitor.calls.clear()
    for value in range(20, 60):
        m.display.set_settings({**SETTINGS, "brightnessDay": value})
    m.clock.run_soon()
    assert m.monitor.calls == [(VCP_BRIGHTNESS, "59")]


def test_a_missing_setting_leaves_the_monitor_alone(m):
    m.display.set_present(True)
    m.display.set_settings({**SETTINGS, "contrast": 40})
    m.clock.run_soon()
    m.monitor.calls.clear()
    m.display.set_settings({**SETTINGS, "brightnessDay": 10})
    m.clock.run_soon()
    assert VCP_CONTRAST not in [code for code, _ in m.monitor.calls]
    assert m.states[-1]["contrast"] == 40


def test_modes_come_first_because_they_change_the_rest(m):
    m.display.set_settings({**SETTINGS, "blue": 50, "preset": "user1", "mode": "movie"})
    m.monitor.calls.clear()
    m.display.set_present(True)
    assert m.monitor.calls == [
        (VCP_POWER, POWER_ON), (VCP_DISPLAY_MODE, "0x00"),   # switching on
        (VCP_DISPLAY_MODE, "0x03"), (VCP_COLOR_PRESET, "0x0B"),
        (VCP_BLUE_GAIN, "50"), (VCP_BRIGHTNESS, "80")]


def test_an_unknown_preset_is_skipped(m):
    m.display.set_settings({**SETTINGS, "preset": "purple"})
    m.display.set_present(True)
    assert VCP_COLOR_PRESET not in m.monitor.values and m.is_on


def test_without_settings_it_uses_the_default_delay():
    m = Setup.__new__(Setup)
    m.clock, m.monitor, m.states = Clock(), Monitor(), []
    m.display = Display(m.monitor, m.states.append, m.clock.call_soon, m.clock.call_later)
    m.display.set_active(True)
    m.clock.move(30)
    assert not m.is_on


# --------------------------------------------------------------------------- #
# the monitor does not listen
# --------------------------------------------------------------------------- #
def test_a_monitor_that_refuses_is_reported_as_it_really_is(m):
    m.monitor.broken = True
    m.display.set_present(True)
    assert m.states[-1] == {"active": False}
    m.monitor.broken = False
    m.display.set_active(True)
    assert m.is_on


def test_a_value_that_cannot_be_read_is_left_out(m):
    del m.monitor.values[VCP_CONTRAST]
    m.display.set_present(True)
    assert "contrast" not in m.states[-1] and m.states[-1]["brightness"] == 80
