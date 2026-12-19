#!/usr/bin/env python3
"""The launcher builds the Archive's index before it starts the game, when the
index is missing or out of date; the Archive's page shows that same build.
Needs fastapi and jinja2."""
from contextlib import closing
from pathlib import Path
import json, sqlite3, sys, tempfile, threading, time, unittest
from unittest import mock

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "android/app/src/main/python"), str(root / "upstream/lunar-base/tools")]
import android_archive  # noqa: E402
from archive import app, index  # noqa: E402


def game_files(folder: Path) -> tuple[Path, Path]:
    """Imported game files with English text and the master data in use."""
    assets, archive = folder / "server", folder / "archive"
    (assets / "assets/revisions/0/assetbundle/text/en").mkdir(parents=True)
    (assets / "assets/release").mkdir(parents=True)
    (assets / "assets/release/20240404193219.bin.e").write_bytes(b"master")
    return assets, archive


def fake_build(release: threading.Event, calls: list):
    def build(revision, master, db_path, progress=lambda *a: None, scenario=None):
        calls.append(db_path)
        progress(1, 2, "Story text")
        release.wait(5)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
            db.execute("INSERT INTO meta VALUES ('signature', ?)", (json.dumps(index.signature(revision, master)),))
        return {}
    return build


class LauncherIndex(unittest.TestCase):
    def setUp(self):
        app._builders.clear()

    def test_existing_index_adds_record_tables_and_only_refreshes_older_schedules(self):
        for previous in (19, 20, 21):
            with self.subTest(previous=previous), tempfile.TemporaryDirectory() as d:
                assets, archive = game_files(Path(d))
                revision = assets / "assets/revisions/0"
                master = assets / "assets/release/20240404193219.bin.e"
                archive.mkdir()
                path = archive / "archive.db"
                old = {**index.signature(revision, master), "format": previous}
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
                    db.executemany("INSERT INTO meta VALUES (?, ?)", [
                        ("signature", json.dumps(old)), ("summary", '{"scenes": 123}'),
                        ("schedule", "{}"), ("schedule:summons", "old")])
                tabs = [("schedule:summons", "new"), ("schedule:events", "events")]
                tables = {table: [{"id": 7}] for table in index.RECORD_TABLES}
                with mock.patch.object(index, "_schedule_rows", return_value=tabs) as schedule, \
                        mock.patch.object(index, "load_tables", return_value=tables) as load, \
                        mock.patch.object(index, "build_search_index") as search:
                    self.assertEqual(index.build(revision, master, path), {"scenes": 123})
                load.assert_called_once_with(master, index.RECORD_TABLES)
                self.assertEqual(schedule.call_count, int(previous < 21))
                self.assertEqual(search.call_count, int(previous == 19))
                self.assertTrue(index.is_current(path, revision, master))
                with closing(sqlite3.connect(path)) as db:
                    expected = dict(tabs) if previous < 21 else {"schedule": "{}", "schedule:summons": "old"}
                    self.assertEqual(dict(db.execute("SELECT key, value FROM meta WHERE key GLOB 'schedule*'")), expected)
                    for table in tables:
                        row = db.execute("SELECT value FROM meta WHERE key=?", ("master:" + table,)).fetchone()
                        self.assertEqual(json.loads(row[0]), tables[table])

    def test_the_real_build_makes_the_archive_folder(self):
        # A fresh install: the launcher builds the index before the Archive
        # page has ever opened, so files/archive does not exist yet.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            assets, archive = game_files(Path(d))
            self.assertFalse(archive.exists())
            try:
                index.build(assets / "assets/revisions/0", assets / "assets/release/20240404193219.bin.e", archive / "archive.db")
            except Exception as exc:  # the fake master data stops it later
                self.assertNotIn("unable to open database file", str(exc))
            self.assertTrue(archive.is_dir())

    def test_nothing_to_build_without_game_text(self):
        with tempfile.TemporaryDirectory() as folder:
            status = json.loads(android_archive.index_status(str(Path(folder) / "server"), str(Path(folder) / "archive")))
            self.assertEqual((status["possible"], status["ready"], status["running"]), (False, False, False))
            self.assertEqual(json.loads(android_archive.build_index(str(Path(folder) / "server"), str(Path(folder) / "archive"),
                                                                    scenario=None))["running"], False)

    def test_builds_once_then_ready(self):
        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            release, calls = threading.Event(), []
            with mock.patch.object(index, "build", fake_build(release, calls)):
                first = json.loads(android_archive.build_index(str(assets), str(archive), scenario=None))
                self.assertTrue(first["possible"] and first["running"] and not first["ready"])
                time.sleep(.05)
                second = json.loads(android_archive.build_index(str(assets), str(archive), scenario=None))
                self.assertEqual((second["running"], second["done"], second["total"], second["step"]), (True, 1, 2, "Story text"))
                release.set()
                for _ in range(100):
                    status = json.loads(android_archive.index_status(str(assets), str(archive)))
                    if not status["running"]:
                        break
                    time.sleep(.02)
            self.assertEqual(len(calls), 1)
            self.assertTrue(status["ready"])
            self.assertEqual(status["error"], "")
            # Current: asking again builds nothing.
            with mock.patch.object(index, "build", fake_build(release, calls)):
                self.assertTrue(json.loads(android_archive.build_index(str(assets), str(archive), scenario=None))["ready"])
            self.assertEqual(len(calls), 1)

    def test_a_link_while_indexing_keeps_its_destination(self):
        from fastapi.testclient import TestClient

        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            revision = assets / "assets/revisions/0"
            master = assets / "assets/release/20240404193219.bin.e"
            api = app.create_app(revision, master, archive, root / "overlays/python/web/static")
            builder = next(iter(app._builders.values()))
            builder.state["running"] = True
            with TestClient(api, follow_redirects=False) as client:
                for design in ("new", "classic"):
                    client.cookies.set("lunar_design", design)
                    for path in ("/schedule?tab=summons", "/costume/ch008001", "/records?tab=weapons&q=wp005533"):
                        response = client.get(path)
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                        self.assertIn('id="blocks"', response.text)
                        self.assertIn("location.reload()", response.text)
                        self.assertNotIn('location.replace("/")', response.text)
                builder.state.update(running=False, error="test failure")
                failed = client.get("/schedule?tab=summons")
                self.assertIn('id="retry-index"', failed.text)
                self.assertIn("location.reload()", failed.text)

    def test_standalone_factory_owns_static_middleware_and_template_prefix(self):
        from fastapi.testclient import TestClient

        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            revision = assets / "assets/revisions/0"
            master = assets / "assets/release/20240404193219.bin.e"
            with mock.patch.object(app.Builder, "start", lambda builder: None):
                api = app.create_app(revision, master, archive, root / "overlays/python/web/static")
                with TestClient(api, follow_redirects=False) as client:
                    page = client.get("/setup")
                    self.assertEqual(page.status_code, 200)
                    prefix = api.state.static_prefix
                    self.assertIn(f'href="{prefix}/static/css/automata.css"', page.text)
                    self.assertIn(f'href="{prefix}/archive-static/archive.css"', page.text)
                    self.assertEqual(page.headers["Cache-Control"], "no-store")
                    self.assertEqual(page.headers["Content-Security-Policy"], app.POLICY)
                    versioned = client.get(prefix + "/static/css/automata.css")
                    self.assertEqual(versioned.status_code, 200)
                    self.assertEqual(versioned.headers["Cache-Control"], "private, max-age=31536000, immutable")
                    legacy = client.get("/static/css/automata.css")
                    self.assertEqual(legacy.status_code, 200)
                    self.assertEqual(legacy.headers["Cache-Control"], "private, no-cache")

    def test_a_failed_build_reports_its_error(self):
        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            with mock.patch.object(index, "build", side_effect=FileNotFoundError("no text")):
                android_archive.build_index(str(assets), str(archive), scenario=None)
                for _ in range(100):
                    status = json.loads(android_archive.index_status(str(assets), str(archive)))
                    if not status["running"]:
                        break
                    time.sleep(.02)
            self.assertEqual((status["ready"], status["error"]), (False, "no text"))

    def test_the_archive_page_shares_the_launchers_build(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "archive.db"
            first = app.shared_builder(Path(folder) / "rev", Path(folder) / "m", db)
            self.assertIs(app.shared_builder(Path(folder) / "rev", Path(folder) / "m", db), first)
            self.assertIsNot(app.shared_builder(Path(folder) / "rev2", Path(folder) / "m", db), first)


if __name__ == "__main__":
    unittest.main()
