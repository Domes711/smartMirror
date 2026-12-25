"""SQL of the `*_config` tables, one row per changed setting.

They come in two shapes: shared by everyone, and with a `profileId`. Writes
expect to run inside `db.tx()`.
"""

import json

from features.data import db

_SHARED = {
    "camera": "camera_config",
    "radar": "radar_config",
    "distance": "distance_config",
    "mic": "mic_config",
    "speaker": "speaker_config",
}
_PER_PROFILE = {
    "display": "display_config",
    "core": "core_config",
}


def _values(rows) -> dict:
    return {r["key"]: json.loads(r["value"]) for r in rows}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def shared(device: str) -> dict:
    return _values(db.query(f"SELECT key, value FROM {_SHARED[device]}"))


def save_shared(device: str, values: dict) -> None:
    db.connect().executemany(
        f"INSERT INTO {_SHARED[device]}(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [(key, _json(value)) for key, value in values.items()])


def reset_shared(device: str) -> None:
    db.connect().execute(f"DELETE FROM {_SHARED[device]}")


def for_profile(device: str, profile_id: int) -> dict:
    """Values of the default profile, replaced by those of the person."""
    return _values(db.query(
        f"SELECT c.key, c.value FROM {_PER_PROFILE[device]} c "
        "JOIN profiles p ON p.id = c.profileId "
        "WHERE p.isDefault = 1 OR p.id = ? "
        "ORDER BY p.isDefault DESC", (profile_id,)))


def save_for_profile(device: str, profile_id: int, values: dict) -> None:
    db.connect().executemany(
        f"INSERT INTO {_PER_PROFILE[device]}(profileId, key, value) "
        "VALUES (?, ?, ?) "
        "ON CONFLICT(profileId, key) DO UPDATE SET value = excluded.value",
        [(profile_id, key, _json(value)) for key, value in values.items()])


def reset_for_profile(device: str, profile_id: int) -> None:
    db.connect().execute(
        f"DELETE FROM {_PER_PROFILE[device]} WHERE profileId = ?", (profile_id,))
