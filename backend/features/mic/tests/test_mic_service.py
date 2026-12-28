"""Rules of the microphone: who has it and when the assistant listens."""

import io
import subprocess
import wave

import pytest

from features.data import defaults
from features.mic import driver
from features.mic.constants import DEFAULTS, SAMPLE_RATE
from features.mic.fake_driver import FakeMic, tone
from features.mic.service import Mic


class Device(FakeMic):
    """Remembers what it was asked to do."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def apply_satellite(self, *values):
        self.calls.append(("satellite", *values))

    def set_gain(self, device, percent):
        self.calls.append(("gain", device, percent))


class Setup:
    def __init__(self):
        self.device, self.states = Device(), []
        self.mic = Mic(self.device, self.states.append)
        self.mic.start()


@pytest.fixture
def m():
    return Setup()


def test_the_defaults_are_the_same_as_in_data():
    assert DEFAULTS == defaults.values("mic")


def test_the_assistant_listens_from_the_start(m):
    assert m.device.listening and m.states == [{"active": True}]


def test_switching(m):
    m.mic.set_active(False)
    assert not m.device.listening
    m.mic.set_active(True)
    assert m.states == [{"active": True}, {"active": False}, {"active": True}]


def test_an_assistant_that_does_not_start_is_reported_as_it_is(m, monkeypatch):
    m.mic.set_active(False)
    monkeypatch.setattr(m.device, "set_listening", lambda _active: None)
    m.mic.set_active(True)
    assert m.states[-1] == {"active": False}


def test_only_what_changed_is_set(m):
    m.mic.set_settings(DEFAULTS)
    assert m.device.calls == [("gain", "default", 80),
                              ("satellite", "default", "Smart Mirror", "ok_nabu")]
    m.device.calls.clear()
    m.mic.set_settings(DEFAULTS)
    assert m.device.calls == []
    m.mic.set_settings({**DEFAULTS, "inputGain": 50})
    assert m.device.calls == [("gain", "default", 50)]


def test_the_assistant_does_not_listen_during_a_recording(m):
    assert m.mic.begin_recording()
    assert not m.device.listening
    assert m.mic.begin_recording() is False
    m.mic.end_recording()
    assert m.device.listening and m.states == [{"active": True}]
    assert m.mic.begin_recording()


def test_an_assistant_switched_off_during_a_recording_stays_off(m):
    m.mic.begin_recording()
    m.mic.set_active(False)
    m.mic.end_recording()
    assert not m.device.listening and m.states[-1] == {"active": False}


def test_an_assistant_switched_on_during_a_recording_waits_for_its_end(m):
    m.mic.set_active(False)
    m.mic.begin_recording()
    m.mic.set_active(True)
    assert not m.device.listening
    m.mic.end_recording()
    assert m.device.listening and m.states[-1] == {"active": True}


# --------------------------------------------------------------------------- #
# the devices
# --------------------------------------------------------------------------- #
def test_the_pretend_recording_can_be_played():
    with wave.open(io.BytesIO(tone(2))) as wav:
        assert (wav.getframerate(), wav.getnframes()) == (SAMPLE_RATE, 2 * SAMPLE_RATE)


def test_the_real_recording_leaves_no_file(monkeypatch):
    paths = []

    def arecord(command, **_):
        paths.append(command[-1])
        with open(command[-1], "wb") as f:
            f.write(b"RIFF")
        return subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr(driver.subprocess, "run", arecord)
    assert driver.record("default", 5) == b"RIFF"
    with pytest.raises(FileNotFoundError):
        open(paths[0], "rb")


def test_a_failed_recording_says_why(monkeypatch):
    monkeypatch.setattr(driver.subprocess, "run", lambda c, **_:
                        subprocess.CompletedProcess(c, 1, "", "Device or resource busy"))
    with pytest.raises(OSError, match="busy"):
        driver.record("default", 5)


def test_the_pretend_microphone_has_the_same_functions():
    for name in driver.__all__:
        assert hasattr(FakeMic(), name)


@pytest.mark.parametrize("name,refused", [
    ("Zrcadlo v koupelně", False), ("plughw:CARD=ET201,DEV=0", False),
    ("x|e;id #", True), ("it's", True), ('a"b', True), ("a\nb", True), ("$(id)", True),
    ("`id`", True), ("a\\b", True), ("a&b", True), ("%h", True), ("", True)])
def test_the_script_running_as_root_refuses_special_characters(tmp_path, name, refused):
    """Run without its first check, everything after ours is replaced."""
    with open(driver.APPLY_SCRIPT, encoding="utf-8") as f:
        script = f.read()
    start, end = script.index("for value in"), script.index("HERE=")
    result = subprocess.run(
        ["bash", "-c", 'set -euo pipefail\nDEVICE="$1"; SATELLITE_NAME="$2"; WAKE_WORD="$3"\n'
         + script[start:end] + "echo accepted", "test", "default", name, "ok_nabu"],
        capture_output=True, text=True)
    assert (result.stdout.strip() == "accepted") is not refused
    assert (result.returncode != 0) is refused
