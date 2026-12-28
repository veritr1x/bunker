"""The launcher builds the Archive's index before it starts the game, when the index is missing or out of date.

The Archive's page shows that same build. Needs fastapi and jinja2.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

import android_archive
import pytest
from archive import app, index
from fastapi.testclient import TestClient

# It starts its own server: scripts/unit_tests.py runs it outside the side-by-side processes.
pytestmark = pytest.mark.serial

ROOT = Path(__file__).resolve().parents[2]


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


class TestImport:
    def test_the_archive_loads_without_the_settings_of_pod_programs(self):
        """The launcher may ask for the index before android_runtime.configure() has named the folders.

        lunar_base.web.config looks for them once, when it is loaded.
        """
        code = "import sys, android_archive; print('lunar_base.web.config' in sys.modules)"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "app")}
        run = subprocess.run(  # noqa: S603 - runs this Python with fixed code
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        )
        assert run.stdout.strip() == "False"


class TestLauncherIndex:
    @pytest.fixture(autouse=True)
    def _fresh_builders(self):
        app._builders.clear()

    @pytest.mark.parametrize("previous", [19, 20, 21, 22, 29, 30, 31, 32, 33])
    def test_existing_index_refreshes_schedule_titles_and_record_tables(self, previous, monkeypatch):
        with tempfile.TemporaryDirectory() as d:
            assets, archive = game_files(Path(d))
            revision = assets / "assets/revisions/0"
            master = assets / "assets/release/20240404193219.bin.e"
            archive.mkdir()
            path = archive / "archive.db"
            old = {**index.signature(revision, master), "format": previous}
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
                db.execute("CREATE TABLE movie(name TEXT PRIMARY KEY, file TEXT, size INT)")
                db.execute("INSERT INTO movie VALUES ('gone', 'gone.mp4', 1)")
                db.executemany(
                    "INSERT INTO meta VALUES (?, ?)",
                    [("signature", json.dumps(old)), ("summary", '{"scenes": 123}'), ("schedule", "{}"), ("schedule:summons", "old")],
                )
            (revision / "resources").mkdir()
            (revision / "resources/mv101.mp4").write_bytes(b"123")
            tabs = [("schedule:summons", "new"), ("schedule:events", "events")]
            tables = {table: [{"id": 7}] for table in index.RECORD_TABLES}
            schedule_calls, search_calls, load_calls = [], [], []

            def schedule_rows(*args, **kwargs):
                schedule_calls.append(args)
                return tabs

            def load_tables(*args, **kwargs):
                load_calls.append(args)
                return tables

            def build_search_index(*args, **kwargs):
                search_calls.append(args)

            monkeypatch.setattr(index, "_schedule_rows", schedule_rows)
            monkeypatch.setattr(index, "load_tables", load_tables)
            monkeypatch.setattr(index, "build_search_index", build_search_index)
            assert index.build(revision, master, path) == {"scenes": 123}
            with closing(sqlite3.connect(path)) as db:
                if previous < 30:
                    assert db.execute("SELECT * FROM movie").fetchall() == [("mv101", "mv101.mp4", 3)]
                    assert db.execute("SELECT * FROM subtitle").fetchall() == []
                else:
                    assert db.execute("SELECT * FROM movie").fetchall() == [("gone", "gone.mp4", 1)]
                assert dict(db.execute("SELECT key, value FROM meta WHERE key GLOB 'schedule*'")) == dict(tabs)
            assert schedule_calls == [(path, revision)]
            if previous >= 29:
                assert load_calls == search_calls == []
                assert index.is_current(path, revision, master)
                return
            assert load_calls == [(master, index.RECORD_TABLES)]
            assert len(search_calls) == int(previous == 19)
            assert index.is_current(path, revision, master)
            with closing(sqlite3.connect(path)) as db:
                for table, expected in tables.items():
                    row = db.execute("SELECT value FROM meta WHERE key=?", ("master:" + table,)).fetchone()
                    assert json.loads(row[0]) == expected

    def test_the_real_build_makes_the_archive_folder(self):
        # A fresh install: the launcher builds the index before the Archive
        # page has ever opened, so files/archive does not exist yet.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            assets, archive = game_files(Path(d))
            assert not (archive.exists())
            failure = ""
            try:
                index.build(assets / "assets/revisions/0", assets / "assets/release/20240404193219.bin.e", archive / "archive.db")
            except Exception as exc:  # the fake master data stops it later
                failure = str(exc)
            assert "unable to open database file" not in failure
            assert archive.is_dir()

    def test_nothing_to_build_without_game_text(self):
        with tempfile.TemporaryDirectory() as folder:
            status = json.loads(android_archive.index_status(str(Path(folder) / "server"), str(Path(folder) / "archive")))
            assert (status["possible"], status["ready"], status["running"]) == (False, False, False)
            built = json.loads(android_archive.build_index(str(Path(folder) / "server"), str(Path(folder) / "archive"), scenario=None))
            assert not built["running"]

    def test_builds_once_then_ready(self, monkeypatch):
        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            release, calls = threading.Event(), []
            monkeypatch.setattr(index, "build", fake_build(release, calls))
            first = json.loads(android_archive.build_index(str(assets), str(archive), scenario=None))
            assert first["possible"] and first["running"] and (not first["ready"])
            time.sleep(0.05)
            second = json.loads(android_archive.build_index(str(assets), str(archive), scenario=None))
            assert (second["running"], second["done"], second["total"], second["step"]) == (True, 1, 2, "Story text")
            release.set()
            for _ in range(100):
                status = json.loads(android_archive.index_status(str(assets), str(archive)))
                if not status["running"]:
                    break
                time.sleep(0.02)
            assert len(calls) == 1
            assert status["ready"]
            assert status["error"] == ""
            # Current: asking again builds nothing.
            monkeypatch.setattr(index, "build", fake_build(release, calls))
            assert json.loads(android_archive.build_index(str(assets), str(archive), scenario=None))["ready"]
            assert len(calls) == 1

    def test_a_link_while_indexing_keeps_its_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            revision = assets / "assets/revisions/0"
            master = assets / "assets/release/20240404193219.bin.e"
            api = app.create_app(revision, master, archive, ROOT / "overlays/python/web/static")
            builder = next(iter(app._builders.values()))
            builder.state["running"] = True
            with TestClient(api, follow_redirects=False) as client:
                for design in ("new", "classic"):
                    client.cookies.set("lunar_design", design)
                    for path in ("/schedule?tab=summons", "/costume/ch008001", "/records?tab=weapons&q=wp005533"):
                        response = client.get(path)
                        assert response.status_code == 200
                        assert response.headers["Cache-Control"] == "no-store"
                        assert 'id="blocks"' in response.text
                        assert "location.reload()" in response.text
                        assert 'location.replace("/")' not in response.text
                builder.state.update(running=False, error="test failure")
                failed = client.get("/schedule?tab=summons")
                assert 'id="retry-index"' in failed.text
                assert "location.reload()" in failed.text

    def test_standalone_factory_owns_static_middleware_and_template_prefix(self, monkeypatch):
        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))
            revision = assets / "assets/revisions/0"
            master = assets / "assets/release/20240404193219.bin.e"
            monkeypatch.setattr(app.Builder, "start", lambda builder: None)
            api = app.create_app(revision, master, archive, ROOT / "overlays/python/web/static")
            with TestClient(api, follow_redirects=False) as client:
                page = client.get("/setup")
                assert page.status_code == 200
                prefix = api.state.static_prefix
                assert f'href="{prefix}/static/css/automata.css"' in page.text
                assert f'href="{prefix}/archive-static/archive.css"' in page.text
                assert page.headers["Cache-Control"] == "no-store"
                assert page.headers["Content-Security-Policy"] == app.POLICY
                versioned = client.get(prefix + "/static/css/automata.css")
                assert versioned.status_code == 200
                assert versioned.headers["Cache-Control"] == "private, max-age=31536000, immutable"
                legacy = client.get("/static/css/automata.css")
                assert legacy.status_code == 200
                assert legacy.headers["Cache-Control"] == "private, no-cache"

    def test_a_failed_build_reports_its_error(self, monkeypatch):
        with tempfile.TemporaryDirectory() as folder:
            assets, archive = game_files(Path(folder))

            def fail_build(*args, **kwargs):
                raise FileNotFoundError("no text")

            monkeypatch.setattr(index, "build", fail_build)
            android_archive.build_index(str(assets), str(archive), scenario=None)
            for _ in range(100):
                status = json.loads(android_archive.index_status(str(assets), str(archive)))
                if not status["running"]:
                    break
                time.sleep(0.02)
            assert (status["ready"], status["error"]) == (False, "no text")

    def test_the_archive_page_shares_the_launchers_build(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "archive.db"
            first = app.shared_builder(Path(folder) / "rev", Path(folder) / "m", db)
            assert app.shared_builder(Path(folder) / "rev", Path(folder) / "m", db) is first
            assert app.shared_builder(Path(folder) / "rev2", Path(folder) / "m", db) is not first
