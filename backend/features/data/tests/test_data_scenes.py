"""Scenes and the modules people have added."""

import pytest


def scene(scene_id=None, label="Morning", times=("0 6 * * *", "59 8 * * *"),
          modules=()):
    return {"sceneId": scene_id, "label": label, "fromCron": times[0],
            "toCron": times[1],
            "modules": [{"profileModuleId": m, "position": "top_left", "sort": i}
                        for i, m in enumerate(modules)]}


DEFAULT = (None, None)


@pytest.fixture
def clock(service, add_module):
    """The module `clock` added to person 2."""
    return service.profile_module_add(2, add_module("clock"), "region", {})


def dump(data_db):
    return list(data_db.connect().iterdump())


# --------------------------------------------------------------------------- #
# saving scenes
# --------------------------------------------------------------------------- #
def test_a_saved_scene_can_be_read_back(service, clock):
    [scene_id] = service.scenes_save(2, [scene(modules=[clock])])
    assert service.scenes_get(2)["scenes"] == [
        {"sceneId": scene_id, "profileId": 2, "label": "Morning",
         "fromCron": "0 6 * * *", "toCron": "59 8 * * *",
         "modules": [{"profileModuleId": clock, "position": "top_left", "sort": 0}]}]


def test_a_scene_keeps_its_number_after_saving(service, clock):
    [first] = service.scenes_save(2, [scene()])
    new, same = service.scenes_save(
        2, [scene(label="New"), scene(first, "Changed", modules=[clock])])
    assert same == first and new != first
    assert {s["sceneId"]: s["label"] for s in service.scenes_get(2)["scenes"]} == {
        first: "Changed", new: "New"}


def test_a_scene_missing_from_the_input_is_deleted(service):
    first, second = service.scenes_save(2, [scene(), scene()])
    service.scenes_save(2, [scene(second)])
    assert [s["sceneId"] for s in service.scenes_get(2)["scenes"]] == [second]
    service.scenes_save(2, [])
    assert service.scenes_get(2)["scenes"] == []


def test_saving_does_not_touch_scenes_of_another_profile(service):
    [other] = service.scenes_save(1, [scene(label="Other")])
    service.scenes_save(2, [])
    assert [s["sceneId"] for s in service.scenes_get(1)["scenes"]] == [other]


def test_modules_of_a_scene_are_replaced_and_sorted(service, clock):
    module_id = service.scenes_get(2)["profileModules"][0]["moduleId"]
    second = service.profile_module_add(2, module_id, "region", {})
    [scene_id] = service.scenes_save(2, [scene(modules=[clock, second])])
    changed = scene(scene_id, modules=[clock, second])
    changed["modules"][0]["sort"] = 5
    service.scenes_save(2, [changed])
    [saved] = service.scenes_get(2)["scenes"]
    assert [m["profileModuleId"] for m in saved["modules"]] == [second, clock]


def test_two_scenes_can_swap_which_one_is_the_default(service):
    a, b = service.scenes_save(2, [scene(times=DEFAULT), scene()])
    assert service.scenes_save(2, [scene(a), scene(b, times=DEFAULT)]) == [a, b]
    assert {s["sceneId"]: s["fromCron"] for s in service.scenes_get(2)["scenes"]} == {
        a: "0 6 * * *", b: None}
    # a new default scene can replace the old one as well
    service.scenes_save(2, [scene(times=DEFAULT), scene(a), scene(b)])


def test_two_scenes_without_times_are_refused(service, refused):
    refused("invalidInput", service.scenes_save, 2,
            [scene(times=DEFAULT), scene(times=DEFAULT)])


def test_one_wrong_scene_cancels_the_whole_save(service, refused, clock, data_db):
    [first] = service.scenes_save(2, [scene(modules=[clock])])
    before = dump(data_db)
    refused("notFound", service.scenes_save, 2,
            [scene(first, "Changed"), scene(label="New"), scene(modules=[999])])
    assert dump(data_db) == before


def test_a_module_of_another_profile_cannot_be_put_into_a_scene(service, refused, clock):
    refused("notFound", service.scenes_save, 1, [scene(modules=[clock])])


def test_a_scene_of_another_profile_cannot_be_saved(service, refused):
    [other] = service.scenes_save(1, [scene()])
    refused("notFound", service.scenes_save, 2, [scene(other)])


@pytest.mark.parametrize("change", [
    {"label": None},
    {"fromCron": None},
    {"toCron": None},
    {"fromCron": "whenever"},
    {"fromCron": "0 6 * *"},
    {"fromCron": "60 6 * * *"},
    {"fromCron": "0 6 0 * *"},
    {"fromCron": "0 6 * * 8"},
    {"fromCron": "0 6 * * 5-1"},
    {"fromCron": "*/0 6 * * *"},
    {"sceneId": "5"},
    {"modules": None},
    {"modules": [5]},
])
def test_a_wrong_scene_is_refused(service, refused, change):
    refused("invalidInput", service.scenes_save, 2, [{**scene(), **change}])


@pytest.mark.parametrize("change", [
    {"position": "nowhere"}, {"position": None}, {"sort": None}, {"sort": -1},
    {"sort": False}, {"sort": 0.0}, {"profileModuleId": None}])
def test_a_wrong_place_of_a_module_is_refused(service, refused, clock, change):
    wrong = scene(modules=[clock])
    wrong["modules"][0].update(change)
    refused("invalidInput", service.scenes_save, 2, [wrong])


@pytest.mark.parametrize("key", ["label", "fromCron", "toCron", "modules"])
def test_a_scene_with_a_missing_key_is_refused(service, refused, key):
    wrong = scene()
    del wrong[key]
    refused("invalidInput", service.scenes_save, 2, [wrong])


def test_the_same_scene_twice_is_refused(service, refused):
    [first] = service.scenes_save(2, [scene()])
    refused("invalidInput", service.scenes_save, 2, [scene(first), scene(first)])


@pytest.mark.parametrize("cron", ["*/15 0-23 1,15 * 1-5", "0 6 * * 7", "0 6 * * 0,6"])
def test_usual_cron_forms_are_accepted(service, cron):
    service.scenes_save(2, [scene(times=(cron, cron))])


@pytest.mark.parametrize("value", [None, {}, ["scene"]])
def test_scenes_must_be_a_list_of_objects(service, refused, value):
    refused("invalidInput", service.scenes_save, 2, value)


def test_an_unknown_profile_is_refused(service, refused):
    refused("notFound", service.scenes_get, 99)
    refused("notFound", service.scenes_save, 99, [])


# --------------------------------------------------------------------------- #
# modules of a profile
# --------------------------------------------------------------------------- #
@pytest.fixture
def mail(service, add_module):
    """A module with the required fields `host` and `port`."""
    module_id = add_module("MMM-Mail")
    service.catalog_save("MMM-Mail", fields=[
        {"key": "host", "required": True}, {"key": "port", "required": True},
        {"key": "folder"}])
    return module_id


def test_one_person_can_have_the_same_module_twice(service, mail):
    work = service.profile_module_add(2, mail, "region", {"host": "work", "port": 1})
    home = service.profile_module_add(2, mail, "region", {"host": "home", "port": 1})
    modules = service.scenes_get(2)["profileModules"]
    assert [(m["profileModuleId"], m["values"]["host"]) for m in modules] == [
        (work, "work"), (home, "home")]
    assert set(modules[0]) == {"profileModuleId", "profileId", "moduleId",
                               "moduleName", "placement", "values"}


@pytest.mark.parametrize("values", [
    {"host": "x"}, {"host": "x", "port": None}, {"host": " ", "port": 1},
    None, [], {"host": "x", "port": float("inf")}])
def test_required_fields_must_be_filled_in(service, refused, mail, values):
    refused("invalidInput", service.profile_module_add, 2, mail, "region", values)
    added = service.profile_module_add(2, mail, "region", {"host": "x", "port": 1})
    refused("invalidInput", service.profile_module_update, added, "region", values)
    assert service.scenes_get(2)["profileModules"][0]["values"] == {"host": "x", "port": 1}


def test_zero_and_false_count_as_filled_in(service, mail):
    service.profile_module_add(2, mail, "region", {"host": False, "port": 0})


def test_changing_settings_replaces_them(service, mail):
    added = service.profile_module_add(
        2, mail, "region", {"host": "x", "port": 1, "folder": "a", "extra": 1})
    service.profile_module_update(added, "overlay", {"host": "y", "port": 2})
    [module] = service.scenes_get(2)["profileModules"]
    assert module["values"] == {"host": "y", "port": 2}
    assert module["placement"] == "overlay"


def test_a_module_that_is_not_installed_cannot_be_added(service, refused, add_module):
    module_id = add_module("MMM-Store", "community")
    refused("moduleNotInstalled", service.profile_module_add, 2, module_id, "region", {})


def test_wrong_input_of_a_module_is_refused(service, refused, clock, add_module):
    module_id = add_module("other")
    refused("invalidInput", service.profile_module_add, 2, module_id, "wall", {})
    refused("notFound", service.profile_module_add, 2, 999, "region", {})
    refused("notFound", service.profile_module_add, 99, module_id, "region", {})
    refused("notFound", service.profile_module_update, 999, "region", {})
    refused("notFound", service.profile_module_remove, 999)


def test_removing_a_module_takes_it_out_of_scenes_of_that_person_only(service, clock):
    module_id = service.scenes_get(2)["profileModules"][0]["moduleId"]
    other = service.profile_module_add(1, module_id, "region", {})
    service.scenes_save(1, [scene(modules=[other])])
    service.scenes_save(2, [scene(modules=[clock])])
    service.profile_module_remove(clock)
    mine, others = service.scenes_get(2), service.scenes_get(1)
    assert mine["profileModules"] == [] and mine["scenes"][0]["modules"] == []
    assert len(others["profileModules"]) == len(others["scenes"][0]["modules"]) == 1


# --------------------------------------------------------------------------- #
# what the mirror gets
# --------------------------------------------------------------------------- #
def test_the_mirror_gets_all_profiles_but_only_installed_modules(service, add_module, clock):
    mail = service.profile_module_add(1, add_module("MMM-Mail"), "region", {})
    service.scenes_save(1, [scene(modules=[mail])])
    service.scenes_save(2, [scene(modules=[clock])])
    everything = service.scenes_for_mirror()
    assert [s["profileId"] for s in everything["scenes"]] == [1, 2]
    assert len(everything["profileModules"]) == 2

    service.modules_on_disk(["clock"])
    everything = service.scenes_for_mirror()
    assert [len(s["modules"]) for s in everything["scenes"]] == [0, 1]
    assert [m["moduleName"] for m in everything["profileModules"]] == ["clock"]
