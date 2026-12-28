"""The speaker: volume, messages, and finding the volume of a card."""

import subprocess

import pytest

from features.data import defaults
from features.speaker import driver
from features.speaker.constants import DEFAULTS
from features.speaker.fake_driver import FakeSpeaker
from features.speaker.mqtt import SpeakerMqtt
from shared import topics, volume
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def speaker(broker):
    bus = Bus("speaker", connection=broker.connection)
    yield SpeakerMqtt(bus, FakeSpeaker())
    bus.stop()


def test_the_defaults_are_the_same_as_in_data():
    assert DEFAULTS == defaults.values("speaker")


def test_workflow_boot(speaker, broker):
    replay(broker, "boot", feature="speaker", start=speaker.start)


def test_the_volume_is_set_and_the_real_one_reported(speaker, broker):
    speaker.start()
    broker.publish(topics.config("speaker"), {"device": "default", "volume": 35})
    broker.settle()
    assert broker.payloads(topics.state("speaker"))[-1] == {"active": True, "volume": 35}


def test_a_speaker_without_a_volume_does_not_work(speaker, broker):
    speaker.speaker._driver.volume = None
    speaker.start()
    broker.settle()
    assert broker.payloads(topics.state("speaker")) == [{"active": False}]


# --------------------------------------------------------------------------- #
# amixer
# --------------------------------------------------------------------------- #
@pytest.fixture
def amixer(monkeypatch):
    calls = []

    def run(command, **_):
        calls.append(command)
        output = {
            "scontrols": "Simple mixer control 'Mic',0\nSimple mixer control 'PCM',0\n",
            "sget": "  Front Left: Playback 89 [60%] [-20.00dB] [on]\n",
        }.get(command[3], "")
        return subprocess.CompletedProcess(command, 0, output, "")
    monkeypatch.setattr(volume.subprocess, "run", run)
    return calls


@pytest.mark.parametrize("device,mixer", [
    ("plughw:CARD=ET201,DEV=0", "hw:CARD=ET201"), ("default", "default")])
def test_the_mixer_of_a_device(device, mixer):
    assert volume.mixer_of(device) == mixer


def test_the_volume_the_card_has_is_used(amixer):
    driver.set_volume("plughw:CARD=X,DEV=0", 35)
    assert amixer[-1] == ["amixer", "-D", "hw:CARD=X", "sset", "PCM", "35%"]
    assert driver.get_volume("default") == 60


@pytest.mark.parametrize("problem", [
    lambda c, **_: subprocess.CompletedProcess(c, 1, "", "Invalid CTL"),
    lambda c, **_: (_ for _ in ()).throw(FileNotFoundError())])
def test_a_card_that_does_not_answer_is_not_a_crash(monkeypatch, problem):
    monkeypatch.setattr(volume.subprocess, "run", problem)
    driver.set_volume("default", 35)
    assert driver.get_volume("default") is None
