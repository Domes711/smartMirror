"""The table of topics. That it matches the workflows is checked by
tests/test_contract.py."""

import pytest

from shared import topics


@pytest.mark.parametrize("topic,expected", [
    (topics.online("radar"), "smartmirror/radar/online"),
    (topics.config("radar"), "smartmirror/radar/config/set"),
    (topics.state("radar"), "smartmirror/radar/state"),
    (topics.state("camera", "photos"), "smartmirror/camera/state/photos"),
    (topics.state("modules", "install/MMM-Mail"), "smartmirror/modules/state/install/MMM-Mail"),
    (topics.command("radar", "calibrate"), "smartmirror/radar/command/calibrate"),
    (topics.result("data", "config-save"), "smartmirror/data/result/config-save"),
    (topics.result("radar", "calibrate"), "smartmirror/radar/result/calibrate"),
    (topics.event("camera", "gesture"), "smartmirror/camera/event/gesture"),
    (topics.stream("radar"), "smartmirror/radar/stream"),
    (topics.stream("ai_modules", "setup/x1"), "smartmirror/ai_modules/stream/setup/x1"),
])
def test_topics_have_the_agreed_shape(topic, expected):
    assert topic == expected


@pytest.mark.parametrize("make", [
    lambda: topics.online("toaster"),
    lambda: topics.config("presence"),
    lambda: topics.state("data"),
    lambda: topics.state("radar", "photos"),
    lambda: topics.state("modules", "install/"),
    lambda: topics.command("radar", "calibrat"),
    lambda: topics.event("camera", ""),
    lambda: topics.stream("display"),
    lambda: topics.stream("ai_modules", "a/b/c"),
])
def test_a_topic_that_is_not_in_the_table_cannot_be_made(make):
    with pytest.raises(ValueError):
        make()


@pytest.mark.parametrize("pattern,topic,expected", [
    ("a/b", "a/b", True), ("a/+/c", "a/b/c", True), ("a/+", "a/b/c", False),
    ("a/+/c", "a/c", False), ("+/b", "a/x", False), ("a/+", "a/", False)])
def test_matching(pattern, topic, expected):
    assert topics.matches(pattern, topic) is expected


def test_requests_are_the_commands_with_an_answer():
    assert topics.is_request("data", "config-save")
    assert not topics.is_request("radar", "calibrate")
