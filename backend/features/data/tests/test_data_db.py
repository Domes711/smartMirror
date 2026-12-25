"""Connection, transactions and schema of the database."""

import os
import re
import sqlite3
import threading

import pytest

TABLES = {
    "schema_migrations", "module_install_jobs",
    "profiles", "messages",
    "camera_config", "radar_config", "distance_config", "mic_config",
    "speaker_config", "display_config", "core_config",
    "ai_module_sessions", "ai_module_messages",
    "module_catalog", "module_fields", "module_tags", "module_images",
    "module_screenshots",
    "profile_modules", "scenes", "scene_modules",
}


def table_names(db) -> set:
    return {r["name"] for r in db.query(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def dump(db) -> list:
    return list(db.connect().iterdump())


# --------------------------------------------------------------------------- #
# file and connection
# --------------------------------------------------------------------------- #
def test_the_default_path_is_not_the_old_database(monkeypatch):
    from shared import paths
    for name in ("MIRROR_DATA_DB", "MIRROR_DB", "MIRROR_VAR_DIR"):
        monkeypatch.delenv(name, raising=False)
    assert paths.DATA_DB_PATH == os.path.join(paths.VAR_DIR, "smartmirror.db")
    assert paths.DATA_DB_PATH != paths.DB_PATH


def test_the_path_can_be_overridden(data_db, tmp_path):
    data_db.init()
    assert (tmp_path / "db" / "test.db").exists()


def test_every_connection_has_the_required_settings(data_db):
    def settings():
        return [data_db.one(f"PRAGMA {name}")[0] for name in (
            "foreign_keys", "journal_mode", "synchronous", "busy_timeout")]

    seen = [settings()]

    def other_thread():
        seen.append(settings())
        data_db.close()

    thread = threading.Thread(target=other_thread)
    thread.start()
    thread.join()
    assert seen == [[1, "wal", 1, 15000]] * 2


def test_each_thread_has_its_own_connection(data_db):
    seen = [data_db.connect(), data_db.connect()]

    def other_thread():
        seen.append(data_db.connect())
        data_db.close()

    thread = threading.Thread(target=other_thread)
    thread.start()
    thread.join()
    assert seen[0] is seen[1]
    assert seen[2] is not seen[0]


# --------------------------------------------------------------------------- #
# schema version
# --------------------------------------------------------------------------- #
def test_a_new_database_has_all_tables(data_db):
    assert data_db.schema_version() == 0
    data_db.init()
    assert table_names(data_db) == TABLES
    assert len(TABLES) == 21
    assert data_db.schema_version() == 1


def test_a_second_start_changes_nothing(data_db):
    data_db.init()
    before = dump(data_db)
    data_db.close()
    data_db.init()
    assert dump(data_db) == before


def test_starting_twice_at_once_applies_the_schema_once(data_db):
    errors = []
    barrier = threading.Barrier(4)

    def start():
        try:
            barrier.wait()
            data_db.init()
        except Exception as e:  # noqa: BLE001
            errors.append(e)
        finally:
            data_db.close()

    threads = [threading.Thread(target=start) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert data_db.one("SELECT COUNT(*) FROM schema_migrations")[0] == 1


def test_a_failed_migration_leaves_nothing_behind(data_db, tmp_path, monkeypatch):
    data_db.init()
    broken = tmp_path / "broken.sql"
    broken.write_text("CREATE TABLE extra (id INTEGER);\nCREATE TABLE extra (id INTEGER);\n")
    # os.path.join() returns an absolute second argument as it is.
    monkeypatch.setattr(data_db, "MIGRATIONS", ("schema_v1.sql", str(broken)))
    with pytest.raises(sqlite3.OperationalError):
        data_db.init()
    assert table_names(data_db) == TABLES
    assert data_db.schema_version() == 1


# --------------------------------------------------------------------------- #
# transactions
# --------------------------------------------------------------------------- #
def test_a_transaction_is_saved_whole(data_db):
    data_db.init()
    with data_db.tx() as conn:
        conn.execute("INSERT INTO profiles(name) VALUES ('A')")
        conn.execute("INSERT INTO profiles(name) VALUES ('B')")
    assert data_db.one("SELECT COUNT(*) FROM profiles")[0] == 2


def test_an_error_cancels_the_whole_transaction(data_db):
    data_db.init()
    with pytest.raises(sqlite3.IntegrityError):
        with data_db.tx() as conn:
            conn.execute("INSERT INTO profiles(name) VALUES ('A')")
            conn.execute("INSERT INTO profiles(name) VALUES ('A')")
    assert data_db.one("SELECT COUNT(*) FROM profiles")[0] == 0
    # and the connection can be used again
    with data_db.tx() as conn:
        conn.execute("INSERT INTO profiles(name) VALUES ('A')")


# --------------------------------------------------------------------------- #
# what the schema itself guards
# --------------------------------------------------------------------------- #
def test_times_are_stored_in_the_format_used_in_messages(data_db):
    data_db.init()
    with data_db.tx() as conn:
        conn.execute("INSERT INTO profiles(name) VALUES ('A')")
    created = data_db.one("SELECT createdAt FROM profiles")[0]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", created)


def test_there_can_be_only_one_default_profile(data_db):
    data_db.init()
    with data_db.tx() as conn:
        conn.execute("INSERT INTO profiles(name, isDefault) VALUES ('A', 1)")
        conn.execute("INSERT INTO profiles(name) VALUES ('B')")
        conn.execute("INSERT INTO profiles(name) VALUES ('C')")
    with pytest.raises(sqlite3.IntegrityError):
        with data_db.tx() as conn:
            conn.execute("UPDATE profiles SET isDefault = 1 WHERE name = 'B'")


def test_deleting_a_profile_deletes_only_what_belongs_to_it(data_db):
    data_db.init()
    with data_db.tx() as conn:
        conn.execute(
            "INSERT INTO module_catalog(id, moduleName, source) VALUES (1, 'clock', 'custom')")
        for pid in (1, 2):
            conn.execute("INSERT INTO profiles(id, name) VALUES (?, ?)", (pid, f"P{pid}"))
            conn.execute("INSERT INTO messages(profileId, text, durationS) VALUES (?, 'Hi', 5)", (pid,))
            conn.execute("INSERT INTO display_config(profileId, key, value) VALUES (?, 'contrast', '50')", (pid,))
            conn.execute("INSERT INTO core_config(profileId, key, value) VALUES (?, 'dimTimeoutS', '40')", (pid,))
            conn.execute("INSERT INTO profile_modules(id, profileId, moduleId) VALUES (?, ?, 1)", (pid, pid))
            conn.execute("INSERT INTO scenes(id, profileId) VALUES (?, ?)", (pid, pid))
            conn.execute("INSERT INTO scene_modules(sceneId, profileModuleId, position) VALUES (?, ?, 'top_left')", (pid, pid))
        conn.execute("DELETE FROM profiles WHERE id = 2")
    for table in ("profiles", "messages", "display_config", "core_config",
                  "profile_modules", "scenes", "scene_modules", "module_catalog"):
        assert data_db.one(f"SELECT COUNT(*) FROM {table}")[0] == 1, table


def test_the_number_of_a_deleted_profile_is_not_used_again(data_db):
    data_db.init()
    with data_db.tx() as conn:
        old = conn.execute("INSERT INTO profiles(name) VALUES ('A')").lastrowid
        conn.execute("DELETE FROM profiles")
        new = conn.execute("INSERT INTO profiles(name) VALUES ('A')").lastrowid
    assert new > old
