"""SQL of the `messages` table. Writes expect to run inside `db.tx()`."""

from features.data import db

_COLS = "id, profileId, text, durationS, createdAt, firstShownAt"


def _row(r) -> dict:
    return {"messageId": r["id"], "profileId": r["profileId"],
            "text": r["text"], "durationS": r["durationS"],
            "createdAt": r["createdAt"], "firstShownAt": r["firstShownAt"]}


def for_profile(profile_id: int) -> list[dict]:
    """The oldest first. Ordered by id, because times have only seconds."""
    return [_row(r) for r in db.query(
        f"SELECT {_COLS} FROM messages WHERE profileId = ? ORDER BY id",
        (profile_id,))]


def add(profile_id: int, text: str, duration_s: int) -> int:
    return db.connect().execute(
        "INSERT INTO messages(profileId, text, durationS) VALUES (?, ?, ?)",
        (profile_id, text, duration_s)).lastrowid


def delete(message_id: int) -> bool:
    """False when there is no such message."""
    return db.connect().execute(
        "DELETE FROM messages WHERE id = ?", (message_id,)).rowcount > 0


def set_first_shown(message_id: int, at: str) -> bool:
    """False when the message was already shown or does not exist."""
    return db.connect().execute(
        "UPDATE messages SET firstShownAt = ? "
        "WHERE id = ? AND firstShownAt IS NULL", (at, message_id)).rowcount > 0
