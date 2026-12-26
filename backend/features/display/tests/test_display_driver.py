"""driver.py: reading the answers of ddcutil."""

import subprocess

import pytest

from features.display import driver
from features.display.fake_driver import FakeDriver


@pytest.fixture
def ddcutil(monkeypatch):
    """`ddcutil(output, code)` - what the program answers. Returns its calls."""
    calls = []

    def answer(output="", code=0, error=None):
        def run(command, **_):
            calls.append(command)
            if error:
                raise error
            return subprocess.CompletedProcess(command, code, output, "")
        monkeypatch.setattr(driver.subprocess, "run", run)
        return calls
    return answer


@pytest.mark.parametrize("output,value", [
    ("VCP code 0x10 (Brightness                    ): current value =    80, max value =   100", 80),
    ("VCP code 0xd6 (Power mode                    ): DPM: On, DPMS: Off (sl=0x01)", 1),
    ("nonsense", None),
])
def test_reading_a_value(ddcutil, output, value):
    ddcutil(output)
    assert driver.ddcutil_getvcp("10") == value


def test_writing_a_value(ddcutil):
    calls = ddcutil()
    assert driver.ddcutil_setvcp("10", "60") is True
    assert calls == [["ddcutil", "--noverify", "setvcp", "10", "60"]]


@pytest.mark.parametrize("problem", [
    {"code": 1}, {"error": FileNotFoundError()},
    {"error": subprocess.TimeoutExpired("ddcutil", 10)}])
def test_a_monitor_that_does_not_answer_is_not_a_crash(ddcutil, problem):
    ddcutil(**problem)
    assert driver.ddcutil_setvcp("10", "60") is False
    assert driver.ddcutil_getvcp("10") is None
    driver.init_monitor()


def test_the_pretend_monitor_has_the_same_functions():
    for name in ("init_monitor", "ddcutil_setvcp", "ddcutil_getvcp", "POWER_ON_WAIT_S"):
        assert hasattr(driver, name) and hasattr(FakeDriver(), name)
