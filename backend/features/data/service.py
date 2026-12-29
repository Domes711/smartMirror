"""Rules of the `data` feature.

Called by mqtt.py, calls store/ for the SQL. Knows nothing about MQTT. Every
function returns plain data with camelCase keys, or raises DataError with one
of the codes from docs/v1/database.md.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone

from features.data import db, defaults
from features.data.constants import (
    AI_ROLES, AI_STATUSES, CRON_ITEM, CRON_LIMITS, MAX_INT, PLACEMENTS, POSITIONS,
    TIME_FORMAT,
)
from features.data.store import (
    ai_sessions, catalog, device_config, install_jobs, messages, profile_modules,
    profiles, scenes,
)
from shared import sys_config

log = logging.getLogger(__name__)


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


def _not_negative_int(value) -> int:
    """Order and offsets."""
    if value == 0 and isinstance(value, int) and not isinstance(value, bool):
        return value
    return _positive_int(value)


def _filled_text(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DataError("invalidInput")
    return value


def _text(value) -> str:
    """May be empty."""
    if not isinstance(value, str):
        raise DataError("invalidInput")
    return value


def _one_of(value, allowed) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise DataError("invalidInput")
    return value


def _objects(value) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise DataError("invalidInput")
    return value


def _json_safe(value):
    """Python reads NaN and Infinity from a message, but they are not JSON."""
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError):
        raise DataError("invalidInput") from None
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


def profile_check_delete(profile_id: int) -> None:
    """Asked before the camera deletes the photos."""
    if _existing_profile(profile_id)["isDefault"]:
        raise DataError("defaultProfile")


def profile_delete(profile_id: int) -> None:
    """Only the database. The photos have to be deleted by the camera first,
    mqtt.py takes care of that."""
    with db.tx():
        profile_check_delete(profile_id)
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


# --------------------------------------------------------------------------- #
# scenes
# --------------------------------------------------------------------------- #
def scenes_get(profile_id: int) -> dict:
    _existing_profile(profile_id)
    return {"scenes": scenes.for_profile(profile_id),
            "profileModules": profile_modules.for_profile(profile_id)}


def scenes_for_mirror() -> dict:
    """Everything the mirror needs, for all profiles. Contains passwords."""
    return {"scenes": scenes.installed_for_everyone(),
            "profileModules": profile_modules.installed_for_everyone()}


def layout_version(layout: dict) -> int:
    """A number made from the content: the same layout has the same one, also
    after a restart. Small enough for JavaScript to read it exactly."""
    text = json.dumps(layout, sort_keys=True, ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:6], "big")


def scenes_save(profile_id: int, new_scenes: list[dict]) -> list[int]:
    """Replace the scenes of the profile, existing ones keep their numbers.
    One wrong scene and nothing is saved. Returns the numbers in the order of
    the input."""
    with db.tx():
        _existing_profile(profile_id)
        owned_scenes = scenes.ids(profile_id)
        owned_modules = profile_modules.ids(profile_id)
        for scene in _objects(new_scenes):
            _check_scene(scene, owned_scenes, owned_modules)
        kept = [s["sceneId"] for s in new_scenes if s.get("sceneId") is not None]
        without_times = [s for s in new_scenes if s["fromCron"] is None]
        if len(kept) != len(set(kept)) or len(without_times) > 1:
            raise DataError("invalidInput")

        for scene_id in owned_scenes - set(kept):
            scenes.delete(scene_id)
        scene_ids = {}
        # The default scene goes last. When two scenes swap the role, the
        # database would otherwise see two default ones for a moment.
        for i, scene in sorted(enumerate(new_scenes),
                               key=lambda item: item[1]["fromCron"] is None):
            columns = (scene["label"], scene["fromCron"], scene["toCron"])
            scene_id = scene.get("sceneId")
            if scene_id is None:
                scene_id = scenes.create(profile_id, *columns)
            else:
                scenes.update(scene_id, *columns)
            scenes.replace_modules(scene_id, scene["modules"])
            scene_ids[i] = scene_id
        return [scene_ids[i] for i in range(len(new_scenes))]


def _check_scene(scene: dict, owned_scenes: set, owned_modules: set) -> None:
    _text(scene.get("label"))
    if "fromCron" not in scene or "toCron" not in scene:
        raise DataError("invalidInput")
    times = (scene["fromCron"], scene["toCron"])
    if times != (None, None) and not all(_is_cron(t) for t in times):
        raise DataError("invalidInput")
    if scene.get("sceneId") is not None:
        if _positive_int(scene["sceneId"]) not in owned_scenes:
            raise DataError("notFound")
    for module in _objects(scene.get("modules")):
        _one_of(module.get("position"), POSITIONS)
        _not_negative_int(module.get("sort"))
        if _positive_int(module.get("profileModuleId")) not in owned_modules:
            raise DataError("notFound")


def _is_cron(value) -> bool:
    """Five numeric cron fields. The mirror skips a scene whose time it cannot
    read, so a wrong one has to be refused here."""
    if not isinstance(value, str):
        return False
    parts = value.split(" ")
    return len(parts) == len(CRON_LIMITS) and all(
        _is_cron_item(item, low, high)
        for part, (low, high) in zip(parts, CRON_LIMITS)
        for item in part.split(","))


def _is_cron_item(item: str, low: int, high: int) -> bool:
    match = CRON_ITEM.fullmatch(item)
    if not match:
        return False
    first, last, step = (None if g is None else int(g) for g in match.groups())
    if step == 0:
        return False
    if first is None:
        return True
    return low <= first <= (first if last is None else last) <= high


# --------------------------------------------------------------------------- #
# modules of a profile
# --------------------------------------------------------------------------- #
def profile_module_add(profile_id: int, module_id: int, placement: str,
                       values: dict) -> int:
    with db.tx():
        _existing_profile(profile_id)
        if _existing_module(module_id)["installedAt"] is None:
            raise DataError("moduleNotInstalled")
        _check_module_settings(module_id, placement, values)
        return profile_modules.add(profile_id, module_id, placement, values)


def profile_module_update(profile_module_id: int, placement: str,
                          values: dict) -> None:
    with db.tx():
        module_id = _existing_profile_module(profile_module_id)["moduleId"]
        _check_module_settings(module_id, placement, values)
        profile_modules.update(profile_module_id, placement, values)


def profile_module_remove(profile_module_id: int) -> None:
    with db.tx():
        _existing_profile_module(profile_module_id)
        profile_modules.delete(profile_module_id)


def _existing_profile_module(profile_module_id) -> dict:
    module = profile_modules.get(_positive_int(profile_module_id))
    if module is None:
        raise DataError("notFound")
    return module


def _check_module_settings(module_id: int, placement, values) -> None:
    """Keys that are not among the fields are fine, modules support more."""
    _one_of(placement, PLACEMENTS)
    if not isinstance(values, dict):
        raise DataError("invalidInput")
    _json_safe(values)
    if any(f["required"] and _is_empty(values.get(f["key"]))
           for f in catalog.fields(module_id)):
        raise DataError("invalidInput")


def _is_empty(value) -> bool:
    """0 and false are real answers."""
    if isinstance(value, str):
        return not value.strip()
    return value is None or value == [] or value == {}


# --------------------------------------------------------------------------- #
# catalog
# --------------------------------------------------------------------------- #
def _language() -> tuple[str, str]:
    """Endings of the columns: the language of the mirror, then the other."""
    return ("Cs", "En") if sys_config.language() == "cs" else ("En", "Cs")


def _localized(row: dict, column: str) -> str:
    first, second = _language()
    return row[column + first] or row[column + second]


def _existing_module(module_id) -> dict:
    module = catalog.get(_positive_int(module_id))
    if module is None:
        raise DataError("notFound")
    return module


def _module_summary(row: dict) -> dict:
    return {"moduleId": row["id"], "moduleName": row["moduleName"],
            "label": _localized(row, "label") or row["moduleName"],
            "description": _localized(row, "description"),
            "installed": row["installedAt"] is not None}


def catalog_list(offset: int, limit: int, search: str = "", tag: str = "",
                 installed: bool = False) -> dict:
    _not_negative_int(offset)
    _positive_int(limit)
    if not isinstance(installed, bool):
        raise DataError("invalidInput")
    rows, total = catalog.page(
        offset, limit, _text(search).strip(), _text(tag), installed)
    return {"modules": [{**_module_summary(r), "image": r["image"]} for r in rows],
            "total": total}


def catalog_get(module_id: int) -> dict:
    row = _existing_module(module_id)
    return {
        **_module_summary(row),
        "category": row["category"], "source": row["source"],
        "repoUrl": row["repoUrl"], "maintainer": row["maintainer"],
        "stars": row["stars"], "tags": catalog.tags(module_id),
        "sessionId": row["aiModuleSessionId"],
        "images": catalog.images(module_id),
        "fields": [{"key": f["key"], "label": _localized(f, "label") or f["key"],
                    "required": bool(f["required"]), "fieldType": f["fieldType"],
                    "placeholder": f["placeholder"], "help": f["help"],
                    "options": f["options"]} for f in catalog.fields(module_id)],
        "usedBy": profile_modules.profiles_using(module_id),
    }


def catalog_save(module_name: str, label: str | None = None,
                 description: str | None = None, session_id: int | None = None,
                 fields: list[dict] | None = None) -> int:
    """Write a module from the AI workshop. None means the value was not sent
    and stays as it is."""
    _filled_text(module_name)
    language = _language()[0]
    columns = {}
    if label is not None:
        columns["label" + language] = _text(label)
    if description is not None:
        columns["description" + language] = _text(description)
    rows = None if fields is None else _field_rows(fields, language)
    # Only the conversation was sent: the module is just being opened for
    # editing, so it is connected and nothing else is touched.
    only_connect = session_id is not None and not columns and rows is None

    with db.tx():
        if session_id is not None:
            _existing_session(session_id)
            columns["aiModuleSessionId"] = session_id
        module = catalog.get_by_name(module_name)
        if module is None:
            if only_connect:
                raise DataError("notFound")
            module = catalog.get(catalog.create(module_name, "ai"))
        if not only_connect and module["installedAt"] is None:
            columns["installedAt"] = _now().strftime(TIME_FORMAT)
        if columns:
            catalog.update(module["id"], **columns)
        if rows is not None:
            catalog.replace_fields(module["id"], rows)
        return module["id"]


def _field_rows(fields, language: str) -> list[dict]:
    rows = []
    for f in _objects(fields):
        required, options = f.get("required", False), f.get("options")
        if not isinstance(required, bool):
            raise DataError("invalidInput")
        if options is not None and not isinstance(options, list):
            raise DataError("invalidInput")
        rows.append({
            "key": _filled_text(f.get("key")), "labelCs": "", "labelEn": "",
            "label" + language: _text(f.get("label", "")),
            "required": required,
            "fieldType": _filled_text(f.get("fieldType", "text")),
            "placeholder": _text(f.get("placeholder", "")),
            "help": _text(f.get("help", "")), "options": _json_safe(options)})
    if len({r["key"] for r in rows}) != len(rows):
        raise DataError("invalidInput")
    return rows


def module_uninstall(module_id: int, profile_id: int) -> str:
    """Forget the module of the person, or refuse when somebody else has it.
    The folder is deleted by the `modules` feature afterwards."""
    with db.tx():
        _existing_profile(profile_id)
        module = _existing_module(module_id)
        # It ships with the project and would come back with the next start.
        if module["source"] == "custom":
            raise DataError("invalidInput")
        others = [p for p in profile_modules.profiles_using(module_id)
                  if p != profile_id]
        if others:
            raise DataError("moduleInUse", profileIds=others)
        profile_modules.delete_module(profile_id, module_id)
        if not module["repoUrl"]:
            catalog.delete(module_id)
        return module["moduleName"]


def modules_on_disk(folder_names: list[str]) -> bool:
    """Copy the report of the `modules` feature into the catalog. True when
    something changed.

    Never deletes anything. One wrong report would cost people their settings.
    """
    if (not isinstance(folder_names, list)
            or not all(isinstance(n, str) for n in folder_names)):
        raise DataError("invalidInput")
    now = _now().strftime(TIME_FORMAT)
    unknown = set(folder_names)
    changed = False
    with db.tx():
        for module in catalog.install_states():
            on_disk = module["moduleName"] in unknown
            unknown.discard(module["moduleName"])
            source, installed_at = module["source"], module["installedAt"]
            match on_disk, source:
                case True, "community":
                    source, installed_at = "installed", installed_at or now
                case True, _:
                    installed_at = installed_at or now
                case False, "custom":
                    pass   # ships with the project
                case False, "installed":
                    source, installed_at = "community", None
                case False, _:
                    installed_at = None
            if (source, installed_at) != (module["source"], module["installedAt"]):
                catalog.update(module["id"], source=source, installedAt=installed_at)
                changed = True
    if unknown:
        log.warning("folders that are not in the catalog: %s",
                    ", ".join(sorted(unknown)))
    return changed


def install_report(module_name: str, status, error=None) -> None:
    """Write into the log that an installation started and how it ended.

    The last report stays in the broker and comes again after every start, so
    an end without a start is an old one.
    """
    with db.tx():
        job_id = install_jobs.running(module_name)
        match status:
            case "running" if job_id is None:
                install_jobs.start(module_name)
            case "done" | "error" if job_id is not None:
                install_jobs.finish(
                    job_id, "done" if status == "done" else "failed",
                    error if isinstance(error, str) else None,
                    _now().strftime(TIME_FORMAT))


# --------------------------------------------------------------------------- #
# conversations of the AI workshop
# --------------------------------------------------------------------------- #
def _existing_session(session_id) -> dict:
    session = ai_sessions.get(_positive_int(session_id))
    if session is None:
        raise DataError("notFound")
    return session


def ai_session_list() -> list[dict]:
    return [{k: v for k, v in s.items() if k != "claudeSessionId"}
            for s in ai_sessions.list_all()]


def ai_session_get(session_id: int) -> dict:
    return {**_existing_session(session_id),
            "messages": ai_sessions.messages(session_id)}


def ai_session_create(name: str, description: str, module_id: int | None = None) -> int:
    """`module_id` is the existing module it is about. Without it a new one is
    being made, so its name must not be in the catalog: installing would
    overwrite that module."""
    name = _filled_text(name).strip()
    _text(description)
    with db.tx():
        if module_id is not None:
            if _existing_module(module_id)["moduleName"] != name:
                raise DataError("invalidInput")
        elif catalog.name_exists(name):
            raise DataError("nameTaken")
        if ai_sessions.name_exists(name):
            raise DataError("nameTaken")
        return ai_sessions.create(name, description)


def ai_session_update(session_id: int, status: str | None = None,
                      claude_session_id: str | None = None) -> None:
    """None means the value was not sent and stays as it is."""
    columns = {}
    if status is not None:
        columns["status"] = _one_of(status, AI_STATUSES)
    if claude_session_id is not None:
        columns["claudeSessionId"] = _filled_text(claude_session_id)
    if not columns:
        raise DataError("invalidInput")
    with db.tx():
        _existing_session(session_id)
        ai_sessions.update(session_id, **columns)


def ai_session_delete(session_id: int) -> None:
    """The module stays in the catalog, only without a conversation."""
    with db.tx():
        _existing_session(session_id)
        ai_sessions.delete(session_id)


def ai_message_add(session_id: int, role: str, text: str) -> None:
    _one_of(role, AI_ROLES)
    _text(text)
    with db.tx():
        _existing_session(session_id)
        ai_sessions.add_message(session_id, role, text)
