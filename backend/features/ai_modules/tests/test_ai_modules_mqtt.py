"""Messages of `ai_modules`, compared with the workflows. The agent is
pretended, see test_agent.py for the real one."""

import json
import os

import pytest

from features.ai_modules import workspace
from features.ai_modules.agent import AgentFailed, Answer
from features.ai_modules.mqtt import AiModulesMqtt
from shared import paths, systemctl, topics
from shared.bus import Bus, BusError
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

NAME = "MMM-Pocasi-doma"
FIELDS = [{"key": "apiKey", "label": "API key", "required": True}]


class FakeAgent:
    def __init__(self):
        self.asked = []
        self.answer = "Done."
        self.events = [{"type": "text", "text": "Done."}]
        self.stopped = []

    def run(self, key, prompt, **options):
        self.asked.append({"key": key, "prompt": prompt, **options})
        if isinstance(self.answer, Exception):
            error, self.answer = self.answer, "Again."
            raise error
        for event in self.events:
            options["on_event"](event)
        return Answer(self.answer, "claude-1")

    def stop(self, key):
        self.stopped.append(key)

    def stop_all(self):
        pass


@pytest.fixture
def broker(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGICMIRROR_DIR", str(tmp_path / "mirror"))
    monkeypatch.setenv("MIRROR_AI_MODULES_WORKSPACE", str(tmp_path / "workspace"))
    os.makedirs(paths.MM_MODULES_DIR)
    monkeypatch.setattr(systemctl, "npm_install", lambda _path: (0, ""))
    monkeypatch.setattr("features.ai_modules.mqtt.find_claude", lambda: "/bin/claude")
    monkeypatch.setattr("features.ai_modules.mqtt.RELOAD_TIMEOUT_S", 0.5)
    return FakeBroker()


@pytest.fixture
def agent():
    return FakeAgent()


@pytest.fixture
def ai(broker, agent):
    feature = AiModulesMqtt(Bus("ai_modules", connection=broker.connection), agent)
    yield feature
    feature.stop()


@pytest.fixture
def running(ai, broker):
    ai.start()
    broker.settle()
    return ai


@pytest.fixture
def data(broker):
    """Remembers what it was asked, answers from `answers`."""
    bus = Bus("data", connection=broker.connection)
    bus.asked = []
    bus.answers = {
        "ai-session-create": {"sessionId": 3}, "catalog-save": {"moduleId": 42},
        "ai-session-get": {"session": {"sessionId": 3, "name": NAME, "description": "d",
                                       "status": "draft", "claudeSessionId": None, "messages": []}},
        "catalog-get": {"moduleId": 42, "moduleName": "MMM-Mail", "installed": True,
                        "sessionId": None, "description": "d", "fields": FIELDS},
        "ai-session-update": {}, "ai-session-delete": {}, "ai-message-add": {}}
    for name in bus.answers:
        def answer(payload, name=name):
            bus.asked.append((name, payload))
            if isinstance(bus.answers[name], Exception):
                raise bus.answers[name]
            return bus.answers[name]
        bus.on_command(name, answer)
    bus.start()
    yield bus
    bus.stop()


def on_mirror(name, **files):
    folder = os.path.join(paths.MM_MODULES_DIR, name)
    os.makedirs(folder)
    for file, text in files.items():
        with open(os.path.join(folder, file.replace("_", ".")), "w") as f:
            f.write(text)
    return folder


def draft(name=NAME, session_id=3, fields=None, **known):
    workspace.create(session_id, name, {f"{name}.js": "new", "fields.json": json.dumps(fields or [])}, **known)
    return workspace.folder_of(session_id)


def send(broker, command, /, **payload):
    broker.publish(topics.command("ai_modules", command), {"requestId": f"r-{command}-{len(broker.sent)}", **payload})
    broker.settle()
    return broker.payloads(topics.result("ai_modules", command))[-1]


def stream(broker, name="3"):
    return broker.payloads(topics.stream("ai_modules", name))


# --------------------------------------------------------------------------- #
# workflows
# --------------------------------------------------------------------------- #
def test_workflow_boot(ai, broker):
    replay(broker, "boot", feature="ai_modules", start=ai.start)


def test_workflow_new_module(running, broker):
    replay(broker, "ainew", feature="ai_modules")
    folder = workspace.folder_of(3)
    assert os.path.basename(folder) == NAME
    assert {f"{NAME}.js", "demo.html", "fields.json"} <= set(os.listdir(folder))


@pytest.mark.parametrize("variant", ["first time", "next time"])
def test_workflow_edit(running, broker, variant):
    on_mirror("MMM-Mail", MMM_Mail_js="old")
    replay(broker, "aiedit", variant, feature="ai_modules")
    assert workspace.draft(3)["name"] == "MMM-Mail"


def test_workflow_message(running, broker, agent):
    draft()
    replay(broker, "aimsg", "success", feature="ai_modules")
    assert agent.asked[0]["prompt"] == "Add humidity"


def test_workflow_the_agent_fails(running, broker, agent):
    draft()
    agent.answer = AgentFailed("x")
    replay(broker, "aimsg", "the agent fails", feature="ai_modules")


def test_workflow_preview(running, broker):
    draft()
    with open(os.path.join(workspace.folder_of(3), "demo.html"), "w") as f:
        f.write("<p>")
    replay(broker, "aifile", feature="ai_modules")


def test_workflow_install(running, broker):
    draft(fields=FIELDS, label="Počasí doma", description="…")
    replay(broker, "aiinst", feature="ai_modules")
    assert os.listdir(os.path.join(paths.MM_MODULES_DIR, NAME)) == [f"{NAME}.js"]
    assert workspace.folder_of(3) is None


@pytest.mark.parametrize("variant,installed", [("new module", False), ("edits of a finished module", True)])
def test_workflow_delete(running, broker, variant, installed):
    draft()
    if installed:
        on_mirror(NAME)
    replay(broker, "aidel", variant, feature="ai_modules")
    assert workspace.folder_of(3) is None


def test_workflow_setup(running, broker, agent):
    on_mirror("MMM-Mail")
    agent.answer = 'Hi <config>{"values": {"host": "imap.seznam.cz"}, "ready": true}</config>'
    # The first answer in the workflow has no values yet.
    answers = iter([("What?", [{"type": "text", "text": "What is your mail server?"}]),
                    (agent.answer, [{"type": "text", "text": '<config>{"values": {'}])])

    def run(*args, **options):
        agent.answer, agent.events = next(answers)
        return FakeAgent.run(agent, *args, **options)
    agent.run = run
    replay(broker, "setup", feature="ai_modules")
    first, second = agent.asked
    assert not second["remember"] and "Write" not in second["tools"] and "Web" not in second["tools"]
    assert "What?" in second["prompt"] and "imap.seznam.cz" in second["prompt"]


# --------------------------------------------------------------------------- #
# drafts
# --------------------------------------------------------------------------- #
def test_a_taken_name_makes_no_folder(running, broker, data):
    data.answers["ai-session-create"] = BusError("nameTaken")
    assert send(broker, "draft-create", name="Mail", description="")["error"] == "nameTaken"
    assert not os.path.exists(paths.AI_MODULES_WORKSPACE_DIR)


@pytest.mark.parametrize("name", ["", "  ", "???", "MMM-", None, 5])
def test_a_name_without_letters_is_refused(running, broker, data, name):
    assert send(broker, "draft-create", name=name, description="")["error"] == "invalidInput"
    assert data.asked == []


@pytest.mark.parametrize("text,name", [
    ("Počasí doma", "MMM-Pocasi-doma"), ("mmm-Test", "MMM-Test"), (" a_b/../c ", "MMM-a-b-c"),
    ("Žluťoučký kůň!", "MMM-Zlutoucky-kun"), ("x" * 200, "MMM-" + "x" * 76)])
def test_names(text, name):
    assert workspace.normalize_name(text) == name


def test_edits_that_were_not_installed_are_kept(running, broker, data):
    on_mirror("MMM-Mail", a_js="old")
    data.answers["catalog-get"]["sessionId"] = 3
    send(broker, "edit-open", moduleId=42)
    with open(os.path.join(workspace.folder_of(3), "a.js"), "w") as f:
        f.write("edited")
    send(broker, "edit-open", moduleId=42)
    with open(os.path.join(workspace.folder_of(3), "a.js")) as f:
        assert f.read() == "edited"


def test_a_folder_from_another_database_is_replaced(running, broker, data):
    draft("MMM-Other")
    on_mirror("MMM-Mail")
    send(broker, "edit-open", moduleId=42)
    assert workspace.draft(3)["name"] == "MMM-Mail"


@pytest.mark.parametrize("change,error", [
    ({"installed": False}, "moduleNotInstalled"), ({"moduleName": "clock"}, "invalidInput")])
def test_what_cannot_be_edited(running, broker, data, change, error):
    os.makedirs(os.path.join(paths.MM_DEFAULT_MODULES_DIR, "clock"))
    data.answers["catalog-get"].update(change)
    assert send(broker, "edit-open", moduleId=42)["error"] == error
    assert [name for name, _ in data.asked] == ["catalog-get"]


def test_deleting_again_when_data_did_not_answer(running, broker, data):
    """The folder is gone, only the conversation is left."""
    assert send(broker, "draft-delete", sessionId=3)["status"] == "done"
    assert [name for name, _ in data.asked] == ["ai-session-get", "ai-session-delete"]


@pytest.mark.parametrize("path", [
    "../draft.json", "/etc/passwd", "..", "", ".", "link", "missing.js", None, "a\0b"])
def test_only_files_of_the_module(running, broker, path):
    os.symlink("/etc/passwd", os.path.join(draft(), "link"))
    assert send(broker, "file-get", sessionId=3, path=path)["error"] == "notFound"


@pytest.mark.parametrize("command", ["file-get", "install", "draft-delete"])
@pytest.mark.parametrize("number", ["../3", None, True, 0, "3"])
def test_the_number_never_leads_to_another_folder(running, broker, data, command, number):
    assert send(broker, command, sessionId=number, path="x")["error"] == "invalidInput"


# --------------------------------------------------------------------------- #
# conversations
# --------------------------------------------------------------------------- #
def test_the_agent_continues_where_it_stopped(running, broker, data, agent):
    draft()
    data.answers["ai-session-get"]["session"]["claudeSessionId"] = "claude-0"
    send(broker, "message", sessionId=3, message="more")
    assert agent.asked[0]["resume"] == "claude-0"
    assert ("ai-session-update", {"sessionId": 3, "claudeSessionId": "claude-1"}) in data.asked


def test_a_lost_memory_is_replaced_by_the_saved_conversation(running, broker, data, agent):
    draft()
    data.answers["ai-session-get"]["session"].update(
        claudeSessionId="old", messages=[{"role": "user", "text": "make it blue"}])
    agent.answer = AgentFailed("No conversation found with session ID: old")
    send(broker, "message", sessionId=3, message="more")
    assert agent.asked[1]["resume"] is None
    assert "make it blue" in agent.asked[1]["prompt"]
    assert stream(broker)[-1] == {"type": "done"}


@pytest.mark.parametrize("message", ["", "  ", None])
def test_every_message_ends_exactly_once(running, broker, data, agent, message):
    draft()
    send(broker, "message", sessionId=3, message=message)
    assert stream(broker) == [{"type": "error", "error": "failed"}]
    assert agent.asked == []


def test_a_message_without_a_draft(running, broker, data, agent):
    send(broker, "message", sessionId=3, message="x")
    assert stream(broker) == [{"type": "error", "error": "failed"}]


def test_an_unknown_setup_chat_ends_too(running, broker):
    send(broker, "setup-message", chatId="x9", message="secret")
    assert stream(broker, "setup/x9") == [{"type": "error", "error": "failed"}]


def test_passwords_from_the_setup_chat_are_not_logged(running, broker, data, agent, caplog):
    caplog.set_level("DEBUG")
    on_mirror("MMM-Mail")
    send(broker, "setup-start", chatId="x1", moduleId=42)
    agent.answer = AgentFailed("secret-1")
    send(broker, "setup-message", chatId="x1", message="secret-1")
    assert stream(broker, "setup/x1")[-1] == {"type": "error", "error": "failed"}
    assert "secret-1" not in caplog.text


# --------------------------------------------------------------------------- #
# installing
# --------------------------------------------------------------------------- #
def saved(data):
    return next(p for name, p in data.asked if name == "catalog-save")


def test_an_edited_module_keeps_its_place_in_the_catalog(running, broker, data):
    on_mirror("MMM-Mail", a_js="old")
    data.answers["catalog-get"]["sessionId"] = 3
    send(broker, "edit-open", moduleId=42)
    with open(os.path.join(workspace.folder_of(3), "a.js"), "w") as f:
        f.write("new")
    data.asked.clear()
    assert send(broker, "install", sessionId=3)["moduleId"] == 42
    assert saved(data) == {"moduleName": "MMM-Mail", "sessionId": 3}
    with open(os.path.join(paths.MM_MODULES_DIR, "MMM-Mail", "a.js")) as f:
        assert f.read() == "new"
    assert os.listdir(paths.MM_MODULES_DIR) == ["MMM-Mail"]


@pytest.mark.parametrize("problem", ["npm", "catalog"])
def test_when_installing_fails_the_old_version_stays(running, broker, data, monkeypatch, problem):
    on_mirror(NAME, old_js="")
    folder = draft()
    with open(os.path.join(folder, "package.json"), "w") as f:
        json.dump({"dependencies": {"x": "1"}}, f)
    if problem == "npm":
        monkeypatch.setattr(systemctl, "npm_install", lambda _p: (1, "no"))
    else:
        data.answers["catalog-save"] = BusError("failed")
    assert send(broker, "install", sessionId=3)["error"] == "failed"
    assert os.listdir(paths.MM_MODULES_DIR) == [NAME]
    assert os.listdir(os.path.join(paths.MM_MODULES_DIR, NAME)) == ["old.js"]
    assert workspace.folder_of(3)       # still a draft
    assert ("catalog-save" in dict(data.asked)) == (problem == "catalog")


@pytest.mark.parametrize("fields", [
    "{", "{}", "[1]", '[{"label": "x"}]', '[{"key": "a"}, {"key": "a"}]'])
def test_wrong_settings_are_not_installed(running, broker, data, fields):
    with open(os.path.join(draft(), "fields.json"), "w") as f:
        f.write(fields)
    assert send(broker, "install", sessionId=3)["error"] == "invalidInput"
    assert os.listdir(paths.MM_MODULES_DIR) == []


def test_after_a_crash_the_old_version_returns(ai, broker):
    on_mirror(".replaced-MMM-Mail", old_js="")
    on_mirror(".updating-MMM-Mail")
    on_mirror(".replaced-MMM-Other")
    on_mirror("MMM-Other", new_js="")
    ai.start()
    assert sorted(os.listdir(paths.MM_MODULES_DIR)) == ["MMM-Mail", "MMM-Other"]
    assert os.listdir(os.path.join(paths.MM_MODULES_DIR, "MMM-Other")) == ["new.js"]
