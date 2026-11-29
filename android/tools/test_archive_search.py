"""The Archive's text search (archive/search_index.py), with SQLite's FTS5 and without it (Android's Python)."""
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app/src/main/python"))
from archive import search_index  # noqa: E402


def database():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE scene (id INTEGER PRIMARY KEY, area, kind, season, chapter, grp, name);
        CREATE TABLE line (scene, seq, text);
        CREATE TABLE story_group (kind, grp, title);
        CREATE TABLE text (key, value);
        INSERT INTO scene VALUES (1, 'main', 'main', 1, 1, 1, 'The Cage');
        INSERT INTO story_group VALUES ('main', 1, 'Chapter 1');
        INSERT INTO line VALUES (1, 1, 'Mama says 100% of it'), (1, 2, 'Nothing here');
        INSERT INTO text VALUES ('weapon.story.1', 'A blade of mama'), ('other.1', 'mama elsewhere');
    """)
    return db


class Search(unittest.TestCase):
    def found(self, db, query):
        lines, records = search_index.find_rows(db, query, 10)
        return [row[6] for row in lines], [row[0] for row in records]

    def test_without_fts5_the_text_is_scanned(self):
        db = database()
        with mock.patch.object(search_index, "_has_fts5", lambda db: False):
            search_index.build_search_index(db)
        self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name = 'line_search'").fetchone())
        self.assertEqual(self.found(db, "mama"), (["Mama says 100% of it"], ["weapon.story.1"]))
        self.assertEqual(self.found(db, "100%"), (["Mama says 100% of it"], []))
        self.assertEqual(self.found(db, "10_"), ([], []))

    def test_the_index_and_the_scan_agree(self):
        db = database()
        if not search_index._has_fts5(db):
            self.skipTest("this SQLite has no FTS5")
        search_index.build_search_index(db)
        self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name = 'line_search'").fetchone())
        for query in ("mama", "100%", "10_", "he"):
            like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            scanned = search_index._scan_rows(db, like, 10)
            self.assertEqual([tuple(r) for r in search_index.find_rows(db, query, 10)[0]], [tuple(r) for r in scanned[0]], query)
            self.assertEqual([tuple(r) for r in search_index.find_rows(db, query, 10)[1]], [tuple(r) for r in scanned[1]], query)


if __name__ == "__main__":
    unittest.main()
