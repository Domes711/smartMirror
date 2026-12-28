"""Messages of the distance sensor, compared with the workflows."""

import pytest

from features.distance.constants import DEFAULTS
from features.distance.fake_driver import FakeSonar
from features.distance.mqtt import SonarMqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def distance(broker, monkeypatch):
    monkeypatch.setenv("MIRROR_FAKE_HARDWARE", "1")
    monkeypatch.setattr("features.distance.fake_driver.SAMPLE_INTERVAL_S", 0)
    bus = Bus("distance", connection=broker.connection)
    feature = SonarMqtt(bus, FakeSonar())
    feature.distance.set_settings({**DEFAULTS, "avgWindowMs": 0, "absentAfterN": 1})
    yield feature
    bus.stop()


@pytest.fixture
def running(distance, broker):
    distance.start()
    broker.settle()
    return distance


def test_workflow_boot(distance, broker):
    replay(broker, "boot", feature="distance", start=distance.start)


def test_workflows_arrive_and_leave(running, broker):
    def measure(cm):
        broker.publish(topics.command("distance", "pretend"), {"cm": cm})
        broker.settle()
        running.read_once()
    replay(broker, "arrive", "known person", feature="distance", start=lambda: measure(25))
    replay(broker, "leave", "left", feature="distance", start=lambda: measure(None))


def test_workflow_switching_off(running, broker):
    replay(broker, "sensoff", "distance", feature="distance")


def test_live_data(running, broker):
    broker.publish(topics.command("distance", "stream"), {"active": True})
    broker.settle()
    running.read_once()
    broker.settle()
    assert broker.payloads(topics.stream("distance")) == [{"cm": None}]
