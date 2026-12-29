"""Import of the module store into the catalog."""

import json

import pytest

META = {
    "name": {"en": "Weather One Call", "cs": "Počasí One Call"},
    "description": {"en": "Forecasts.", "cs": "Předpověď."},
    "screenshots": ["screenshots/a.png", "../../escape.png", "screenshots/b.png"],
    "tags": ["weather", "forecast", "weather", 5],
    "wizard": [
        {"key": "apikey", "label": {"en": "API key", "cs": "API klíč"},
         "type": "password", "required": True,
         "help": {"en": "Sign up.", "cs": "Zaregistruj se."}},
        {"key": "units", "label": "Units", "type": "select", "default": "metric",
         "options": ["metric", {"value": 2, "label": {"cs": "Dva"}}]},
        {"key": "list", "default": ["a"]},
        {"key": "units", "label": "The same key again"},
        "nonsense",
    ],
}
UPSTREAM = {"MMM-One": {"url": "https://github.com/x/MMM-One", "maintainer": "x",
                        "stars": 15, "category": "Weather", "image": "w.webp"}}


@pytest.fixture
def store(service, tmp_path, monkeypatch):
    """`store({name: meta}, upstream)` imports a store with these modules."""
    from features.data import store_import
    monkeypatch.setenv("MIRROR_MODULE_ASSETS", str(tmp_path / "assets"))
    (tmp_path / "escape.png").write_bytes(b"secret")
    runs = []

    def run(modules, upstream=UPSTREAM, **options):
        runs.append(1)
        root = tmp_path / f"store{len(runs)}"
        (root / "modules").mkdir(parents=True)
        (root / "escape.png").write_bytes(b"secret")
        for name, meta in modules.items():
            folder = root / "modules" / name
            (folder / "screenshots").mkdir(parents=True)
            for picture in "ab":
                (folder / "screenshots" / f"{picture}.png").write_bytes(b"png")
            (folder / "mm-store.json").write_text(
                meta if isinstance(meta, str) else json.dumps(meta), encoding="utf-8")
        return store_import.import_store(str(root), upstream, **options)
    return run


def detail(service, name):
    [module] = [m for m in service.catalog_list(0, 100)["modules"]
                if m["moduleName"] == name]
    return service.catalog_get(module["moduleId"])


def test_a_module_is_imported_with_everything(service, store, tmp_path):
    assert store({"MMM-One": META})["imported"] == 1
    module = detail(service, "MMM-One")
    assert (module["label"], module["description"], module["source"], module["installed"]) == (
        "Počasí One Call", "Předpověď.", "community", False)
    assert (module["repoUrl"], module["maintainer"], module["stars"], module["category"]) == (
        "https://github.com/x/MMM-One", "x", 15, "Weather")
    assert module["tags"] == ["forecast", "weather"]
    assert module["images"] == ["MMM-One.png", "MMM-One-2.png",
                                "https://modules.magicmirror.builders/images/w.webp"]
    assert sorted(p.name for p in (tmp_path / "assets").iterdir()) == [
        "MMM-One-2.png", "MMM-One.png"]
    api_key, units, plain = module["fields"]
    assert (api_key["label"], api_key["required"], api_key["fieldType"], api_key["help"]) == (
        "API klíč", True, "password", "Zaregistruj se.")
    assert (units["label"], units["placeholder"]) == ("Units", "metric")
    assert units["options"] == [{"value": "metric", "label": "metric"},
                                {"value": "2", "label": "Dva"}]
    assert (plain["placeholder"], plain["options"]) == ('["a"]', None)


def test_a_second_import_changes_nothing(store, data_db):
    store({"MMM-One": META, "MMM-Two": META})
    before = list(data_db.connect().iterdump())
    store({"MMM-One": META, "MMM-Two": META})
    assert list(data_db.connect().iterdump()) == before


def test_an_import_without_upstream_keeps_the_address(service, store):
    store({"MMM-One": META})
    assert store({"MMM-One": META}, {})["withoutAddress"] == 0
    module = detail(service, "MMM-One")
    assert module["repoUrl"] and module["images"][-1].startswith("https://")


def test_an_installed_module_stays_installed_and_gets_new_texts(service, store):
    store({"MMM-One": META})
    service.modules_on_disk(["MMM-One"])
    store({"MMM-One": {**META, "name": "Nový název"}})
    module = detail(service, "MMM-One")
    assert (module["source"], module["installed"], module["label"]) == (
        "installed", True, "Nový název")


@pytest.mark.parametrize("source", ["custom", "ai"])
def test_our_own_modules_are_left_alone(service, store, add_module, source):
    module_id = add_module("MMM-One", source, labelCs="Naše")
    assert store({"MMM-One": META})["skipped"] == 1
    assert service.catalog_get(module_id)["label"] == "Naše"


def test_a_store_module_edited_in_the_workshop_is_left_alone(service, store, data_db):
    store({"MMM-One": META})
    module_id = data_db.one("SELECT id FROM module_catalog WHERE moduleName = 'MMM-One'")[0]
    session_id = service.ai_session_create("MMM-One", "", module_id)
    service.catalog_save("MMM-One", "Upravené", session_id=session_id)
    store({"MMM-One": META})
    assert detail(service, "MMM-One")["label"] == "Upravené"


def test_a_module_gone_from_the_store_is_removed_unless_somebody_has_it(service, store):
    store({"MMM-One": META, "MMM-Used": META, "MMM-Gone": META})
    service.modules_on_disk(["MMM-Used"])
    used = detail(service, "MMM-Used")["moduleId"]
    service.profile_module_add(2, used, "region", {"apikey": "x"})
    service.modules_on_disk([])   # missing from the disk for a while
    assert store({"MMM-One": META}, keep_stale=True)["removed"] == 0
    assert store({"MMM-One": META})["removed"] == 1
    assert [m["moduleName"] for m in service.catalog_list(0, 10)["modules"]] == [
        "MMM-One", "MMM-Used"]
    assert service.scenes_get(2)["profileModules"][0]["values"] == {"apikey": "x"}


def test_a_broken_file_does_not_stop_the_import(service, store):
    counts = store({"MMM-Bad": "{", "MMM-List": "[]", "MMM-One": META})
    assert (counts["invalid"], counts["imported"]) == (2, 1)


def test_the_best_of_several_forks_is_used():
    from features.data.store_import import best_by_name
    best = best_by_name([
        {"name": "a", "stars": 99, "isArchived": True, "url": "old"},
        {"name": "a", "stars": 1, "url": "few"}, {"name": "a", "stars": 5, "url": "many"},
        {"name": "a", "url": "none"}, {"url": "without a name"}])
    assert {name: e["url"] for name, e in best.items()} == {"a": "many"}
