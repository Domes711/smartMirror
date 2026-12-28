"""Rules of the microphone: who has it and when the assistant listens."""

import io
import json
import subprocess
import wave

import pytest

from features.data import defaults
from features.mic import driver
from features.mic.constants import DEFAULTS, SAMPLE_RATE
from features.mic.fake_driver import (
    FakeMic, is_silent, mac_input, record_on_mac, tone,
)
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


def test_a_silent_recording_is_noticed():
    file = io.BytesIO()
    with wave.open(file, "wb") as wav:
        wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        wav.writeframes(bytes(100))
    assert is_silent(file.getvalue()) and not is_silent(tone(1))


def test_the_microphone_of_the_mac_is_used_only_when_asked(monkeypatch):
    commands = []

    def ffmpeg(command, **_):
        commands.append(command)
        with open(command[-1], "wb") as f:
            f.write(tone(1))
        return subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr("features.mic.fake_driver.shutil.which", lambda _n: "/ffmpeg")
    monkeypatch.setattr("features.mic.fake_driver.mac_input", lambda: "Mikrofon")
    monkeypatch.setattr("features.mic.fake_driver.time.sleep", lambda _s: None)
    monkeypatch.setattr("features.mic.fake_driver.subprocess.run", ffmpeg)
    FakeMic().record("default", 1)
    assert commands == []
    assert FakeMic(use_mac=True).record("default", 1) == tone(1)
    assert commands[0][0] == "ffmpeg" and ":Mikrofon" in commands[0]


def test_a_failed_recording_on_the_mac_says_why(monkeypatch):
    monkeypatch.setattr("features.mic.fake_driver.subprocess.run", lambda c, **_:
                        subprocess.CompletedProcess(c, 1, "", "Input/output error"))
    with pytest.raises(OSError, match="Input/output"):
        record_on_mac("Mikrofon", 1)


BUILT_IN = {"_name": "Mikrofon MacBook Air", "coreaudio_device_input": 1,
            "coreaudio_device_transport": "coreaudio_device_type_builtin"}
VIRTUAL = {"_name": "BlackHole 2ch", "coreaudio_device_input": 2,
           "coreaudio_device_transport": "coreaudio_device_type_virtual"}
USB = {"_name": "USB", "coreaudio_device_input": 1,
       "coreaudio_device_transport": "coreaudio_device_type_usb"}
SPEAKERS = {"_name": "Reproduktory", "coreaudio_device_output": 2}
CHOSEN = {"coreaudio_default_audio_input_device": "spaudio_yes"}


@pytest.mark.parametrize("devices,expected", [
    ([SPEAKERS, USB, BUILT_IN | CHOSEN], "Mikrofon MacBook Air"),
    ([BUILT_IN, USB | CHOSEN], "USB"),
    ([VIRTUAL | CHOSEN, USB, BUILT_IN], "Mikrofon MacBook Air"),
    ([VIRTUAL | CHOSEN], "BlackHole 2ch"),
    ([SPEAKERS], None)])
def test_a_virtual_microphone_is_used_only_when_there_is_no_other(
        monkeypatch, devices, expected):
    output = json.dumps({"SPAudioDataType": [{"_items": devices}]})
    monkeypatch.setattr("features.mic.fake_driver.subprocess.run", lambda c, **_:
                        subprocess.CompletedProcess(c, 0, output, ""))
    assert mac_input() == expected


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
