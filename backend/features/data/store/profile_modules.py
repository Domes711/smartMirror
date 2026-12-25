"""SQL of `profile_modules`, the modules people have added.

`valuesJson` may contain passwords, never log it. Writes expect to run inside
`db.tx()`.
"""

import json

from features.data import db

_SELECT = ("SELECT pm.id, pm.profileId, pm.moduleId, m.moduleName, "
           "pm.placement, pm.valuesJson FROM profile_modules pm "
           "JOIN module_catalog m ON m.id = pm.moduleId ")


def _row(r) -> dict:
    return {"profileModuleId": r["id"], "profileId": r["profileId"],
            "moduleId": r["moduleId"], "moduleName": r["moduleName"],
            "placement": r["placement"], "values": json.loads(r["valuesJson"])}


def _json(values: dict) -> str:
    return json.dumps(values, ensure_ascii=False, allow_nan=False)


def for_profile(profile_id: int) -> list[dict]:
    return [_row(r) for r in db.query(
        _SELECT + "WHERE pm.profileId = ? ORDER BY pm.id", (profile_id,))]


def installed_for_everyone() -> list[dict]:
    return [_row(r) for r in db.query(
        _SELECT + "WHERE m.installedAt IS NOT NULL ORDER BY pm.id")]


def get(profile_module_id: int) -> dict | None:
    r = db.one(_SELECT + "WHERE pm.id = ?", (profile_module_id,))
    return _row(r) if r else None


def ids(profile_id: int) -> set[int]:
    return {r["id"] for r in db.query(
        "SELECT id FROM profile_modules WHERE profileId = ?", (profile_id,))}


def profiles_using(module_id: int) -> list[int]:
    return [r["profileId"] for r in db.query(
        "SELECT DISTINCT profileId FROM profile_modules WHERE moduleId = ? "
        "ORDER BY profileId", (module_id,))]


def add(profile_id: int, module_id: int, placement: str, values: dict) -> int:
    return db.connect().execute(
        "INSERT INTO profile_modules(profileId, moduleId, placement, valuesJson) "
        "VALUES (?, ?, ?, ?)",
        (profile_id, module_id, placement, _json(values))).lastrowid


def update(profile_module_id: int, placement: str, values: dict) -> None:
    db.connect().execute(
        "UPDATE profile_modules SET placement = ?, valuesJson = ? WHERE id = ?",
        (placement, _json(values), profile_module_id))


def delete(profile_module_id: int) -> None:
    db.connect().execute(
        "DELETE FROM profile_modules WHERE id = ?", (profile_module_id,))


def delete_module(profile_id: int, module_id: int) -> None:
    """Every copy of the module the person has."""
    db.connect().execute(
        "DELETE FROM profile_modules WHERE profileId = ? AND moduleId = ?",
        (profile_id, module_id))
