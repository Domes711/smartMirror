"""Rules of the `data` feature.

Called by mqtt.py, calls store/ for the SQL. Knows nothing about MQTT. Every
function returns plain data with camelCase keys, or raises DataError with one
of the codes from docs/v1/database.md.
"""

from datetime import datetime, timezone

from features.data import db, defaults
from features.data.store import device_config, messages, profiles

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MAX_INT = 2 ** 63 - 1   # the largest number SQLite can store


class DataError(Exception):
    """A refused operation. `code` goes to the app, so does `details`."""

    def __init__(self, code: str, **details):
        super().__init__(code)
        self.code = code
        self.details = details


# --------------------------------------------------------------------------- #
# checks shared by the operations
# --------------------------------------------------------------------------- #
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _positive_int(value) -> int:
    """Ids and durations."""
    if (not isinstance(value, int) or isinstance(value, bool)
            or not 0 < value <= MAX_INT):
        raise DataError("invalidInput")
    return value


def _filled_text(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DataError("invalidInput")
    return value


def _existing_profile(profile_id) -> dict:
    profile = profiles.get(_positive_int(profile_id))
    if profile is None:
        raise DataError("notFound")
    return profile


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def _check_device(device, profile_id) -> bool:
    """True when the settings of the device belong to a profile."""
    if not isinstance(device, str) or device not in defaults.SETTINGS:
        raise DataError("invalidInput")
    if device in defaults.PER_PROFILE:
        _existing_profile(profile_id)
        return True
    if profile_id is not None:
        raise DataError("invalidInput")
    return False


def config_get(device: str, profile_id: int | None = None) -> dict:
    """All settings of a device: the person, then the default profile, then
    the defaults in code."""
    if _check_device(device, profile_id):
        stored = device_config.for_profile(device, profile_id)
    else:
        stored = device_config.shared(device)
    # A setting removed from the code can still have a row.
    known = {k: v for k, v in stored.items() if k in defaults.SETTINGS[device]}
    return {**defaults.values(device), **known}


def config_save(device: str, values: dict, profile_id: int | None = None) -> None:
    """Save the sent keys, leave the others alone. One wrong value and
    nothing is saved."""
    with db.tx():
        per_profile = _check_device(device, profile_id)
        if not isinstance(values, dict) or not values:
            raise DataError("invalidInput")
        if not all(defaults.is_valid(device, k, v) for k, v in values.items()):
            raise DataError("invalidInput")
        if per_profile:
            device_config.save_for_profile(device, profile_id, values)
        else:
            device_config.save_shared(device, values)


def config_reset(device: str, profile_id: int | None = None) -> None:
    with db.tx():
        if _check_device(device, profile_id):
            device_config.reset_for_profile(device, profile_id)
        else:
            device_config.reset_shared(device)


# --------------------------------------------------------------------------- #
# profiles
# --------------------------------------------------------------------------- #
def profile_list() -> list[dict]:
    return profiles.list_all()


def profile_create(name: str) -> int:
    name = _filled_text(name).strip()
    with db.tx():
        if profiles.get_by_name(name):
            raise DataError("nameTaken")
        return profiles.create(name)


def profile_update(profile_id: int, name: str) -> None:
    name = _filled_text(name).strip()
    with db.tx():
        _existing_profile(profile_id)
        same_name = profiles.get_by_name(name)
        if same_name and same_name["profileId"] != profile_id:
            raise DataError("nameTaken")
        profiles.rename(profile_id, name)


def profile_delete(profile_id: int) -> None:
    """Only the database. The photos have to be deleted by the camera first,
    mqtt.py takes care of that."""
    with db.tx():
        if _existing_profile(profile_id)["isDefault"]:
            raise DataError("defaultProfile")
        profiles.delete(profile_id)


# --------------------------------------------------------------------------- #
# messages for people
# --------------------------------------------------------------------------- #
def message_add(profile_id: int, text: str, duration_s: int) -> int:
    _filled_text(text)
    _positive_int(duration_s)
    with db.tx():
        _existing_profile(profile_id)
        return messages.add(profile_id, text, duration_s)


def message_list(profile_id: int) -> list[dict]:
    """All messages of the profile, also those that ran out, the newest first."""
    _existing_profile(profile_id)
    return messages.for_profile(profile_id)[::-1]


def message_delete(message_id: int) -> None:
    _positive_int(message_id)
    with db.tx():
        if not messages.delete(message_id):
            raise DataError("notFound")


def message_active(profile_id: int) -> list[dict]:
    """Messages that should be on the mirror now, the oldest first."""
    now = _now()
    active = []
    for m in messages.for_profile(profile_id):
        remaining = _remaining_s(m, now)
        if remaining > 0:
            active.append({"messageId": m["messageId"],
                           "profileId": m["profileId"],
                           "message": m["text"], "remainingS": remaining})
    return active


def _remaining_s(message: dict, now: datetime) -> int:
    """The countdown starts with the first showing, not with the sending."""
    if message["firstShownAt"] is None:
        return message["durationS"]
    shown = datetime.strptime(message["firstShownAt"], TIME_FORMAT).replace(
        tzinfo=timezone.utc)
    # Never below zero: the clock can be moved back after the showing.
    elapsed = max(0, int((now - shown).total_seconds()))
    return message["durationS"] - elapsed


def message_shown(message_id: int) -> bool:
    """The mirror confirmed the message is visible. True for the first time.

    A later confirmation changes nothing, and neither does one for a message
    deleted in the meantime.
    """
    with db.tx():
        return messages.set_first_shown(
            message_id, _now().strftime(TIME_FORMAT))
