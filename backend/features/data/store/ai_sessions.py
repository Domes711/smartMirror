"""SQL of `ai_module_sessions` and `ai_module_messages`. Writes expect to run
inside `db.tx()`."""

from features.data import db


def _row(r) -> dict:
    return {"sessionId": r["id"], "name": r["name"],
            "description": r["description"], "status": r["status"],
            "claudeSessionId": r["claudeSessionId"]}


def list_all() -> list[dict]:
    """The newest first."""
    return [_row(r) for r in db.query(
        "SELECT * FROM ai_module_sessions ORDER BY id DESC")]


def get(session_id: int) -> dict | None:
    r = db.one("SELECT * FROM ai_module_sessions WHERE id = ?", (session_id,))
    return _row(r) if r else None


def name_exists(name: str) -> bool:
    return db.one("SELECT 1 FROM ai_module_sessions WHERE name = ?",
                  (name,)) is not None


def messages(session_id: int) -> list[dict]:
    """The oldest first."""
    return [{"role": r["role"], "text": r["text"]} for r in db.query(
        "SELECT role, text FROM ai_module_messages WHERE sessionId = ? "
        "ORDER BY id", (session_id,))]


def create(name: str, description: str) -> int:
    return db.connect().execute(
        "INSERT INTO ai_module_sessions(status, name, description) "
        "VALUES ('draft', ?, ?)", (name, description)).lastrowid


def update(session_id: int, **columns) -> None:
    """Write the given columns. Their names come from code, never from input."""
    names = ", ".join(f"{name} = ?" for name in columns)
    db.connect().execute(f"UPDATE ai_module_sessions SET {names} WHERE id = ?",
                         (*columns.values(), session_id))


def delete(session_id: int) -> None:
    db.connect().execute(
        "DELETE FROM ai_module_sessions WHERE id = ?", (session_id,))


def add_message(session_id: int, role: str, text: str) -> None:
    db.connect().execute(
        "INSERT INTO ai_module_messages(sessionId, role, text) VALUES (?, ?, ?)",
        (session_id, role, text))
