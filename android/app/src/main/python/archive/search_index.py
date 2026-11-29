"""Literal substring search over the Archive's immutable text index.

The index needs SQLite's FTS5 module. Android's Python is built without it: there the index is left out and
searches scan the text as they did before."""

import json
import sqlite3
from contextlib import closing

from pod_database import database_uri

_RECORD_KEYS = ("(key LIKE 'weapon.story.%' OR key LIKE 'report.description.%' "
                "OR key LIKE 'cage.memory.description.%')")


def _bigrams(data):
    return " ".join(data[i:i + 2].hex() for i in range(len(data) - 1))


def _has_fts5(db):
    try:
        db.execute("CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(x)")
    except sqlite3.OperationalError:
        return False
    db.execute("DROP TABLE temp.fts5_probe")
    return True


def build_search_index(db):
    if not _has_fts5(db):
        return
    # Positional bigrams support literal substrings as short as two characters.
    # Hex tokens also index spaces, punctuation and every UTF-8 byte unchanged.
    for table, column, where in (("line", "text", ""), ("text", "value", "WHERE " + _RECORD_KEYS)):
        name = table + "_search"
        db.execute(f"CREATE VIRTUAL TABLE {name} USING fts5(bigrams, content='', columnsize=0)")
        rows = db.execute(f"SELECT rowid, {column} FROM {table} {where}")
        db.executemany(f"INSERT INTO {name}(rowid, bigrams) VALUES (?, ?)",
                       ((rowid, "all " + _bigrams((value or "").encode("utf-8").lower())) for rowid, value in rows))
        db.execute(f"INSERT INTO {name}({name}) VALUES ('optimize')")


def upgrade_search_index(path, signature):
    """Reuse a format-19 index when the original catalog and master still match."""
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(database_uri(path, "mode=rw"), uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            meta = dict(db.execute("SELECT key, value FROM meta WHERE key IN ('signature', 'summary')"))
            if json.loads(meta["signature"]) != {**signature, "format": 19}:
                return None
            summary = json.loads(meta["summary"])
            build_search_index(db)
            db.execute("UPDATE meta SET value = ? WHERE key = 'signature'", (json.dumps(signature),))
            return summary
    except (sqlite3.DatabaseError, KeyError, ValueError):
        # A partial or incompatible cache uses the normal rebuild and atomic replacement.
        return None


def find_rows(db, query, limit):
    # SQLite LIKE folds ASCII and stops at the first NUL. Use the same
    # candidate bytes, including for two-character and non-English queries.
    prefix = query.partition("\0")[0].encode("utf-8").lower()[:12]
    # Limit the index phrase length. The original LIKE verifies the whole query.
    # Every indexed row carries "all" for patterns truncated to zero or one byte.
    phrase = '"' + (_bigrams(prefix) or "all") + '"'
    like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'line_search'").fetchone():
        return _scan_rows(db, like, limit)
    params = (phrase, like, limit)
    lines = db.execute(
        "SELECT scene.id, scene.area, scene.kind, scene.season, scene.chapter, scene.name, line.text, story_group.title "
        "FROM line_search JOIN line ON line.rowid = line_search.rowid JOIN scene ON scene.id = line.scene "
        "LEFT JOIN story_group ON story_group.kind = scene.kind AND story_group.grp = scene.grp "
        "WHERE line_search MATCH ? AND line.text LIKE ? ESCAPE '\\' ORDER BY line_search.rowid LIMIT ?", params).fetchall()
    records = db.execute(
        "SELECT key, value FROM text_search JOIN text ON text.rowid = text_search.rowid "
        "WHERE text_search MATCH ? AND value LIKE ? ESCAPE '\\' ORDER BY text_search.rowid LIMIT ?", params).fetchall()
    return lines, records


def _scan_rows(db, like, limit):
    """The same rows without the index (no FTS5 in this SQLite)."""
    lines = db.execute(
        "SELECT scene.id, scene.area, scene.kind, scene.season, scene.chapter, scene.name, line.text, story_group.title "
        "FROM line JOIN scene ON scene.id = line.scene LEFT JOIN story_group ON story_group.kind = scene.kind "
        "AND story_group.grp = scene.grp WHERE line.text LIKE ? ESCAPE '\\' ORDER BY line.rowid LIMIT ?", (like, limit)).fetchall()
    records = db.execute(
        f"SELECT key, value FROM text WHERE {_RECORD_KEYS} AND value LIKE ? ESCAPE '\\' ORDER BY text.rowid LIMIT ?",
        (like, limit)).fetchall()
    return lines, records
