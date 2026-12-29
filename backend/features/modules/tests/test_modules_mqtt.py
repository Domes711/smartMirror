"""Messages of `modules`, compared with the workflows."""

import os

import pytest

from features.modules.mqtt import ModulesMqtt
from shared import paths, systemctl, topics
from shared.bus import Bus, BusError
from shared.tests import workflows
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

STATE = topics.state("modules")
MAIL = topics.state("modules", "install/MMM-Mail")
URL = "https://github.com/x/MMM-Mail"


def add_folder(name, parent="modules", **files):
    folder = os.path.join(paths.MAGICMIRROR_DIR, parent, name)
    os.makedirs(folder)
    for file, text in files.items():
        with open(os.path.join(folder, file.replace("_", ".")), "w") as f:
            f.write(text)
    return folder


@pytest.fixture
def broker(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGICMIRROR_DIR", str(tmp_path / "mirror"))
    monkeypatch.setenv("MIRROR_MODULE_ASSETS", str(tmp_path / "assets"))
    add_folder("clock", "defaultmodules")
    os.makedirs(paths.MM_MODULES_DIR)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "MMM-Mail.png").write_bytes(b"\x89PNG")
    return FakeBroker()


@pytest.fixture(autouse=True)
def tools(monkeypatch):
    """git and npm that work, until a test says otherwise."""
    class Tools:
        git, npm = (0, ""), (0, "")
        cloned = []

        def clone(self, url, dest):
            self.cloned.append(url)
            os.makedirs(dest)
            open(os.path.join(dest, "package.json"), "w").close()
            return self.git
    tools = Tools()
    tools.cloned = []
    monkeypatch.setattr(systemctl, "git_clone", tools.clone)
    monkeypatch.setattr(systemctl, "npm_install", lambda _path: tools.npm)
    return tools


@pytest.fixture
def modules(broker):
    feature = ModulesMqtt(Bus("modules", connection=broker.connection))
    yield feature
    feature.bus.stop()


@pytest.fixture
def running(modules, broker):
    modules.start()
    broker.settle()
    return modules


@pytest.fixture
def data(broker):
    """Knows module 42, and refuses what a test puts into `error`."""
    bus = Bus("data", connection=broker.connection)
    bus.module = {"moduleId": 42, "moduleName": "MMM-Mail", "repoUrl": URL}
    bus.error = None

    def answer(result):
        def handler(_payload):
            if bus.error:
                raise bus.error
            return result
        return handler
    bus.on_command("catalog-get", lambda p: answer(bus.module)(p))
    bus.on_command("module-uninstall", answer({"moduleName": "MMM-Mail"}))
    bus.start()
    yield bus
    bus.stop()


def send(broker, name, **payload):
    broker.publish(topics.command("modules", name), {"requestId": f"r-{name}", **payload})
    broker.settle()
    return broker.payloads(topics.result("modules", name))[-1]


def folders():
    return sorted(os.listdir(paths.MM_MODULES_DIR))


# --------------------------------------------------------------------------- #
# workflows
# --------------------------------------------------------------------------- #
def test_workflow_boot(modules, broker):
    add_folder("MMM-Mail")
    replay(broker, "boot", feature="modules", start=modules.start)


def test_workflow_picture(running, broker):
    replay(broker, "asset", feature="modules")


def test_workflow_description(running, broker):
    add_folder("MMM-Mail", README_md="# Mail")
    replay(broker, "desc", feature="modules")
    assert broker.payloads(topics.result("modules", "description"))[0]["markdown"] == "# Mail"


@pytest.mark.parametrize("variant", ["success", "another profile uses it"])
def test_workflow_uninstall(running, broker, variant):
    add_folder("MMM-Mail")
    replay(broker, "uninst", variant, feature="modules")
    assert folders() == ([] if variant == "success" else ["MMM-Mail"])


@pytest.mark.parametrize("variant,npm", [("success", (0, "")), ("the installation fails", (1, "no"))])
def test_workflow_install(running, broker, data, tools, variant, npm):
    """The workflow shows only one step of the progress, so it is compared by
    message and not replayed."""
    tools.npm = npm
    send(broker, "install", moduleId=42)
    steps = broker.payloads(MAIL)
    assert [(s["status"], s.get("phase")) for s in steps[:2]] == [
        ("running", "clone"), ("running", "npm")]
    examples = [m["data"] for w, v, _, m in workflows.messages()
                if (w, v, m["topic"]) == ("inst", variant, MAIL)]
    assert workflows.differences(MAIL, examples[0], steps[1]) == []
    assert workflows.differences(MAIL, {**examples[1], "error": "failed"}
                                 if "error" in examples[1] else examples[1], steps[2]) == []
    if variant == "success":
        assert folders() == ["MMM-Mail"]
        assert broker.payloads(STATE)[-1] == {"installed": ["MMM-Mail", "clock"]}
        assert broker.topics().index(STATE, broker.topics().index(MAIL)) > broker.topics().index(MAIL)
    else:
        assert folders() == []
        assert len(broker.payloads(STATE)) == 1     # nothing changed on the disk


# --------------------------------------------------------------------------- #
# installing
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("module,error", [
    ({"repoUrl": "file:///etc/passwd"}, "invalidInput"),
    ({"repoUrl": "https://github.com.evil.org/a/b"}, "invalidInput"),
    ({"repoUrl": "https://github.com/a/b --upload-pack=x"}, "invalidInput"),
    ({"repoUrl": "http://github.com/a/b"}, "invalidInput"),
    ({"repoUrl": None}, "invalidInput"),
    ({"moduleName": "clock"}, "nameTaken")])
def test_what_cannot_be_installed_still_begins_with_running(running, broker, data, tools, module, error):
    data.module.update(module)
    send(broker, "install", moduleId=42)
    steps = broker.payloads(topics.state("modules", f"install/{data.module['moduleName']}"))
    assert [s["status"] for s in steps] == ["running", "error"]
    assert steps[1]["error"] == error
    assert tools.cloned == []


@pytest.mark.parametrize("name", ["../escape", "..", ".hidden", ""])
def test_a_name_never_leads_out_of_the_folder(running, broker, data, tools, name):
    data.module["moduleName"] = name
    send(broker, "install", moduleId=42)
    assert tools.cloned == [] and folders() == []


def test_nothing_is_installed_without_data(running, broker, data, tools):
    data.error = BusError("notFound")
    assert send(broker, "install", moduleId=1)["error"] == "notFound"
    assert tools.cloned == []


def test_a_failed_download_leaves_nothing_and_can_be_repeated(running, broker, data, tools):
    tools.git = (128, "fatal")
    send(broker, "install", moduleId=42)
    assert broker.payloads(MAIL)[-1] == {"status": "error", "error": "failed"}
    assert folders() == []
    tools.git = (0, "")
    broker.publish(topics.command("modules", "install"), {"moduleId": 42})
    broker.settle()
    assert broker.payloads(MAIL)[-1]["status"] == "done"


def test_the_same_module_is_not_installed_twice_at_once(running, broker, data, tools, monkeypatch):
    seen = []

    def npm(_path):
        seen.append(folders())      # not complete, so under another name
        running.modules.install("MMM-Mail", URL)
        return 0, ""
    monkeypatch.setattr(systemctl, "npm_install", npm)
    send(broker, "install", moduleId=42)
    assert len(tools.cloned) == 1
    assert seen == [[".installing-MMM-Mail"]]


def test_after_a_crash_the_rest_is_cleaned_and_reported(modules, broker):
    for name in (".installing-MMM-Mail", ".removing-MMM-Old", "MMM-Good"):
        add_folder(name)
    modules.start()
    broker.settle()
    assert folders() == ["MMM-Good"]
    assert broker.payloads(MAIL) == [{"status": "error", "error": "failed"}]
    assert broker.payloads(STATE) == [{"installed": ["MMM-Good", "clock"]}]


# --------------------------------------------------------------------------- #
# the rest
# --------------------------------------------------------------------------- #
def test_the_list_has_only_modules(modules, broker):
    for name in ("default", "node_modules", ".git"):
        add_folder(name)
    modules.start()
    broker.settle()
    assert broker.payloads(STATE) == [{"installed": ["clock"]}]


def test_uninstalling_what_is_not_there_is_fine(running, broker, data):
    assert send(broker, "uninstall", moduleId=42, profileId=2)["status"] == "done"


def test_a_folder_that_cannot_be_deleted_stays_installed(running, broker, data, monkeypatch):
    add_folder("MMM-Mail")
    monkeypatch.setattr("features.modules.disk.os.rename",
                        lambda *_: (_ for _ in ()).throw(PermissionError()))
    assert send(broker, "uninstall", moduleId=42, profileId=2)["error"] == "failed"
    assert folders() == ["MMM-Mail"]


def test_without_a_readme_the_description_is_empty(running, broker, data):
    add_folder("MMM-Mail")
    answer = send(broker, "description", moduleId=42)
    assert (answer["markdown"], answer["baseUrl"]) == ("", "")


@pytest.mark.parametrize("file,error", [
    ("../secret.png", "invalidInput"), ("/etc/passwd", "invalidInput"), ("a/b.png", "invalidInput"),
    ("x.svg", "invalidInput"), (".hidden.png", "invalidInput"), (None, "invalidInput"),
    ("missing.png", "notFound")])
def test_only_pictures_from_the_folder(running, broker, file, error):
    assert send(broker, "asset-get", file=file)["error"] == error


def test_a_change_made_by_somebody_else_is_reported_when_it_lasts(running, broker):
    add_folder("MMM-New")
    running.modules.watch()
    assert len(broker.payloads(STATE)) == 1     # it can be only half of a change
    running.modules.watch()
    running.modules.watch()
    broker.settle()
    assert broker.payloads(STATE)[1:] == [{"installed": ["MMM-New", "clock"]}]
