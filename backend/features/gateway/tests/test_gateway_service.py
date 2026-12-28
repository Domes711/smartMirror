"""What the gateway remembers and who gets it."""

import pytest

from features.gateway import service
from features.gateway.constants import MAX_WAITING_MESSAGES
from shared import topics

STATE = topics.state("display")


@pytest.fixture
def live():
    return service.Live()


def read(app):
    return [app.get_nowait() for _ in range(app.qsize())]


def test_an_app_gets_everything_known_and_then_the_changes(live):
    live.take(STATE, {"active": False})
    live.take(STATE, {"active": True})
    app = live.open()
    live.take(STATE, {"active": False})
    assert read(app) == [
        ("snapshot", {STATE: {"active": True}}),
        ("message", {"topic": STATE, "payload": {"active": False}})]


def test_events_are_passed_on_but_not_remembered(live):
    app = live.open()
    live.take(topics.event("data", "changed"), {"what": "ai"})
    assert len(read(app)) == 2
    assert read(live.open()) == [("snapshot", {})]


def test_when_the_broker_disappears_nothing_is_known(live):
    live.take(topics.online("data"), {"online": True})
    app = live.open()
    read(app)
    assert live.is_online("data")
    live.forget()
    assert not live.is_online("data")
    assert read(app) == [("snapshot", {})]


def test_a_slow_app_is_disconnected_and_the_others_are_not(live):
    slow, fast = live.open(), live.open()
    for n in range(MAX_WAITING_MESSAGES):
        live.take(STATE, {"n": n})
        read(fast)
    assert read(slow)[-1] == (None, None)
    live.take(STATE, {"n": -1})
    assert len(read(fast)) == 1 and read(slow) == []


@pytest.mark.parametrize("message,expected", [
    (None, False), ({"online": False}, False), ({"online": "yes"}, False),
    ({"online": True}, True)])
def test_online(live, message, expected):
    if message:
        live.take(topics.online("data"), message)
    assert live.is_online("data") is expected


@pytest.mark.parametrize("command,payload,seconds", [
    (("data", "config-save"), {}, 15), (("mic", "record"), {"seconds": 5}, 15),
    (("mic", "record"), {"seconds": 30}, 40), (("mic", "record"), {"seconds": 1e9}, 70),
    (("mic", "record"), {"seconds": "x"}, 15)])
def test_a_recording_is_given_more_time(command, payload, seconds):
    assert service.timeout_of(*command, payload) == seconds


def test_only_listed_commands_are_allowed():
    assert service.is_allowed("data", "config-save")
    assert not service.is_allowed("data", "catalog-save")
    assert not service.is_allowed("scenes", "config-save")


def test_pretend_devices_can_be_controlled_only_during_development(monkeypatch):
    monkeypatch.delenv("MIRROR_FAKE_HARDWARE", raising=False)
    assert not service.is_allowed("radar", "pretend")
    monkeypatch.setenv("MIRROR_FAKE_HARDWARE", "1")
    assert service.is_allowed("radar", "pretend")
    assert not service.is_allowed("display", "pretend")
