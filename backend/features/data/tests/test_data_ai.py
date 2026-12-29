"""Conversations of the AI workshop."""

import pytest


@pytest.fixture
def session_id(service):
    return service.ai_session_create(" MMM-Pocasi-doma ", "Teplota doma")


def test_a_new_conversation_is_a_draft(service, session_id):
    assert service.ai_session_get(session_id) == {
        "sessionId": session_id, "name": "MMM-Pocasi-doma",
        "description": "Teplota doma", "status": "draft",
        "claudeSessionId": None, "messages": []}


def test_the_list_is_without_messages_the_newest_first(service, session_id):
    service.ai_message_add(session_id, "user", "Hello")
    newer = service.ai_session_create("MMM-Newer", "")
    sessions = service.ai_session_list()
    assert [s["sessionId"] for s in sessions] == [newer, session_id]
    assert set(sessions[0]) == {"sessionId", "name", "description", "status"}


def test_messages_are_the_oldest_first_and_do_not_change_the_description(service, session_id):
    service.ai_message_add(session_id, "user", "Add humidity")
    service.ai_message_add(session_id, "assistant", "Done")
    session = service.ai_session_get(session_id)
    assert session["messages"] == [{"role": "user", "text": "Add humidity"},
                                   {"role": "assistant", "text": "Done"}]
    assert session["description"] == "Teplota doma"


def test_updating_changes_only_what_was_sent(service, session_id):
    service.ai_session_update(session_id, claude_session_id="abc")
    service.ai_session_update(session_id, status="installed")
    session = service.ai_session_get(session_id)
    assert (session["status"], session["claudeSessionId"]) == ("installed", "abc")


def test_deleting_removes_the_messages_and_keeps_the_module(service, refused, session_id, data_db):
    service.ai_message_add(session_id, "user", "Hello")
    module_id = service.catalog_save("MMM-Pocasi-doma", "Počasí", session_id=session_id)
    service.ai_session_delete(session_id)
    refused("notFound", service.ai_session_get, session_id)
    assert data_db.one("SELECT COUNT(*) FROM ai_module_messages")[0] == 0
    assert service.catalog_get(module_id)["sessionId"] is None


def test_wrong_input_is_refused(service, refused, session_id):
    refused("nameTaken", service.ai_session_create, "MMM-Pocasi-doma", "")
    refused("invalidInput", service.ai_session_create, " ", "")
    refused("invalidInput", service.ai_session_create, "MMM-New", None)
    refused("invalidInput", service.ai_session_update, session_id)
    refused("invalidInput", service.ai_session_update, session_id, status="done")
    refused("invalidInput", service.ai_message_add, session_id, "robot", "Hello")
    refused("invalidInput", service.ai_message_add, session_id, "user", None)


def test_an_unknown_conversation_is_refused(service, refused):
    refused("notFound", service.ai_session_get, 99)
    refused("notFound", service.ai_session_update, 99, status="draft")
    refused("notFound", service.ai_session_delete, 99)
    refused("notFound", service.ai_message_add, 99, "user", "Hello")


def test_a_new_module_cannot_have_a_name_from_the_catalog(service, refused):
    module_id = service.catalog_save("MMM-Taken", "x")
    refused("nameTaken", service.ai_session_create, "MMM-Taken", "")
    refused("nameTaken", service.ai_session_create, "mmm-taken", "")
    refused("notFound", service.ai_session_create, "MMM-Taken", "", 999)
    refused("invalidInput", service.ai_session_create, "MMM-Another", "", module_id)
    assert service.ai_session_create("MMM-Taken", "", module_id)
