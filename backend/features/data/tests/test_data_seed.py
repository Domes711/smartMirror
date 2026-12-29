"""First start and the modules shipped with the project."""

import pytest


@pytest.fixture
def seed(data_db, monkeypatch):
    from features.data import seed, service
    monkeypatch.setattr(service.sys_config, "language", lambda: "cs")
    data_db.init()
    return seed


@pytest.fixture
def rules():
    from features.data import service
    return service


def dump(data_db):
    return list(data_db.connect().iterdump())


def module_id(data_db, name):
    return data_db.one("SELECT id FROM module_catalog WHERE moduleName = ?", (name,))[0]


def test_a_new_mirror_shows_a_clock(seed, rules):
    seed.run()
    [profile] = rules.profile_list()
    assert (profile["name"], profile["isDefault"]) == ("Výchozí", True)
    mirror = rules.scenes_for_mirror()
    [scene], [module] = mirror["scenes"], mirror["profileModules"]
    assert module["moduleName"] == "clock"
    assert (scene["label"], scene["fromCron"], scene["toCron"]) == ("Celý den", None, None)
    assert scene["modules"] == [{"profileModuleId": module["profileModuleId"],
                                 "position": "top_left", "sort": 0}]


def test_all_shipped_modules_are_installed(seed, rules):
    seed.run()
    result = rules.catalog_list(0, 100, installed=True)
    assert {m["moduleName"] for m in result["modules"]} == set(seed.SHIPPED)
    assert all(m["installed"] for m in result["modules"])


def test_a_second_start_changes_nothing(seed, data_db):
    seed.run()
    before = dump(data_db)
    seed.run()
    assert dump(data_db) == before


def test_what_people_changed_survives_a_start(seed, rules, data_db):
    seed.run()
    rules.profile_update(1, "Host")
    rules.scenes_save(1, [])
    mail = rules.profile_module_add(1, module_id(data_db, "MMM-Mail"), "region",
                                    {"host": "h", "user": "u", "password": "p"})
    before = dump(data_db)
    seed.run()
    assert dump(data_db) == before
    assert mail in [m["profileModuleId"] for m in rules.scenes_get(1)["profileModules"]]


def test_a_change_of_the_list_reaches_the_database_and_keeps_the_ids(
        seed, rules, data_db, monkeypatch):
    seed.run()
    before = module_id(data_db, "clock")
    monkeypatch.setitem(seed.SHIPPED, "clock", ("Čas", [seed._field("zone", "Pásmo")]))
    seed.run()
    detail = rules.catalog_get(before)
    assert detail["label"] == "Čas" and [f["key"] for f in detail["fields"]] == ["zone"]
    assert [m["profileModuleId"] for m in rules.scenes_get(1)["profileModules"]] == [1]


def test_a_shipped_module_edited_in_the_workshop_keeps_the_edits(seed, rules, data_db):
    seed.run()
    clock = data_db.one("SELECT id FROM module_catalog WHERE moduleName = 'clock'")[0]
    session_id = rules.ai_session_create("clock", "", clock)
    rules.catalog_save("clock", "Moje hodiny", session_id=session_id,
                       fields=[{"key": "color"}])
    seed.run()
    detail = rules.catalog_get(module_id(data_db, "clock"))
    assert detail["label"] == "Moje hodiny"
    assert [f["key"] for f in detail["fields"]] == ["color"]


def test_a_failed_start_leaves_an_empty_database(seed, data_db, monkeypatch):
    def fail(_profile_id):
        raise RuntimeError
    before = dump(data_db)
    monkeypatch.setattr(seed, "_add_first_scene", fail)
    with pytest.raises(RuntimeError):
        seed.run()
    assert dump(data_db) == before
