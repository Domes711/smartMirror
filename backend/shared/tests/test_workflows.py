"""The helper that turns workflows into tests: it has to accept a feature that
does what the workflow says, and notice one that does not."""

import pytest

from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import differences, replay

CONFIG = {"zone": {"x": 1, "y": 2}, "xOffset": 5, "invertX": False,
          "enterFrames": 1, "maxRangeMm": 1, "minSpeed": 0, "alpha": 0.1,
          "deadbandMm": 1, "exclusions": []}


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def mic(broker):
    """`mic(set_active)` - a small feature with one command."""
    def create(set_active):
        bus = Bus("mic", connection=broker.connection)
        bus.on_command("active", lambda payload: set_active(bus, payload))
        bus.start()
        return bus
    return create


def play_mic(broker):
    return replay(broker, "mic", "switch on and off", feature="mic")


def test_a_correct_feature_passes(broker, mic):
    mic(lambda bus, p: bus.state({"active": p["active"]}))
    assert [m.payload for m in play_mic(broker)] == [{"active": False}]
    play_mic(broker)    # and it can be repeated


@pytest.mark.parametrize("wrong,message", [
    (lambda bus, p: None, "did not send smartmirror/mic/state"),
    (lambda bus, p: bus.command("data", "config-save", {}), "the workflow says smartmirror/mic/state"),
    (lambda bus, p: bus.state({}), "has no 'active'"),
    (lambda bus, p: bus.state({"active": False, "volume": 1}), "has an extra 'volume'"),
    (lambda bus, p: bus.state({"active": True}), "active is True, not False"),
    (lambda bus, p: [bus.state({"active": False}) for _ in range(2)], "something extra"),
])
def test_a_wrong_feature_is_noticed(broker, mic, wrong, message):
    mic(wrong)
    with pytest.raises(AssertionError, match=message):
        replay(broker, "mic", "switch on and off", feature="mic", timeout=0.2)


def test_answers_to_the_requests_of_the_feature_have_their_real_id(broker):
    """Radar makes its own requestId, the workflow only has an example."""
    received = []
    bus = Bus("radar", connection=broker.connection)
    bus.uses("data", "config-save")
    bus.on_config(received.append)
    bus.on_command("calibrate", lambda _p: received.append(bus.request(
        "data", "config-save", {"device": "radar", "values": {"xOffset": 5}})))
    bus.start()
    replay(broker, "radarcal", feature="radar")
    assert received[0] == {} and received[1]["xOffset"] == 120


def test_a_workflow_that_begins_with_a_start(broker):
    bus = Bus("mic", connection=broker.connection)
    bus.state({"active": True})
    replay(broker, "boot", feature="mic", start=bus.start)


def test_work_runs_in_its_place(broker):
    """The answer may come only after the work of the feature."""
    bus = Bus("mic", connection=broker.connection)
    order = []
    bus.on_command("record", lambda _p: order.append("command") or {
        "type": "audio/wav", "data": "x"})
    bus.start()
    replay(broker, "mic", "test recording", feature="mic",
           work={"Records for 5 seconds": lambda: order.append("work")})
    assert sorted(order) == ["command", "work"]
    with pytest.raises(AssertionError, match="no such step"):
        replay(broker, "mic", "test recording", feature="mic", work={"Sings": print})


@pytest.mark.parametrize("workflow,name", [("nothing", ""), ("mic", "nothing")])
def test_a_workflow_that_does_not_exist_is_an_error(broker, workflow, name):
    with pytest.raises(KeyError):
        replay(broker, workflow, name, feature="mic")


@pytest.mark.parametrize("change,problem", [
    ({}, None),
    ({"xOffset": 1.5}, None),                       # numbers are only examples
    ({"xOffset": "5"}, "xOffset is not a number"),
    ({"xOffset": True}, "xOffset is not a number"),
    ({"xOffset": None}, "xOffset is not a number"),
    ({"invertX": True}, "invertX is True, not False"),
    ({"zone": {"x": 1}}, "zone has no 'y'"),
    ({"zone": [1, 2]}, "zone is not an object"),
    ({"exclusions": [[1, 2]]}, "exclusions should be empty"),
])
def test_what_counts_as_a_difference(change, problem):
    found = differences(topics.config("radar"), CONFIG, {**CONFIG, **change})
    assert found == ([problem] if problem else [])


def test_a_key_shown_in_another_example_of_the_topic_is_allowed():
    topic = topics.state("display")
    full = {"active": True, "brightness": 5, "contrast": 1, "red": 1, "green": 1, "blue": 1}
    assert differences(topic, {"active": True, "brightness": 60}, full) == []


def test_settings_of_modules_can_have_any_keys():
    topic = topics.command("core", "module-load")
    example = {"moduleName": "MMM-Mail", "moduleConfig": {"host": "x"}}
    assert differences(topic, example, {"moduleName": "a", "moduleConfig": {"b": 1}}) == []
