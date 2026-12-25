"""SQL of `scenes` and `scene_modules`. Writes expect to run inside `db.tx()`."""

from features.data import db


def for_profile(profile_id: int) -> list[dict]:
    return _with_modules(
        db.query("SELECT * FROM scenes WHERE profileId = ? ORDER BY id",
                 (profile_id,)),
        db.query("SELECT sm.* FROM scene_modules sm "
                 "JOIN scenes s ON s.id = sm.sceneId "
                 "WHERE s.profileId = ? ORDER BY sm.sort, sm.id", (profile_id,)))


def installed_for_everyone() -> list[dict]:
    """Scenes of all profiles, only with modules that are on the disk."""
    return _with_modules(
        db.query("SELECT * FROM scenes ORDER BY id"),
        db.query("SELECT sm.* FROM scene_modules sm "
                 "JOIN profile_modules pm ON pm.id = sm.profileModuleId "
                 "JOIN module_catalog m ON m.id = pm.moduleId "
                 "WHERE m.installedAt IS NOT NULL ORDER BY sm.sort, sm.id"))


def _with_modules(scene_rows, module_rows) -> list[dict]:
    scenes = {r["id"]: {"sceneId": r["id"], "profileId": r["profileId"],
                        "label": r["label"], "fromCron": r["fromCron"],
                        "toCron": r["toCron"], "modules": []}
              for r in scene_rows}
    for r in module_rows:
        scenes[r["sceneId"]]["modules"].append({
            "profileModuleId": r["profileModuleId"],
            "position": r["position"], "sort": r["sort"]})
    return list(scenes.values())


def ids(profile_id: int) -> set[int]:
    return {r["id"] for r in db.query(
        "SELECT id FROM scenes WHERE profileId = ?", (profile_id,))}


def create(profile_id: int, label: str, from_cron, to_cron) -> int:
    return db.connect().execute(
        "INSERT INTO scenes(profileId, label, fromCron, toCron) "
        "VALUES (?, ?, ?, ?)", (profile_id, label, from_cron, to_cron)).lastrowid


def update(scene_id: int, label: str, from_cron, to_cron) -> None:
    db.connect().execute(
        "UPDATE scenes SET label = ?, fromCron = ?, toCron = ? WHERE id = ?",
        (label, from_cron, to_cron, scene_id))


def delete(scene_id: int) -> None:
    db.connect().execute("DELETE FROM scenes WHERE id = ?", (scene_id,))


def replace_modules(scene_id: int, modules: list[dict]) -> None:
    conn = db.connect()
    conn.execute("DELETE FROM scene_modules WHERE sceneId = ?", (scene_id,))
    conn.executemany(
        "INSERT INTO scene_modules(sceneId, profileModuleId, position, sort) "
        "VALUES (?, ?, ?, ?)",
        [(scene_id, m["profileModuleId"], m["position"], m["sort"])
         for m in modules])
