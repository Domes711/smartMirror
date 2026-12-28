"""Messages of the radar, compared with the workflows."""

import pytest

from features.radar.constants import DEFAULTS
from features.radar.fake_driver import FakeRadar
from features.radar.mqtt import RadarMqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

PERSON = [(120, 900, 0)]


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def radar(broker, monkeypatch):
    monkeypatch.setenv("MIRROR_FAKE_HARDWARE", "1")
    monkeypatch.setattr("features.radar.fake_driver.FRAME_INTERVAL_S", 0)
    bus = Bus("radar", connection=broker.connection)
    feature = RadarMqtt(bus, FakeRadar())
    yield feature
    bus.stop()


@pytest.fixture
def running(radar, broker):
    radar.start()
    broker.settle()
    return radar


def see(radar, targets):
    radar._sensor.targets = targets
    for _ in range(3):
        radar.read_once()


def test_workflow_boot(radar, broker):
    replay(broker, "boot", feature="radar", start=radar.start)


def test_workflow_arrive(running, broker):
    replay(broker, "arrive", "only one sensor sees somebody", feature="radar",
           start=lambda: see(running, PERSON))


def test_workflow_a_late_start(radar, broker):
    # That the state is sent too belongs to the workflow `boot`.
    replay(broker, "late", feature="radar", start=radar.start,
           ignore=(topics.state("radar"),))


def test_workflow_calibration(running, broker):
    see(running, PERSON)
    broker.settle()
    replay(broker, "radarcal", feature="radar")
    assert broker.payloads(topics.command("data", "config-save"))[0]["values"] == {"xOffset": 120}
    assert running.radar._settings["xOffset"] == 120


def test_workflow_switching_off(running, broker):
    replay(broker, "sensoff", "radar", feature="radar")


def test_live_data(running, broker):
    broker.publish(topics.command("radar", "stream"), {"active": True})
    broker.settle()
    see(running, PERSON)
    broker.settle()
    [first, *_] = broker.payloads(topics.stream("radar"))
    assert first == {"targets": [[120, 900, 0]]}


@pytest.mark.parametrize("command,payload,error", [
    ("active", {}, "invalidInput"), ("stream", {"active": "yes"}, "invalidInput"),
    ("calibrate", {"action": "dance"}, "invalidInput"),
    ("calibrate", {"action": "center"}, "notFound")])
def test_wrong_commands_are_refused(running, broker, command, payload, error):
    broker.publish(topics.command("radar", command), {"requestId": "a1", **payload})
    broker.settle()
    assert broker.payloads(topics.result("radar", command))[0]["error"] == error


def test_a_calibration_that_cannot_be_saved_changes_nothing(running, broker, monkeypatch):
    request = running.bus.request
    monkeypatch.setattr(running.bus, "request", lambda *a: request(*a, timeout=0.05))
    see(running, PERSON)
    broker.publish(topics.command("radar", "calibrate"), {"action": "center"})
    broker.settle()
    assert running.radar._settings == DEFAULTS


def test_the_pretend_radar_sees_what_it_is_told(running, broker):
    broker.publish(topics.command("radar", "pretend"), {"targets": [[1, 2, 3]]})
    broker.settle()
    assert running._sensor.read_targets() == [(1, 2, 3)]


def test_a_real_radar_cannot_be_told_anything(broker, monkeypatch):
    monkeypatch.delenv("MIRROR_FAKE_HARDWARE", raising=False)
    feature = RadarMqtt(Bus("radar", connection=broker.connection), FakeRadar())
    assert "pretend" not in feature.bus._commands
