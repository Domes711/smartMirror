"""Messages of the microphone, compared with the workflows."""

import base64

import pytest

from features.mic.fake_driver import FakeMic
from features.mic.mqtt import MicMqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

RECORD, RECORDED = topics.command("mic", "record"), topics.result("mic", "record")


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def mic(broker, monkeypatch):
    monkeypatch.setattr("features.mic.fake_driver.time.sleep", lambda _s: None)
    bus = Bus("mic", connection=broker.connection)
    yield MicMqtt(bus, FakeMic())
    bus.stop()


@pytest.fixture
def running(mic, broker):
    mic.start()
    broker.settle()
    return mic


def test_workflow_boot(mic, broker):
    replay(broker, "boot", feature="mic", start=mic.start)


def test_workflow_switching(running, broker):
    replay(broker, "mic", "switch on and off", feature="mic")


def test_workflow_recording(running, broker):
    replay(broker, "mic", "test recording", feature="mic")
    assert base64.b64decode(broker.payloads(RECORDED)[0]["data"]).startswith(b"RIFF")
    assert running.mic._driver.listening


@pytest.mark.parametrize("seconds", [None, 0, -1, 31, "5", True, float("inf")])
def test_a_wrong_length_is_refused(running, broker, seconds):
    broker.publish(RECORD, {"requestId": "a1", "seconds": seconds})
    broker.settle()
    assert broker.payloads(RECORDED) in ([{
        "requestId": "a1", "status": "error", "error": "invalidInput"}],)


@pytest.mark.parametrize("error", [OSError("busy"), RuntimeError()])
def test_after_a_failed_recording_the_assistant_listens_again(
        running, broker, monkeypatch, error):
    def fail(*_):
        assert not running.mic._driver.listening
        raise error
    monkeypatch.setattr(running.mic._driver, "record", fail)
    broker.publish(RECORD, {"requestId": "a1", "seconds": 5})
    broker.settle()
    assert broker.payloads(RECORDED) == [
        {"requestId": "a1", "status": "error", "error": "failed"}]
    assert running.mic._driver.listening
