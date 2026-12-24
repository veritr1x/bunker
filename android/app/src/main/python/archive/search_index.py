"""Literal substring search over the Archive's immutable text index.

The index needs SQLite's FTS5 module. Android's Python is built without it: there the index is left out and
searches scan the text as they did before.
"""

import sqlite3

_RECORD_KEYS = "(key LIKE 'weapon.story.%' OR key LIKE 'report.description.%' OR key LIKE 'cage.memory.description.%')"


def _bigrams(data):
    return " ".join(data[i : i + 2].hex() for i in range(len(data) - 1))


def _has_fts5(db):
    try:
        db.execute("CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(x)")
    except sqlite3.OperationalError:
        return False
    db.execute("DROP TABLE temp.fts5_probe")
    return True


def build_search_index(db):
    """Create and populate the temporary FTS5 search tables for the index."""
    if not _has_fts5(db):
        return
    # Positional bigrams support literal substrings as short as two characters.
    # Hex tokens also index spaces, punctuation and every UTF-8 byte unchanged.
    for table, column, where in (("line", "text", ""), ("text", "value", "WHERE " + _RECORD_KEYS)):
        name = table + "_search"
        db.execute(f"CREATE VIRTUAL TABLE {name} USING fts5(bigrams, content='', columnsize=0)")
        rows = db.execute(f"SELECT rowid, {column} FROM {table} {where}")  # noqa: S608 - identifiers come from the fixed tuple above
        db.executemany(
            f"INSERT INTO {name}(rowid, bigrams) VALUES (?, ?)",  # noqa: S608 - identifiers come from the fixed tuple above
            ((rowid, "all " + _bigrams((value or "").encode("utf-8").lower())) for rowid, value in rows),
        )
        db.execute(f"INSERT INTO {name}({name}) VALUES ('optimize')")  # noqa: S608 - identifier comes from the fixed tuple above


def find_rows(db, query, limit):
    """Find indexed lines and records matching query up to limit rows."""
    # SQLite LIKE folds ASCII and stops at the first NUL. Use the same
    # candidate bytes, including for two-character and non-English queries.
    prefix = query.partition("\0")[0].encode("utf-8").lower()[:12]
    # Limit the index phrase length. The original LIKE verifies the whole query.
    # Every indexed row carries "all" for patterns truncated to zero or one byte.
    phrase = '"' + (_bigrams(prefix) or "all") + '"'
    like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    # The on-disk full-text index only contains the original regional text.
    if (
        db.execute("SELECT 1 FROM sqlite_temp_master WHERE name = 'line'").fetchone()
        or not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'line_search'").fetchone()
    ):
        return _scan_rows(db, like, limit)
    params = (phrase, like, limit)
    lines = db.execute(
        "SELECT scene.id, scene.area, scene.kind, scene.season, scene.chapter, scene.name, line.text, story_group.title "
        "FROM line_search JOIN line ON line.rowid = line_search.rowid JOIN scene ON scene.id = line.scene "
        "LEFT JOIN story_group ON story_group.kind = scene.kind AND story_group.grp = scene.grp "
        "WHERE line_search MATCH ? AND line.text LIKE ? ESCAPE '\\' ORDER BY line_search.rowid LIMIT ?",
        params,
    ).fetchall()
    records = db.execute(
        "SELECT key, value FROM text_search JOIN text ON text.rowid = text_search.rowid "
        "WHERE text_search MATCH ? AND value LIKE ? ESCAPE '\\' ORDER BY text_search.rowid LIMIT ?",
        params,
    ).fetchall()
    return lines, records


def _scan_rows(db, like, limit):
    """The same rows without the index (no FTS5 in this SQLite)."""
    lines = db.execute(
        "SELECT scene.id, scene.area, scene.kind, scene.season, scene.chapter, scene.name, line.text, story_group.title "
        "FROM line JOIN scene ON scene.id = line.scene LEFT JOIN story_group ON story_group.kind = scene.kind "
        "AND story_group.grp = scene.grp WHERE line.text LIKE ? ESCAPE '\\' ORDER BY line.rowid LIMIT ?",
        (like, limit),
    ).fetchall()
    records = db.execute(
        f"SELECT key, value FROM text WHERE {_RECORD_KEYS} AND value LIKE ? ESCAPE '\\' ORDER BY text.rowid LIMIT ?",  # noqa: S608 - static filter
        (like, limit),
    ).fetchall()
    return lines, records
