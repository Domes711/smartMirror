"""The catalog: browsing, installing, uninstalling and the AI workshop."""

import logging

import pytest


def names(result):
    return [m["moduleName"] for m in result["modules"]]


def state(data_db, module_id):
    return tuple(data_db.one(
        "SELECT source, installedAt IS NOT NULL FROM module_catalog WHERE id = ?",
        (module_id,)))


# --------------------------------------------------------------------------- #
# browsing
# --------------------------------------------------------------------------- #
def test_the_list_is_sorted_by_name_ignoring_case_and_paged(service, add_module):
    for name in ("banana", "Cherry", "apple", "Date"):
        add_module(name, "community")
    assert names(service.catalog_list(0, 10)) == ["apple", "banana", "Cherry", "Date"]
    page = service.catalog_list(1, 2)
    assert names(page) == ["banana", "Cherry"] and page["total"] == 4


def test_shipped_modules_are_only_in_the_list_of_installed_ones(service, add_module):
    add_module("clock", "custom")
    add_module("MMM-Mail", "installed")
    add_module("MMM-Store", "community")
    assert names(service.catalog_list(0, 10)) == ["MMM-Mail", "MMM-Store"]
    assert names(service.catalog_list(0, 10, installed=True)) == ["clock", "MMM-Mail"]


@pytest.mark.parametrize("search", [
    "mmm-tr", "ČASY", " časy ", "timeta", "odjezdy", "Departures", "doprav"])
def test_search_looks_everywhere_and_ignores_case(service, add_module, data_db, search):
    module_id = add_module(
        "MMM-Transit", "community", labelCs="Časy tramvají", labelEn="Timetable",
        descriptionCs="Odjezdy", descriptionEn="departures")
    add_module("MMM-Other", "community")
    with data_db.tx() as conn:
        conn.execute("INSERT INTO module_tags VALUES (?, 'Doprava')", (module_id,))
    result = service.catalog_list(0, 10, search=search)
    assert names(result) == ["MMM-Transit"] and result["total"] == 1


@pytest.mark.parametrize("search", ["%", "_", "'"])
def test_special_characters_in_search_have_no_meaning(service, add_module, search):
    add_module("MMM-Mail", "community")
    assert service.catalog_list(0, 10, search=search)["total"] == 0


def test_a_tag_must_match_exactly(service, add_module, data_db):
    module_id = add_module("MMM-Mail", "community")
    with data_db.tx() as conn:
        conn.execute("INSERT INTO module_tags VALUES (?, 'mail')", (module_id,))
    assert service.catalog_list(0, 10, tag="mail")["total"] == 1
    assert service.catalog_list(0, 10, tag="mai")["total"] == 0


@pytest.mark.parametrize("args", [
    (-1, 10), (0, 0), (None, 10), (0, "10"), (False, 10), (0, 10, None),
    (0, 10, "", 5), (0, 10, "", "", 1)])
def test_a_wrong_page_is_refused(service, refused, args):
    refused("invalidInput", service.catalog_list, *args)


def test_listing_does_not_run_one_query_per_module(service, add_module, data_db):
    def queries():
        seen = []
        data_db.connect().set_trace_callback(seen.append)
        service.catalog_list(0, 100)
        data_db.connect().set_trace_callback(None)
        return len(seen)

    add_module("first", "community")
    with_one = queries()
    for i in range(50):
        add_module(f"MMM-{i}", "community")
    assert queries() == with_one


def test_screenshots_come_before_images_from_the_internet(service, add_module, data_db):
    module_id = add_module("MMM-Mail", "community")
    assert service.catalog_list(0, 10)["modules"][0]["image"] is None
    with data_db.tx() as conn:
        conn.execute("INSERT INTO module_images(moduleId, url) VALUES (?, 'https://a')", (module_id,))
    assert service.catalog_list(0, 10)["modules"][0]["image"] == "https://a"
    with data_db.tx() as conn:
        for path, sort in (("2.png", 1), ("1.png", 0)):
            conn.execute("INSERT INTO module_screenshots(moduleId, assetPath, sort) "
                         "VALUES (?, ?, ?)", (module_id, path, sort))
    assert service.catalog_list(0, 10)["modules"][0]["image"] == "1.png"
    assert service.catalog_get(module_id)["images"] == ["1.png", "2.png", "https://a"]


def test_texts_are_in_the_language_of_the_mirror(service, add_module, monkeypatch):
    both = add_module("both", labelCs="Pošta", labelEn="Mail", descriptionEn="Only English")
    none = add_module("none")
    assert service.catalog_get(both)["label"] == "Pošta"
    assert service.catalog_get(both)["description"] == "Only English"
    assert service.catalog_get(none)["label"] == "none"
    monkeypatch.setattr(service.sys_config, "language", lambda: "en")
    assert service.catalog_get(both)["label"] == "Mail"


def test_the_detail_says_who_uses_the_module(service, refused, add_module):
    module_id = add_module("MMM-Mail", repoUrl="https://x")
    for profile_id in (2, 1, 2):
        service.profile_module_add(profile_id, module_id, "region", {})
    detail = service.catalog_get(module_id)
    assert detail["usedBy"] == [1, 2]
    assert (detail["repoUrl"], detail["installed"], detail["sessionId"]) == ("https://x", True, None)
    refused("notFound", service.catalog_get, 999)


# --------------------------------------------------------------------------- #
# the report of the `modules` feature
# --------------------------------------------------------------------------- #
def test_a_module_that_appeared_on_disk_becomes_installed(service, add_module, data_db):
    module_id = add_module("MMM-Mail", "community")
    assert service.modules_on_disk(["MMM-Mail"]) is True
    assert state(data_db, module_id) == ("installed", 1)
    assert service.modules_on_disk(["MMM-Mail"]) is False


def test_a_module_missing_from_disk_is_not_installed(service, add_module, data_db):
    store, ai, shipped = (add_module(n, n) for n in ("installed", "ai", "custom"))
    assert service.modules_on_disk([]) is True
    assert state(data_db, store) == ("community", 0)
    assert state(data_db, ai) == ("ai", 0)
    assert state(data_db, shipped) == ("custom", 1)


def test_an_empty_report_deletes_no_settings_and_no_scenes(service, add_module, data_db):
    added = service.profile_module_add(2, add_module("MMM-Mail"), "region", {"password": "x"})
    service.scenes_save(2, [{
        "label": "", "fromCron": None, "toCron": None,
        "modules": [{"profileModuleId": added, "position": "top_left", "sort": 0}]}])
    before = service.scenes_get(2)
    service.modules_on_disk([])
    assert service.scenes_get(2) == before
    service.modules_on_disk(["MMM-Mail"])
    assert service.scenes_for_mirror() == before


def test_an_unknown_folder_is_only_logged(service, data_db, caplog):
    with caplog.at_level(logging.WARNING):
        assert service.modules_on_disk(["MMM-Mine"]) is False
    assert "MMM-Mine" in caplog.text
    assert data_db.one("SELECT COUNT(*) FROM module_catalog")[0] == 0


@pytest.mark.parametrize("report", [None, "clock", [1]])
def test_a_wrong_report_changes_nothing(service, refused, add_module, data_db, report):
    module_id = add_module("MMM-Mail")
    refused("invalidInput", service.modules_on_disk, report)
    assert state(data_db, module_id) == ("installed", 1)


# --------------------------------------------------------------------------- #
# uninstalling
# --------------------------------------------------------------------------- #
def test_uninstalling_a_module_somebody_else_uses_is_refused(service, add_module, data_db):
    module_id = add_module("MMM-Mail", repoUrl="https://x")
    for profile_id in (1, 2):
        service.profile_module_add(profile_id, module_id, "region", {})
    before = list(data_db.connect().iterdump())
    with pytest.raises(service.DataError) as error:
        service.module_uninstall(module_id, 2)
    assert (error.value.code, error.value.details) == ("moduleInUse", {"profileIds": [1]})
    assert list(data_db.connect().iterdump()) == before


def test_uninstalling_removes_every_copy_and_keeps_a_store_module(service, add_module):
    module_id = add_module("MMM-Mail", repoUrl="https://x")
    for _ in range(2):
        service.profile_module_add(2, module_id, "region", {})
    assert service.module_uninstall(module_id, 2) == "MMM-Mail"
    assert service.scenes_get(2)["profileModules"] == []
    assert service.catalog_get(module_id)["moduleName"] == "MMM-Mail"


def test_a_module_that_cannot_be_downloaded_again_leaves_the_catalog(
        service, refused, add_module):
    module_id = add_module("MMM-Mine", "ai")
    service.module_uninstall(module_id, 2)
    refused("notFound", service.catalog_get, module_id)


def test_wrong_uninstalls_are_refused(service, refused, add_module):
    shipped = add_module("clock", "custom")
    refused("invalidInput", service.module_uninstall, shipped, 2)
    refused("notFound", service.module_uninstall, 999, 2)
    refused("notFound", service.module_uninstall, shipped, 99)
    assert service.catalog_get(shipped)


# --------------------------------------------------------------------------- #
# saving from the AI workshop
# --------------------------------------------------------------------------- #
def test_a_new_module_is_written_as_installed(service, data_db):
    session_id = service.ai_session_create("MMM-Pocasi-doma", "")
    module_id = service.catalog_save(
        "MMM-Pocasi-doma", "Počasí doma", "Teplota", session_id,
        [{"key": "apiKey", "label": "API key", "required": True},
         {"key": "unit", "fieldType": "select", "options": [{"value": "C"}]}])
    detail = service.catalog_get(module_id)
    assert state(data_db, module_id) == ("ai", 1)
    assert (detail["label"], detail["description"], detail["sessionId"]) == (
        "Počasí doma", "Teplota", session_id)
    assert detail["fields"] == [
        {"key": "apiKey", "label": "API key", "required": True, "fieldType": "text",
         "placeholder": "", "help": "", "options": None},
        {"key": "unit", "label": "unit", "required": False, "fieldType": "select",
         "placeholder": "", "help": "", "options": [{"value": "C"}]}]


def test_an_edited_store_module_keeps_its_name_address_and_author(service, add_module, data_db):
    module_id = add_module("MMM-Mail", labelCs="Pošta", labelEn="Mail",
                           repoUrl="https://x", maintainer="Somebody", stars=5)
    service.catalog_save("MMM-Mail", fields=[{"key": "host"}])
    assert service.catalog_save("MMM-Mail", description="Nový popis") == module_id
    row = data_db.one("SELECT * FROM module_catalog WHERE id = ?", (module_id,))
    assert (row["labelCs"], row["labelEn"], row["repoUrl"], row["maintainer"],
            row["stars"], row["source"], row["descriptionCs"]) == (
        "Pošta", "Mail", "https://x", "Somebody", 5, "installed", "Nový popis")
    assert [f["key"] for f in service.catalog_get(module_id)["fields"]] == ["host"]


def test_sending_only_the_conversation_connects_it_and_changes_nothing_else(
        service, refused, add_module, data_db):
    module_id = add_module("MMM-Mail", "community", labelCs="Pošta")
    session_id = service.ai_session_create("MMM-Mail", "", module_id)
    before = dict(data_db.one("SELECT * FROM module_catalog"))
    assert service.catalog_save("MMM-Mail", session_id=session_id) == module_id
    assert dict(data_db.one("SELECT * FROM module_catalog")) == {
        **before, "aiModuleSessionId": session_id}
    refused("notFound", service.catalog_save, "MMM-Unknown", session_id=session_id)


@pytest.mark.parametrize("code,values", [
    ("invalidInput", {"label": 5}),
    ("invalidInput", {"fields": "host"}),
    ("invalidInput", {"fields": [{"label": "No key"}]}),
    ("invalidInput", {"fields": [{"key": "a"}, {"key": "a"}]}),
    ("invalidInput", {"fields": [{"key": "a", "required": 1}]}),
    ("invalidInput", {"fields": [{"key": "a", "options": "x"}]}),
    ("notFound", {"label": "x", "session_id": 99}),
])
def test_a_wrong_module_is_not_saved(service, refused, data_db, code, values):
    refused(code, service.catalog_save, "MMM-New", **values)
    assert data_db.one("SELECT COUNT(*) FROM module_catalog")[0] == 0
