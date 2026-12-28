"""Whether somebody is at the mirror: the decision and the messages."""

import itertools

import pytest

from features.presence.combiner import PresenceCombiner
from features.presence.mqtt import PresenceMqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay


@pytest.mark.parametrize("radar,distance", list(itertools.product(
    itertools.product([True, False], repeat=3), repeat=2)))
def test_only_two_working_sensors_that_agree_mean_somebody(radar, distance):
    combiner = PresenceCombiner()
    for sensor, (online, active, present) in (("radar", radar), ("distance", distance)):
        combiner.set_online(sensor, online)
        combiner.set_state(sensor, active, present)
    assert combiner.is_present is (all(radar) and all(distance))


def test_a_sensor_that_said_nothing_counts_as_nobody():
    combiner = PresenceCombiner()
    combiner.set_online("radar", True)
    combiner.set_state("radar", True, True)
    assert not combiner.is_present


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def presence(broker):
    bus = Bus("presence", connection=broker.connection)
    yield PresenceMqtt(bus)
    bus.stop()


@pytest.fixture
def running(presence, broker):
    for sensor in ("radar", "distance"):
        broker.publish(topics.online(sensor), {"online": True})
        broker.publish(topics.state(sensor), {"active": True, "present": False})
    presence.start()
    broker.settle()
    return presence


@pytest.fixture
def somebody(running, broker):
    for sensor in ("radar", "distance"):
        broker.publish(topics.state(sensor), {"active": True, "present": True})
    broker.settle()


def test_workflow_boot(presence, broker):
    replay(broker, "boot", feature="presence", start=presence.start)


@pytest.mark.parametrize("variant", [
    "known person", "unknown person", "only one sensor sees somebody"])
def test_workflow_arrive(running, broker, variant):
    replay(broker, "arrive", variant, feature="presence")


@pytest.mark.parametrize("workflow,variant", [
    ("leave", "left"), ("leave", "comes right back"), ("sensor", "")])
def test_workflow_with_somebody_there(somebody, broker, workflow, variant):
    replay(broker, workflow, variant, feature="presence")


def test_a_restarted_presence_knows_who_is_there(presence, broker):
    for sensor in ("radar", "distance"):
        broker.publish(topics.state(sensor), {"active": True, "present": True})
        broker.publish(topics.online(sensor), {"online": True})
    presence.start()
    broker.settle()
    assert broker.payloads(topics.state("presence")) == [{"present": False}, {"present": True}]


def test_after_a_restart_of_the_broker_nobody_is_there_until_the_sensors_say_so(
        somebody, broker):
    broker.shut_down()
    broker.start_again()
    broker.publish(topics.online("radar"), {"online": False})
    broker.settle()
    assert broker.payloads(topics.state("presence"))[-1] == {"present": False}
