"""Fixture for the tests of `data`: an own temporary database per test."""

import pytest


@pytest.fixture
def data_db(tmp_path, monkeypatch):
    """The db module on an empty file. The schema is not created yet."""
    from features.data import db
    db.close()
    monkeypatch.setenv("MIRROR_DATA_DB", str(tmp_path / "db" / "test.db"))
    yield db
    db.close()


@pytest.fixture
def service(data_db, monkeypatch):
    """service.py on a database with the default profile 1 and person 2."""
    from features.data import service
    monkeypatch.setattr(service.sys_config, "language", lambda: "cs")
    data_db.init()
    with data_db.tx() as conn:
        conn.execute("INSERT INTO profiles(id, name, isDefault) VALUES (1, 'Výchozí', 1)")
        conn.execute("INSERT INTO profiles(id, name) VALUES (2, 'Domesek')")
    return service


@pytest.fixture
def refused(service):
    """`refused(code, function, ...)` - the call must end with this error."""
    def check(code, function, *args, **kwargs):
        with pytest.raises(service.DataError) as error:
            function(*args, **kwargs)
        assert error.value.code == code
    return check


@pytest.fixture
def add_module(data_db):
    """`add_module(name, source, **columns)` - a catalog row, returns its id.
    Everything but `community` is installed unless said otherwise."""
    def add(name, source="installed", **columns):
        if source != "community":
            columns.setdefault("installedAt", "2026-12-01T10:00:00Z")
        columns = {"moduleName": name, "source": source, **columns}
        with data_db.tx() as conn:
            return conn.execute(
                f"INSERT INTO module_catalog({', '.join(columns)}) "
                f"VALUES ({', '.join('?' * len(columns))})",
                tuple(columns.values())).lastrowid
    return add
