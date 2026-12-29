"""Messages of `scenes`, compared with the workflows."""

import logging

import pytest

from features.scenes import codegen, mqtt
from features.scenes.mqtt import ScenesMqtt
from shared import topics
from shared.bus import Bus
from shared.tests import workflows
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

CONFIG, STATE = topics.config("scenes"), topics.state("scenes")
LOAD = topics.command("core", "module-load")
LOADED = topics.result("core", "module-load")
# These begin with modules the mirror already has.
WITH_A_NEW_MODULE = ("with a new module", "the new module cannot be loaded")
VARIANTS = sorted({(w, v) for w, v, _, m in workflows.messages()
                   if CONFIG == m["topic"]})


class Mirror:
    """Answers module-load and can be restarted."""

    def __init__(self):
        self.restarts = 0
        self.can_restart = True

    def restart(self):
        self.restarts += 1
        return self.can_restart


@pytest.fixture
def broker(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGICMIRROR_DIR", str(tmp_path))
    return FakeBroker()


@pytest.fixture
def mirror():
    return Mirror()


@pytest.fixture
def scenes(broker, mirror):
    feature = ScenesMqtt(Bus("scenes", connection=broker.connection), mirror.restart)
    yield feature
    feature.bus.stop()


@pytest.fixture
def core(broker):
    """A mirror that loads everything except modules in `refused`."""
    bus = Bus("core", connection=broker.connection)
    bus.refused = {}

    def load(payload):
        if payload["moduleName"] in bus.refused:
            raise bus.refused[payload["moduleName"]]
    bus.on_command("module-load", load)
    bus.start()
    yield bus
    bus.stop()


def layout(version, *names, **values):
    return {"layoutVersion": version, "scenes": [], "profileModules": [
        {"profileModuleId": i, "profileId": 1, "moduleId": i, "moduleName": name,
         "placement": "region", "values": values} for i, name in enumerate(names, 1)]}


def send(broker, payload):
    broker.publish(CONFIG, payload)
    broker.settle()


def test_workflow_boot(scenes, broker):
    replay(broker, "boot", feature="scenes", start=scenes.start)


@pytest.mark.parametrize("workflow,variant", VARIANTS)
def test_workflow_with_a_layout(scenes, broker, mirror, workflow, variant):
    if variant not in WITH_A_NEW_MODULE:
        known = {(str(m["profileModuleId"]), m["moduleName"])
                 for w, v, _, msg in workflows.messages()
                 if (w, v, msg["topic"]) == (workflow, variant, CONFIG)
                 for m in msg["data"]["profileModules"]}
        codegen.write({}, [{"id": i, "module": name} for i, name in known])
    scenes.start()
    # `online` belongs to other workflows, `start` and `broker` only show data.
    replay(broker, workflow, variant, feature="scenes",
           ignore=(topics.online("scenes"),))
    assert mirror.restarts == (variant == "the new module cannot be loaded")


def test_only_new_modules_are_loaded(scenes, core, broker, mirror):
    scenes.start()
    send(broker, layout(1, "clock"))
    send(broker, layout(2, "clock", "newsfeed", **{"feeds[0].url": "u"}))
    assert [(p["profileModuleId"], p["moduleName"]) for p in broker.payloads(LOAD)] == [
        (1, "clock"), (2, "newsfeed")]
    # In the shape the module expects, the same as in the file.
    assert broker.payloads(LOAD)[1]["moduleConfig"] == {
        "feeds": [{"url": "u"}]}
    assert [p["layoutVersion"] for p in broker.payloads(STATE)] == [1, 2]
    assert mirror.restarts == 0


def test_the_same_layout_again_only_sends_the_state(scenes, core, broker):
    scenes.start()
    send(broker, layout(1, "clock"))
    send(broker, layout(1, "clock"))
    assert len(broker.payloads(LOAD)) == 1
    assert broker.payloads(STATE) == [{"layoutVersion": 1, "restarted": False}] * 2


def test_one_restart_is_enough_for_more_modules(scenes, core, broker, mirror):
    from shared.bus import BusError
    core.refused = {"a": BusError("failed"), "b": BusError("failed")}
    scenes.start()
    send(broker, layout(1, "a", "b"))
    assert len(broker.payloads(LOAD)) == 1
    assert mirror.restarts == 1
    assert broker.payloads(STATE) == [{"layoutVersion": 1, "restarted": True}]
    send(broker, layout(2, "a", "b"))      # a broken module does not restart it again
    assert mirror.restarts == 1


def test_a_mirror_that_does_not_answer_is_restarted(scenes, broker, mirror, monkeypatch):
    monkeypatch.setattr(mqtt, "MODULE_LOAD_TIMEOUT_S", 0.05)
    scenes.start()
    send(broker, layout(1, "clock"))
    assert mirror.restarts == 1


def test_a_restart_that_failed_is_not_reported_as_done(scenes, broker, mirror, monkeypatch):
    monkeypatch.setattr(mqtt, "MODULE_LOAD_TIMEOUT_S", 0.05)
    mirror.can_restart = False
    scenes.start()
    send(broker, layout(1, "clock"))
    assert broker.payloads(STATE) == [{"layoutVersion": 1, "restarted": False}]


def test_the_files_are_ready_before_anybody_is_told(scenes, broker, monkeypatch):
    seen = []
    monkeypatch.setattr(scenes.scenes, "_load_module",
                        lambda m: seen.append(codegen.known_modules()) or True)
    scenes.start()
    send(broker, layout(1, "clock"))
    assert seen == [{("1", "clock")}]


def test_passwords_are_not_in_the_log(scenes, broker, monkeypatch, caplog):
    monkeypatch.setattr(mqtt, "MODULE_LOAD_TIMEOUT_S", 0.05)
    caplog.set_level(logging.DEBUG)
    scenes.start()
    send(broker, layout(1, "MMM-Mail", password="secret-1"))
    broken = layout(2, "MMM-Mail", password="secret-1")
    del broken["scenes"]
    send(broker, broken)
    assert "KeyError" in caplog.text and "secret-1" not in caplog.text
