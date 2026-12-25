"""Messages for people: waiting, the countdown and the first showing."""

from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture
def clock(service, monkeypatch):
    """`clock(seconds)` moves the time of service.py."""
    now = [datetime(2026, 12, 23, 17, 30, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(service, "_now", lambda: now[0])

    def move(seconds):
        now[0] += timedelta(seconds=seconds)
    return move


def first_shown(service):
    return service.message_list(2)[0]["firstShownAt"]


# --------------------------------------------------------------------------- #
# saving, listing, deleting
# --------------------------------------------------------------------------- #
def test_a_new_message_waits(service):
    message_id = service.message_add(2, "Hello", 600)
    [message] = service.message_list(2)
    assert message.pop("createdAt")
    assert message == {"messageId": message_id, "profileId": 2, "text": "Hello",
                       "durationS": 600, "firstShownAt": None}


def test_the_list_has_the_newest_first_and_only_that_person(service):
    ids = [service.message_add(2, text, 60) for text in "ABC"]
    service.message_add(1, "For somebody else", 60)
    assert [m["messageId"] for m in service.message_list(2)] == ids[::-1]


def test_deleting_removes_one_message(service, refused):
    first, second = (service.message_add(2, text, 60) for text in "AB")
    service.message_delete(first)
    assert [m["messageId"] for m in service.message_list(2)] == [second]
    refused("notFound", service.message_delete, first)


@pytest.mark.parametrize("code,args", [
    ("invalidInput", (2, "", 60)),
    ("invalidInput", (2, "  ", 60)),
    ("invalidInput", (2, None, 60)),
    ("invalidInput", (2, "Hello", 0)),
    ("invalidInput", (2, "Hello", -5)),
    ("invalidInput", (2, "Hello", 1.5)),
    ("invalidInput", (2, "Hello", None)),
    ("invalidInput", (None, "Hello", 60)),
    ("notFound", (99, "Hello", 60)),
])
def test_a_wrong_message_is_refused(service, refused, data_db, code, args):
    refused(code, service.message_add, *args)
    assert data_db.one("SELECT COUNT(*) FROM messages")[0] == 0


def test_listing_an_unknown_profile_is_refused(service, refused):
    refused("notFound", service.message_list, 99)


# --------------------------------------------------------------------------- #
# showing
# --------------------------------------------------------------------------- #
def test_a_message_that_waited_for_days_still_has_its_full_time(service, clock):
    message_id = service.message_add(2, "Hello", 600)
    clock(3 * 24 * 3600)
    assert service.message_active(2) == [
        {"messageId": message_id, "profileId": 2, "message": "Hello", "remainingS": 600}]


def test_the_countdown_runs_from_the_first_showing(service, clock):
    message_id = service.message_add(2, "Hello", 600)
    clock(1000)
    assert service.message_shown(message_id) is True
    clock(180)
    assert service.message_active(2)[0]["remainingS"] == 420


def test_a_second_confirmation_does_not_move_the_first_showing(service, clock):
    message_id = service.message_add(2, "Hello", 600)
    service.message_shown(message_id)
    before = first_shown(service)
    clock(180)
    assert service.message_shown(message_id) is False
    assert first_shown(service) == before == "2026-12-23T17:30:00Z"


def test_a_message_that_ran_out_is_not_active_but_stays_in_the_list(service, clock):
    message_id = service.message_add(2, "Hello", 600)
    service.message_shown(message_id)
    clock(599)
    assert service.message_active(2)[0]["remainingS"] == 1
    clock(1)
    assert service.message_active(2) == []
    assert len(service.message_list(2)) == 1


def test_a_clock_moved_back_does_not_give_more_time(service, clock):
    message_id = service.message_add(2, "Hello", 600)
    service.message_shown(message_id)
    clock(-3600)
    assert service.message_active(2)[0]["remainingS"] == 600


def test_active_messages_are_the_oldest_first_and_only_for_that_person(service):
    ids = [service.message_add(2, text, 60) for text in "ABC"]
    service.message_add(1, "For somebody else", 60)
    assert [m["messageId"] for m in service.message_active(2)] == ids


def test_confirming_a_deleted_message_does_nothing(service):
    message_id = service.message_add(2, "Hello", 600)
    service.message_delete(message_id)
    assert service.message_shown(message_id) is False
