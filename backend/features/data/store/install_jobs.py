"""SQL of `module_install_jobs`, the log of installations. Writes expect to run
inside `db.tx()`."""

import uuid

from features.data import db


def running(module_name: str) -> str | None:
    """The id of an installation that has not ended yet."""
    r = db.one("SELECT id FROM module_install_jobs WHERE moduleName = ? "
               "AND finishedAt IS NULL", (module_name,))
    return r["id"] if r else None


def start(module_name: str) -> None:
    db.connect().execute(
        "INSERT INTO module_install_jobs(id, moduleName, status) "
        "VALUES (?, ?, 'running')", (uuid.uuid4().hex, module_name))


def finish(job_id: str, status: str, error: str | None, at: str) -> None:
    db.connect().execute(
        "UPDATE module_install_jobs SET status = ?, error = ?, finishedAt = ? "
        "WHERE id = ?", (status, error, at, job_id))
