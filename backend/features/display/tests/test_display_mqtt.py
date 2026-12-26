"""Messages of `display`, compared with the workflows."""

import pytest

from features.display.fake_driver import FakeDriver
from features.display.mqtt import DisplayMqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

SETTINGS = {"profileId": 1, "brightnessDay": 80, "offDelayS": 30}


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def display(broker, monkeypatch):
    """Not started. Its time runs 100 times faster."""
    bus = Bus("display", connection=broker.connection)
    call_later = bus.call_later
    monkeypatch.setattr(bus, "call_later", lambda s, f: call_later(s / 100, f))
    feature = DisplayMqtt(bus, FakeDriver())
    yield feature
    bus.stop()


@pytest.fixture
def running(display, broker):
    display.start()
    broker.publish(topics.config("display"), SETTINGS)
    broker.settle()
    return display


@pytest.fixture
def switched_on(running, broker):
    broker.publish(topics.state("presence"), {"present": True})
    broker.settle()
    return running


def test_workflow_boot(display, broker):
    replay(broker, "boot", feature="display", start=display.start)


@pytest.mark.parametrize("workflow,variant", [
    ("arrive", "known person"), ("arrive", "unknown person"),
    ("arrive", "only one sensor sees somebody"),
    ("wake", "wake"), ("wake", "wake and nobody comes")])
def test_workflow_with_the_monitor_off(running, broker, workflow, variant):
    if variant == "wake":      # the workflow ends before the countdown does
        running.bus.call_later = lambda *_: None
    replay(broker, workflow, variant, feature="display")


@pytest.mark.parametrize("workflow,variant", [
    ("leave", "left"), ("leave", "comes right back"), ("wake", "sleep"),
    ("gesture", "recognized"), ("save", "per profile"),
    ("save", "the profile is not at the mirror")])
def test_workflow_with_the_monitor_on(switched_on, broker, workflow, variant):
    replay(broker, workflow, variant, feature="display")


def test_a_wrong_command_is_refused(running, broker):
    broker.publish(topics.command("display", "active"), {"requestId": "a1", "active": "on"})
    broker.settle()
    assert broker.payloads(topics.result("display", "active")) == [
        {"requestId": "a1", "status": "error", "error": "invalidInput"}]


def test_after_a_restart_of_the_broker_the_monitor_stays_on(switched_on, broker):
    broker.shut_down()
    broker.start_again()
    broker.publish(topics.state("presence"), {"present": True})
    broker.settle()
    assert broker.payloads(topics.state("display"))[-1]["active"] is True
