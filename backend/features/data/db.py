"""Connection, transactions and schema version of the database.

The only place that opens `var/smartmirror.db`, and only the `data` feature
may import it. SQL belongs in store/, rules in service.py.
"""

import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

from shared import paths

log = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))

# Position in the list + 1 = the version in schema_migrations. Append only:
# never edit a released file, add the next one.
MIGRATIONS = ("schema_v1.sql",)

_local = threading.local()


def connect() -> sqlite3.Connection:
    """This thread's connection, opened on first use. sqlite3 connections
    must not be shared between threads."""
    conn = getattr(_local, "conn", None)
    if conn is not None:
        return conn
    path = paths.DATA_DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # isolation_level=None: transactions are started only by tx(), never
    # implicitly by the sqlite3 module.
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    _switch_to_wal(conn)
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.create_function("fold", 1, str.casefold, deterministic=True)
    _local.conn = conn
    return conn


def _switch_to_wal(conn: sqlite3.Connection) -> None:
    """When several connections open a new database at once, SQLite refuses the
    switch immediately and ignores busy_timeout, so the waiting is done here."""
    deadline = time.monotonic() + 15
    while True:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.01)


def close() -> None:
    """Close this thread's connection. The next connect() opens a new one."""
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
        _local.conn = None


@contextmanager
def tx():
    """`with db.tx() as conn:` - everything inside is saved, or nothing is.

    IMMEDIATE takes the write lock at the start. A read followed by a write
    could otherwise fail halfway, when another connection wrote in between.
    """
    conn = connect()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        # SQLite ends the transaction by itself after some errors.
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def query(sql: str, params=()) -> list:
    return connect().execute(sql, params).fetchall()


def one(sql: str, params=()):
    return connect().execute(sql, params).fetchone()


def schema_version() -> int:
    """The last applied migration, 0 for an empty database."""
    if one("SELECT 1 FROM sqlite_master "
           "WHERE type = 'table' AND name = 'schema_migrations'") is None:
        return 0
    return one("SELECT COALESCE(MAX(version), 0) FROM schema_migrations")[0]


def init() -> None:
    """Apply the migrations that have not run yet. Safe to repeat."""
    # The version is read inside the transaction, so two processes starting
    # at once cannot both apply the same migration.
    with tx() as conn:
        for version in range(schema_version() + 1, len(MIGRATIONS) + 1):
            name = MIGRATIONS[version - 1]
            log.info("applying migration %d (%s)", version, name)
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                for statement in _statements(f):
                    conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations(version) VALUES (?)", (version,))


def _statements(lines):
    """Split a script into statements. executescript() would do it too, but it
    commits first, so a failed migration would stay half applied."""
    buffer = ""
    for line in lines:
        buffer += line
        if sqlite3.complete_statement(buffer):
            yield buffer
            buffer = ""
    if buffer.strip():
        yield buffer
