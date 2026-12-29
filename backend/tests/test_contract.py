"""The code must match docs/v1/workflows.html, the contract between features.

When a test fails, either the code drifted away, or the contract changed on
purpose. Then change both.
"""

from unittest.mock import Mock

import pytest

from features.ai_modules.mqtt import AiModulesMqtt
from features.camera.mqtt import CameraMqtt
from features.data.mqtt import DataMqtt
from features.display.fake_driver import FakeDriver
from features.display.mqtt import DisplayMqtt
from features.distance.fake_driver import FakeSonar
from features.distance.mqtt import SonarMqtt
from features.mic.fake_driver import FakeMic
from features.mic.mqtt import MicMqtt
from features.modules.mqtt import ModulesMqtt
from features.presence.mqtt import PresenceMqtt
from features.radar.fake_driver import FakeRadar
from features.radar.mqtt import RadarMqtt
from features.scenes.mqtt import ScenesMqtt
from features.speaker.fake_driver import FakeSpeaker
from features.speaker.mqtt import SpeakerMqtt
from shared import topics
from shared.bus import Bus
from shared.tests import workflows
from shared.tests.fake_broker import FakeBroker

SUBSCRIPTIONS = workflows.DATA["subscriptions"]

# feature -> function that registers everything on its Bus. A feature is added
# here in the step that finishes it.
FINISHED = {
    "data": DataMqtt,
    "camera": lambda bus: CameraMqtt(bus, Mock(), Mock(), ""),
    "display": lambda bus: DisplayMqtt(bus, FakeDriver()),
    "radar": lambda bus: RadarMqtt(bus, FakeRadar()),
    "distance": lambda bus: SonarMqtt(bus, FakeSonar()),
    "presence": PresenceMqtt,
    "mic": lambda bus: MicMqtt(bus, FakeMic()),
    "speaker": lambda bus: SpeakerMqtt(bus, FakeSpeaker()),
    "modules": ModulesMqtt,
    "ai_modules": lambda bus: AiModulesMqtt(bus, Mock()),
    "scenes": lambda bus: ScenesMqtt(bus, Mock()),
}


def in_workflows() -> set[str]:
    return {m["topic"] for _, _, _, m in workflows.messages()}


def test_every_topic_of_the_workflows_is_in_the_code():
    missing = {t for t in in_workflows()
               if not any(topics.matches(p, t) for p in topics.all_topics())}
    assert missing == set(), "missing in shared/topics.py"


def test_every_topic_in_the_code_is_in_the_workflows():
    unknown = {p for p in topics.all_topics()
               if not any(topics.matches(p, t) for t in in_workflows())}
    assert unknown == set(), "in shared/topics.py, but in no workflow"


def test_the_same_kinds_are_retained():
    assert set(workflows.DATA["retainedKinds"]) == set(topics.RETAINED)


def test_the_same_features_exist():
    assert set(SUBSCRIPTIONS) == set(topics.FEATURES) | {"gateway"}


def test_commands_with_an_answer_are_the_same():
    """A command has a requestId in the workflows exactly when it is among
    `requests` in the code."""
    wrong = set()
    for _, _, _, m in workflows.messages():
        _, feature, kind, *name = m["topic"].split("/")
        if kind == "command" and (
                "requestId" in m["data"]) != topics.is_request(feature, name[0]):
            wrong.add(m["topic"])
    assert wrong == set()


def test_everybody_sends_only_their_own_topics():
    """Commands can be sent by anybody and settings only by data."""
    wrong = set()
    for workflow, _, sender, m in workflows.messages():
        owner, kind = m["topic"].split("/")[1:3]
        match kind:
            case "command":
                continue
            case "config":
                right = sender == "data"
            case _:
                right = sender == owner
        if not right:
            wrong.add((workflow, sender, m["topic"]))
    assert wrong == set()


def test_everybody_subscribes_to_what_they_receive():
    missing = {(receiver, m["topic"])
               for _, _, _, m in workflows.messages() for receiver in m["to"]
               if not any(topics.matches(p, m["topic"])
                          for p in SUBSCRIPTIONS[receiver])}
    assert missing == set()


def test_no_subscription_is_useless():
    received = {(receiver, m["topic"])
                for _, _, _, m in workflows.messages() for receiver in m["to"]}
    useless = {(feature, p) for feature, patterns in SUBSCRIPTIONS.items()
               for p in patterns
               if not any(f == feature and topics.matches(p, t) for f, t in received)}
    assert useless == set()


@pytest.mark.parametrize("feature", FINISHED)
def test_a_finished_feature_subscribes_to_what_the_workflows_say(feature):
    bus = Bus(feature, connection=FakeBroker().connection)
    FINISHED[feature](bus)
    assert bus.subscriptions() == set(SUBSCRIPTIONS[feature])
