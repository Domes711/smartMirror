"""SQL of `module_catalog` and its fields, tags, images and screenshots.

Returns both languages, service.py picks one. Writes expect to run inside
`db.tx()`.
"""

import json

from features.data import db

# Screenshots come first, then images from the internet.
_FIRST_IMAGE = """COALESCE(
    (SELECT assetPath FROM module_screenshots WHERE moduleId = m.id
     ORDER BY sort, id LIMIT 1),
    (SELECT url FROM module_images WHERE moduleId = m.id
     ORDER BY sort, id LIMIT 1))"""

# fold() comes from db.py. SQLite itself ignores case only in ASCII.
_SEARCH = """(instr(fold(m.moduleName || char(10) || m.labelCs || char(10) ||
                        m.labelEn || char(10) || m.descriptionCs || char(10) ||
                        m.descriptionEn), fold(?)) > 0
             OR EXISTS (SELECT 1 FROM module_tags t WHERE t.moduleId = m.id
                        AND instr(fold(t.tag), fold(?)) > 0))"""


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #
def page(offset: int, limit: int, search: str, tag: str,
         installed: bool) -> tuple[list[dict], int]:
    """One page of modules and how many there are in total."""
    where = ["m.installedAt IS NOT NULL" if installed else "m.source <> 'custom'"]
    args = []
    if search:
        where.append(_SEARCH)
        args += [search, search]
    if tag:
        where.append("EXISTS (SELECT 1 FROM module_tags t "
                     "WHERE t.moduleId = m.id AND t.tag = ?)")
        args.append(tag)
    condition = " AND ".join(where)
    rows = db.query(
        f"SELECT m.*, {_FIRST_IMAGE} AS image FROM module_catalog m "
        f"WHERE {condition} ORDER BY m.moduleName COLLATE NOCASE, m.id "
        "LIMIT ? OFFSET ?", (*args, limit, offset))
    total = db.one(
        f"SELECT COUNT(*) FROM module_catalog m WHERE {condition}", args)[0]
    return [dict(r) for r in rows], total


def get(module_id: int) -> dict | None:
    r = db.one("SELECT * FROM module_catalog WHERE id = ?", (module_id,))
    return dict(r) if r else None


def get_by_name(module_name: str) -> dict | None:
    r = db.one("SELECT * FROM module_catalog WHERE moduleName = ?", (module_name,))
    return dict(r) if r else None


def install_states() -> list[dict]:
    return [dict(r) for r in db.query(
        "SELECT id, moduleName, source, installedAt FROM module_catalog")]


def fields(module_id: int) -> list[dict]:
    return [{**dict(r), "options": json.loads(r["optionsJson"] or "null")}
            for r in db.query("SELECT * FROM module_fields WHERE moduleId = ? "
                              "ORDER BY sort, id", (module_id,))]


def images(module_id: int) -> list[str]:
    return [r[0] for table, column in (("module_screenshots", "assetPath"),
                                       ("module_images", "url"))
            for r in db.query(f"SELECT {column} FROM {table} WHERE moduleId = ? "
                              "ORDER BY sort, id", (module_id,))]


def tags(module_id: int) -> list[str]:
    return [r["tag"] for r in db.query(
        "SELECT tag FROM module_tags WHERE moduleId = ? ORDER BY tag",
        (module_id,))]


# --------------------------------------------------------------------------- #
# writing
# --------------------------------------------------------------------------- #
def create(module_name: str, source: str) -> int:
    return db.connect().execute(
        "INSERT INTO module_catalog(moduleName, source) VALUES (?, ?)",
        (module_name, source)).lastrowid


def update(module_id: int, **columns) -> None:
    """Write the given columns. Their names come from code, never from input."""
    names = ", ".join(f"{name} = ?" for name in columns)
    db.connect().execute(f"UPDATE module_catalog SET {names} WHERE id = ?",
                         (*columns.values(), module_id))


def delete(module_id: int) -> None:
    db.connect().execute("DELETE FROM module_catalog WHERE id = ?", (module_id,))


def replace_fields(module_id: int, rows: list[dict]) -> None:
    conn = db.connect()
    conn.execute("DELETE FROM module_fields WHERE moduleId = ?", (module_id,))
    conn.executemany(
        "INSERT INTO module_fields(moduleId, key, labelCs, labelEn, required, "
        "fieldType, placeholder, help, optionsJson, sort) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(module_id, f["key"], f["labelCs"], f["labelEn"], int(f["required"]),
          f["fieldType"], f["placeholder"], f["help"],
          None if f["options"] is None
          else json.dumps(f["options"], ensure_ascii=False, allow_nan=False), i)
         for i, f in enumerate(rows)])
