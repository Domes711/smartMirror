"""SQL of the `profiles` table. Writes expect to run inside `db.tx()`."""

from features.data import db

_COLS = "id, name, isDefault, createdAt"


def _row(r) -> dict:
    return {"profileId": r["id"], "name": r["name"],
            "isDefault": bool(r["isDefault"]), "createdAt": r["createdAt"]}


def list_all() -> list[dict]:
    """The default profile first, the others by name."""
    return [_row(r) for r in db.query(
        f"SELECT {_COLS} FROM profiles ORDER BY isDefault DESC, name, id")]


def get(profile_id: int) -> dict | None:
    r = db.one(f"SELECT {_COLS} FROM profiles WHERE id = ?", (profile_id,))
    return _row(r) if r else None


def get_by_name(name: str) -> dict | None:
    r = db.one(f"SELECT {_COLS} FROM profiles WHERE name = ?", (name,))
    return _row(r) if r else None


def create(name: str, is_default: bool = False) -> int:
    return db.connect().execute(
        "INSERT INTO profiles(name, isDefault) VALUES (?, ?)",
        (name, int(is_default))).lastrowid


def rename(profile_id: int, name: str) -> None:
    db.connect().execute(
        "UPDATE profiles SET name = ? WHERE id = ?", (name, profile_id))


def delete(profile_id: int) -> None:
    """Foreign keys delete the settings, messages, modules and scenes too."""
    db.connect().execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
