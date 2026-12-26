"""Messages of `data`, most of them compared with the workflows."""

import logging
import threading
import uuid

import pytest

from features.data import mqtt
from shared import topics
from shared.bus import Bus, BusError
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
    """`send(command, payload)` - returns the result and everything else that
    was sent, in order."""
    def run(name, payload):
        broker.settle()
        broker.sent.clear()
        broker.publish(topics.command("data", name),
                       {"requestId": uuid.uuid4().hex, **payload})
        broker.settle()
        sent = [m for m in broker.sent if m.sender == "data"]
        [result] = [m for m in sent if m.topic == topics.result("data", name)]
        return result.payload, [m for m in sent if m is not result]
    return run


# --------------------------------------------------------------------------- #
# start
# --------------------------------------------------------------------------- #
def test_the_start_sends_profiles_and_settings_of_everybody(data, broker):
    data.start()
    broker.settle()
    assert broker.topics() == [
        topics.online("data"), topics.state("data", "profiles"),
        *(topics.config(device) for device in (
            "display", "core", "camera", "radar", "distance", "mic", "speaker",
            "scenes"))]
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
    ("cfgget", "per profile", None),
    ("pdelete", "the camera is not running", None),
    ("pdelete", "default profile", None),
])
def test_workflow(broker, at_mirror, workflow, variant, before):
    at_mirror(before)
    replay(broker, workflow, variant, feature="data")


def test_workflow_create_a_profile(running, service, broker):
    service.profile_update(2, "Somebody else")     # the name is free
    replay(broker, "pcreate", feature="data")


@pytest.mark.parametrize("payload,values", [
    ({"device": "display", "profileId": 2}, {"brightnessDay": 60, "offDelayS": 30}),
    ({"device": "speaker"}, {"device": "default", "volume": 60})])
def test_settings_of_anybody_can_be_read(send, service, payload, values):
    service.config_save("display", {"brightnessDay": 60}, 2)
    result, rest = send("config-get", payload)
    assert (result["values"], rest) == (values, [])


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


# --------------------------------------------------------------------------- #
# scenes, the store, the AI workshop and messages in the workflows
# --------------------------------------------------------------------------- #
@pytest.fixture
def world(service, data_db):
    """The numbers used in the workflows: profile 2 has mail (module 42) as 12
    in scene 5."""
    def sql(*statements):
        with data_db.tx() as conn:
            for statement in statements:
                conn.execute(statement)
    sql("INSERT INTO module_catalog(id, moduleName, labelCs, descriptionCs, category, source,"
        " repoUrl, maintainer, stars, installedAt) VALUES (7, 'clock', 'Hodiny', '', '', 'custom',"
        " '', '', NULL, '2026-01-01T00:00:00Z'), (42, 'MMM-Mail', 'Mail', 'Pošta', 'x', 'installed',"
        " 'https://x', 'y', 5, '2026-01-01T00:00:00Z')",
        "INSERT INTO module_fields(moduleId, key, labelCs, required) VALUES (42, 'host', 'IMAP', 1)",
        "INSERT INTO module_tags VALUES (42, 'mail')",
        "INSERT INTO module_screenshots(moduleId, assetPath) VALUES (42, 'MMM-Mail.png')",
        """INSERT INTO profile_modules(id, profileId, moduleId, valuesJson)
           VALUES (12, 2, 42, '{"host": "old"}')""",
        "INSERT INTO scenes(id, profileId, label, fromCron, toCron)"
        " VALUES (5, 2, 'Old', '0 6 * * *', '59 8 * * *')",
        "INSERT INTO scene_modules(sceneId, profileModuleId, position)"
        " VALUES (5, 12, 'top_left')")
    return sql


SESSION = ("INSERT INTO ai_module_sessions(id, status, name, claudeSessionId) "
           "VALUES (3, 'draft', 'MMM-Pocasi-doma', 'abc')")
NOT_INSTALLED = ("DELETE FROM profile_modules",
                 "UPDATE module_catalog SET source = 'community', installedAt = NULL WHERE id = 42")


@pytest.mark.parametrize("workflow,variant,before", [
    ("sget", "", ()),
    ("ssave", "success", ()),
    ("ssave", "with a new module", ()),
    ("ssave", "the new module cannot be loaded", ()),
    ("ssave", "error", ()),
    ("pmod", "add", ()),
    ("pmod", "change settings", ()),
    ("pmod", "remove", ()),
    ("cat", "list", ()),
    ("cat", "detail", ()),
    ("desc", "", ()),
    ("inst", "success", NOT_INSTALLED),
    ("inst", "the installation fails", NOT_INSTALLED),
    ("uninst", "success", ()),
    ("uninst", "another profile uses it",
     ("INSERT INTO profile_modules(profileId, moduleId) VALUES (1, 42)",)),
    ("gone", "", ()),
    ("ailist", "list", (SESSION,)),
    ("ailist", "one conversation", (
        SESSION, "INSERT INTO ai_module_messages(sessionId, role, text) VALUES (3, 'user', 'x')")),
    ("ainew", "", ()),
    ("aimsg", "success", (SESSION,)),
    ("aimsg", "the agent fails", (SESSION,)),
    ("aiinst", "", (SESSION,)),
    # The next conversation gets number 3, as in the workflow.
    ("aiedit", "first time", (SESSION.replace("(3,", "(2,"), "DELETE FROM ai_module_sessions")),
    ("aiedit", "next time", (
        SESSION, "UPDATE module_catalog SET aiModuleSessionId = 3 WHERE id = 42")),
    ("aidel", "new module", (SESSION,)),
    ("aidel", "edits of a finished module", (SESSION,)),
    ("setup", "", ()),
])
def test_workflow_in_the_world(world, data, broker, workflow, variant, before):
    world(*before)
    data.start()
    replay(broker, workflow, variant, feature="data")


def test_workflow_start(world, data, broker):
    replay(broker, "start", feature="data",
           start=lambda: threading.Thread(target=data.start).start())


def test_workflow_restart_of_the_broker(world, running, broker):
    def restart():
        broker.shut_down()
        broker.start_again()
    broker.settle()
    replay(broker, "broker", feature="data", work={"The broker restarted": restart})


def test_workflow_delete_a_profile(world, data, broker, service):
    world("INSERT INTO profile_modules(id, profileId, moduleId) VALUES (1, 1, 7)",
          "INSERT INTO scenes(id, profileId, label) VALUES (1, 1, 'Celý den')",
          "INSERT INTO scene_modules(sceneId, profileModuleId, position) VALUES (1, 1, 'top_left')")
    data.start()
    broker.publish(topics.online("camera"), {"online": True})
    replay(broker, "pdelete", "success", feature="data")
    assert [p["profileId"] for p in service.profile_list()] == [1]


@pytest.fixture
def monitor_on(running, broker):
    broker.publish(topics.state("display"), {"active": True})
    broker.settle()


SHOWN = ("INSERT INTO messages(id, profileId, text, durationS, firstShownAt) VALUES "
         "(4, 2, 'Hello', 600, strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-180 seconds'))")


@pytest.mark.parametrize("workflow,variant,at,before", [
    ("message", "not at the mirror", None, ()),
    ("message", "at the mirror", 2, ()),
    ("message", "leaves and comes back", 2, (SHOWN,)),
    ("message", "could not be shown", 2, ()),
    ("messages", "list", None, (SHOWN.replace(", firstShownAt", "").split(", strftime")[0] + ")",)),
])
def test_workflow_messages(world, monitor_on, at_mirror, broker, workflow, variant, at, before):
    at_mirror(at)
    world(*before)
    # Settings of whoever comes belong to the workflow `arrive`.
    sent = replay(broker, workflow, variant, feature="data",
                  ignore=(topics.config("display"), topics.config("core")))
    if variant == "leaves and comes back":
        remaining = next(m.payload["remainingS"] for m in sent if "remainingS" in m.payload)
        assert 415 <= remaining <= 420


# --------------------------------------------------------------------------- #
# messages for people, beyond the workflows
# --------------------------------------------------------------------------- #
@pytest.fixture
def core(broker, monitor_on):
    """A core that shows messages, unless told to refuse."""
    bus = Bus("core", connection=broker.connection)
    bus.shown, bus.refuse = [], False

    def show(payload):
        if bus.refuse:
            raise BusError("notShown")
        bus.shown.append(payload["messageId"])
    bus.on_command("message", show)
    bus.start()
    broker.settle()
    yield bus
    bus.stop()


def test_workflow_delete_a_message(world, core, at_mirror, broker):
    world(SHOWN)
    at_mirror(2)
    replay(broker, "messages", "delete", feature="data")


def test_a_message_is_sent_only_once_during_one_stay(core, at_mirror, send, broker):
    at_mirror(2)
    send("message-add", {"profileId": 2, "text": "Hello", "durationS": 600})
    broker.publish(topics.state("display"), {"active": True, "brightness": 5})
    broker.publish(CORE_STATE, {"mode": "dimming", "profileId": 2})
    broker.publish(CORE_STATE, {"mode": "user", "profileId": 2})
    broker.settle()
    assert core.shown == [1]
    at_mirror(None)
    at_mirror(2)
    assert core.shown == [1, 1]


def test_a_message_that_was_not_shown_is_tried_again(core, at_mirror, send, broker, service):
    core.refuse = True
    at_mirror(2)
    send("message-add", {"profileId": 2, "text": "Hello", "durationS": 600})
    assert service.message_list(2)[0]["firstShownAt"] is None
    core.refuse = False
    broker.publish(topics.state("display"), {"active": True})
    broker.settle()
    assert core.shown == [1] and service.message_list(2)[0]["firstShownAt"]


@pytest.mark.parametrize("core_state,monitor", [
    ({"mode": "user", "profileId": 1}, True), ({"mode": "dimming", "profileId": 2}, True),
    ({"mode": "scanning", "profileId": None}, True), ({"mode": "user", "profileId": 2}, False)])
def test_a_message_waits_until_the_person_can_see_it(
        core, send, broker, core_state, monitor):
    broker.publish(topics.state("display"), {"active": monitor})
    broker.publish(CORE_STATE, core_state)
    send("message-add", {"profileId": 2, "text": "Hello", "durationS": 600})
    assert core.shown == []


# --------------------------------------------------------------------------- #
# deleting a profile, beyond the workflows
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("answer,code", [(None, "cameraOffline"), ("failed", "failed")])
def test_without_the_photos_deleted_the_profile_stays(
        running, broker, send, service, monkeypatch, answer, code):
    request = running.bus.request
    monkeypatch.setattr(running.bus, "request",
                        lambda *a: request(*a, timeout=0.05))
    camera = Bus("camera", connection=broker.connection)

    def refuse(_payload):
        raise BusError(answer)
    if answer:
        camera.on_command("photos-delete", refuse)
    camera.start()
    broker.settle()
    result, _ = send("profile-delete", {"profileId": 2})
    assert result["error"] == code
    assert len(service.profile_list()) == 2
    camera.stop()


# --------------------------------------------------------------------------- #
# scenes and modules, beyond the workflows
# --------------------------------------------------------------------------- #
def scene(**changes):
    return {"sceneId": 5, "label": "Morning", "fromCron": None, "toCron": None,
            "modules": [], **changes}


def test_the_result_comes_first_then_the_layout_then_the_event(world, send, broker):
    send("scenes-save", {"profileId": 2, "scenes": [scene()]})
    assert [m.topic for m in broker.sent] == [
        topics.command("data", "scenes-save"), topics.result("data", "scenes-save"),
        topics.config("scenes"), topics.event("data", "changed")]


def test_the_version_changes_exactly_when_the_layout_does(world, send, broker):
    def save(label):
        _, rest = send("scenes-save", {"profileId": 2, "scenes": [scene(label=label)]})
        return [m.payload["layoutVersion"] for m in rest if m.topic == topics.config("scenes")]
    [first], [second], again, [back] = save("A"), save("B"), save("B"), save("A")
    assert first != second and again == [] and back == first
    assert isinstance(first, int) and first < 2 ** 53


def test_uninstalling_a_module_that_leaves_the_catalog_is_announced(world, send):
    world("UPDATE module_catalog SET repoUrl = '' WHERE id = 42")
    _, rest = send("module-uninstall", {"moduleId": 42, "profileId": 2})
    assert [m.payload for m in rest if m.topic == topics.event("data", "changed")] == [
        {"what": "catalog"}]


def test_the_log_of_installations(world, running, broker, data_db):
    topic = topics.state("modules", "install/MMM-Mail")
    broker.publish(topic, {"status": "done", "percent": 100})      # an old one
    for payload in ({"status": "running", "phase": "clone", "percent": 1},
                    {"status": "running", "phase": "npm", "percent": 50},
                    {"status": "error", "error": "npm: no network"},
                    {"status": "error", "error": "npm: no network"},
                    {"status": "running"}, {"status": "done", "percent": 100}):
        broker.publish(topic, payload)
    broker.settle()
    rows = data_db.query("SELECT moduleName, status, error, finishedAt IS NOT NULL AS ended "
                         "FROM module_install_jobs ORDER BY rowid")
    assert [tuple(r) for r in rows] == [
        ("MMM-Mail", "failed", "npm: no network", 1), ("MMM-Mail", "done", None, 1)]


def test_passwords_are_never_logged(world, send, broker, caplog):
    values = {"host": "x", "password": "secret"}
    with caplog.at_level(logging.DEBUG):
        send("profile-module-update", {"profileModuleId": 12, "placement": "region", "values": values})
        send("profile-module-update", {"profileModuleId": 12, "placement": "wall", "values": values})
        send("scenes-get", {"profileId": 2})
    assert "secret" in str(broker.payloads(topics.config("scenes")) + broker.sent)
    assert "secret" not in caplog.text
