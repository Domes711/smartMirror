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
