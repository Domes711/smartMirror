"""Messages of `data`: the start, settings and profiles."""

import pytest

from features.data import defaults, mqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

CORE_STATE = topics.state("core")


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def data(service, broker, monkeypatch):
    """The running feature on a database with profiles 1 (default) and 2."""
    monkeypatch.setattr(mqtt, "START_WAIT_S", 0.05)
    bus = Bus("data", connection=broker.connection)
    feature = mqtt.DataMqtt(bus)
    yield feature
    bus.stop()
    broker.settle()


@pytest.fixture
def running(data, broker):
    data.start()
    broker.settle()
    return data


@pytest.fixture
def at_mirror(running, broker):
    """`at_mirror(2)` - core shows this profile."""
    def show(profile_id):
        broker.publish(CORE_STATE, {"mode": "user" if profile_id else "asleep",
                                    "profileId": profile_id})
        broker.settle()
        broker.sent.clear()
    return show


@pytest.fixture
def send(running, broker):
    """`send(command, payload)` - returns the result and what followed."""
    def run(name, payload):
        broker.settle()
        broker.sent.clear()
        broker.publish(topics.command("data", name), {"requestId": f"r{id(payload)}", **payload})
        broker.settle()
        result, *rest = [m for m in broker.sent if m.sender == "data"]
        assert result.topic == topics.result("data", name)
        return result.payload, rest
    return run


# --------------------------------------------------------------------------- #
# start
# --------------------------------------------------------------------------- #
def test_the_start_sends_profiles_and_settings_of_everybody(data, broker):
    data.start()
    broker.settle()
    assert broker.topics() == [
        topics.online("data"), topics.state("data", "profiles"),
        *(topics.config(device) for device in defaults.SETTINGS)]
    assert [(p["profileId"], p["name"], p["isDefault"])
            for p in broker.sent[1].payload["profiles"]] == [
        (1, "Výchozí", True), (2, "Domesek", False)]
    assert broker.payloads(topics.config("display")) == [
        {"profileId": 1, "brightnessDay": 80, "offDelayS": 30}]
    assert broker.payloads(topics.config("distance")) == [
        {"warnCm": 30, "maxRangeCm": 400, "avgWindowMs": 1000, "absentAfterN": 3}]


@pytest.mark.parametrize("profile_id,expected", [(2, 2), (None, 1), (99, 1)])
def test_the_start_knows_who_is_already_at_the_mirror(
        data, broker, profile_id, expected):
    broker.publish(CORE_STATE, {"mode": "user", "profileId": profile_id})
    data.start()
    broker.settle()
    assert [p["profileId"] for p in broker.payloads(topics.config("core"))] == [expected]


def test_after_a_restart_of_the_broker_everything_is_sent_again(running, broker):
    before = {m.topic: m.payload for m in broker.sent}
    broker.shut_down()
    broker.settle()
    broker.sent.clear()
    broker.start_again()
    broker.settle()
    assert {m.topic: m.payload for m in broker.sent} == before


# --------------------------------------------------------------------------- #
# workflows
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("workflow,variant,before", [
    ("arrive", "known person", None),
    ("arrive", "unknown person", None),
    ("leave", "left", 2),
    ("leave", "comes right back", 2),
    ("gesture", "recognized", 1),
    ("wake", "wake", None),
    ("wake", "wake and nobody comes", None),
    ("save", "per profile", 2),
    ("save", "the profile is not at the mirror", None),
    ("save", "shared", None),
    ("save", "error", 2),
    ("reset", "per profile", 2),
    ("reset", "shared", None),
    ("pupdate", "", None),
])
def test_workflow(broker, at_mirror, workflow, variant, before):
    at_mirror(before)
    replay(broker, workflow, variant, feature="data")


def test_workflow_create_a_profile(running, service, broker):
    service.profile_update(2, "Somebody else")     # the name is free
    replay(broker, "pcreate", feature="data")


def test_workflow_radar_calibration(running, broker):
    """From the side of data it is an ordinary save."""
    replay(broker, "radarcal", feature="data")
    assert broker.payloads(topics.config("radar"))[-1]["xOffset"] == 120


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def test_the_settings_follow_the_person(running, service, broker, at_mirror):
    service.config_save("display", {"brightnessDay": 60}, 2)
    at_mirror(None)
    broker.publish(CORE_STATE, {"mode": "user", "profileId": 2})
    broker.settle()
    assert broker.payloads(topics.config("display")) == [
        {"profileId": 2, "brightnessDay": 60, "offDelayS": 30}]
    assert broker.payloads(topics.config("core")) == [{"profileId": 2, "dimTimeoutS": 30}]


def test_a_change_of_the_mode_only_sends_nothing(broker, at_mirror):
    at_mirror(2)
    broker.publish(CORE_STATE, {"mode": "dimming", "profileId": 2})
    broker.settle()
    assert [m for m in broker.sent if m.sender == "data"] == []


def test_a_change_of_the_default_profile_reaches_the_person_at_the_mirror(
        broker, at_mirror, send):
    """Person 2 has no brightness of their own, so theirs changes too."""
    at_mirror(2)
    _, [settings] = send("config-save", {"device": "display", "profileId": 1,
                                         "values": {"brightnessDay": 40}})
    assert settings.payload == {"profileId": 2, "brightnessDay": 40, "offDelayS": 30}


@pytest.mark.parametrize("code,payload", [
    ("invalidInput", {}),
    ("invalidInput", {"device": "toaster", "values": {"a": 1}}),
    ("invalidInput", {"device": "radar", "values": {"unknown": 1}}),
    ("invalidInput", {"device": "display", "values": {"brightnessDay": 5}}),
    ("notFound", {"device": "display", "profileId": 99, "values": {"brightnessDay": 5}}),
])
def test_a_refused_save_sends_only_the_error(send, code, payload):
    result, rest = send("config-save", payload)
    assert (result["status"], result["error"], rest) == ("error", code, [])


# --------------------------------------------------------------------------- #
# profiles
# --------------------------------------------------------------------------- #
def test_a_new_profile_is_in_the_list(send):
    result, [state] = send("profile-create", {"name": " Eva "})
    assert {"profileId": result["profileId"], "name": "Eva", "isDefault": False}.items() \
        <= state.payload["profiles"][-1].items()


@pytest.mark.parametrize("command,payload,code", [
    ("profile-create", {}, "invalidInput"),
    ("profile-create", {"name": "Domesek"}, "nameTaken"),
    ("profile-update", {"profileId": 99, "name": "Eva"}, "notFound"),
    ("profile-update", {"profileId": 1, "name": "Domesek"}, "nameTaken"),
])
def test_a_refused_profile_does_not_change_the_list(send, command, payload, code):
    result, rest = send(command, payload)
    assert (result["error"], rest) == (code, [])
