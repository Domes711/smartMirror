"""Profiles: names, the default one and deleting."""

import pytest


def names(service):
    return [p["name"] for p in service.profile_list()]


def test_the_list_has_the_default_profile_first(service):
    service.profile_create("Adam")
    profiles = service.profile_list()
    assert [p["name"] for p in profiles] == ["Výchozí", "Adam", "Domesek"]
    assert [p["isDefault"] for p in profiles] == [True, False, False]
    assert set(profiles[0]) == {"profileId", "name", "isDefault", "createdAt"}


def test_creating_returns_the_number_and_trims_the_name(service):
    profile_id = service.profile_create("  Eva ")
    assert {"profileId": profile_id, "name": "Eva"}.items() <= next(
        p for p in service.profile_list() if p["name"] == "Eva").items()


@pytest.mark.parametrize("name", ["", "   ", None, 5])
def test_an_empty_name_is_refused(service, refused, name):
    refused("invalidInput", service.profile_create, name)
    refused("invalidInput", service.profile_update, 2, name)
    assert names(service) == ["Výchozí", "Domesek"]


def test_a_taken_name_is_refused(service, refused):
    refused("nameTaken", service.profile_create, " Domesek ")
    refused("nameTaken", service.profile_update, 1, "Domesek")
    assert names(service) == ["Výchozí", "Domesek"]


def test_renaming_keeps_the_number_and_the_settings(service):
    service.config_save("display", {"brightnessDay": 60}, 2)
    service.profile_update(2, "Dominik")
    assert names(service) == ["Výchozí", "Dominik"]
    assert service.config_get("display", 2)["brightnessDay"] == 60


def test_renaming_to_the_same_name_is_fine(service):
    service.profile_update(2, "Domesek")


def test_the_default_profile_can_be_renamed(service):
    service.profile_update(1, "Host")
    assert service.profile_list()[0]["isDefault"] is True


def test_the_default_profile_cannot_be_deleted(service, refused):
    refused("defaultProfile", service.profile_delete, 1)
    assert names(service) == ["Výchozí", "Domesek"]


def test_deleting_removes_the_settings_and_messages_of_that_person_only(service, data_db):
    for profile_id in (1, 2):
        service.config_save("display", {"brightnessDay": 60}, profile_id)
        service.config_save("core", {"dimTimeoutS": 20}, profile_id)
        service.message_add(profile_id, "Hello", 60)
    service.profile_delete(2)
    assert names(service) == ["Výchozí"]
    for table in ("display_config", "core_config", "messages"):
        owners = [r[0] for r in data_db.query(f"SELECT profileId FROM {table}")]
        assert owners == [1], table


@pytest.mark.parametrize("code,profile_id", [
    ("notFound", 99), ("invalidInput", None), ("invalidInput", "2"),
    ("invalidInput", True), ("invalidInput", 0), ("invalidInput", 2 ** 64)])
def test_an_unknown_profile_is_refused(service, refused, code, profile_id):
    refused(code, service.profile_update, profile_id, "Eva")
    refused(code, service.profile_delete, profile_id)
