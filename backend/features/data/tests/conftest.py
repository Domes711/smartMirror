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
def service(data_db):
    """service.py on a database with the default profile 1 and person 2."""
    from features.data import service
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
