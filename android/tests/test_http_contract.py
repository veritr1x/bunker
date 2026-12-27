"""Characterization tests for the external HTTP contract.

These pin current observable behaviour of Pod Programs, the Archive, the second
screen runtime, served mode, and the game guard before the HTTP layer is
rewritten. Where the current code has a known quirk (e.g. auth short-circuits
skipping security/cache headers) the test says so explicitly.

Needs the uv environment and the prepared Tools sources
(scripts/prepare.py), like test_pods_served.py.
"""

from __future__ import annotations

import json
import re
import socket
import sqlite3
import tempfile
import wave
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from zipfile import BadZipFile

import android_archive
import android_calendar
import android_patcher
import android_platforms
import android_players
import android_runtime
import archive.app as archive_app
import bunker_http.static as static_core
import bunker_text
import desktop_runtime
import pytest
import second_battle
import second_map
import second_runtime
from archive import index
from bunker_http import RESTART_DEVICES, GameGuard, ResponseHeadersMiddleware
from external_mods import pages
from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from http_testlib import configured_runtime, run_serializer_slot_probe

PODS_ORIGIN = "http://testserver"
LAN_HOST = "0.0.0.0"  # noqa: S104  # the LAN-serving path under test binds all interfaces
PODS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
)
ARCHIVE_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self' blob:; media-src 'self'; frame-ancestors 'none'; "
    "form-action 'self'; base-uri 'none'"
)


def workspace() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory()


def _route_paths(app):
    return {getattr(route, "path", None) for route in app.routes}


def _local_hostname():
    return socket.gethostname().split(".")[0]


class HTTPTestBase:
    _cleanups: ExitStack

    @pytest.fixture(autouse=True)
    def _cleanup_stack(self):
        self._cleanups = ExitStack()
        yield
        self._cleanups.close()


class TestPodProgramsHTTP(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _pod_programs_fixture(self, _cleanup_stack):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        work = Path(self.temp.name)
        self.assets, self.tools, self.saves = work / "server", work / "tools", work / "saves"
        with configured_runtime(self.saves, self.assets, self.tools, lambda *a: "{}", print):
            yield

    @pytest.fixture
    def app_client_factory(self, _pod_programs_fixture):
        def app_client(served=False, names=(), base_url=PODS_ORIGIN):
            app = android_runtime.create_app("token", PODS_ORIGIN, served=served, names=names)
            client = TestClient(app, base_url=base_url, follow_redirects=False)
            client.cookies.set("lunar_tools", "token")
            return app, client

        return app_client

    def test_local_auth_rejects_bad_cookie_or_host_with_pods_envelope(self, app_client_factory):
        _, c = app_client_factory()
        c.cookies.clear()
        expected = {"ok": False, "error": bunker_text.t("common.private_session_required")}
        for headers in ({}, {"host": "evil.example"}):
            r = c.get("/bunker/state", headers=headers)
            assert r.status_code == 403
            assert r.json() == expected
        c.cookies.set("lunar_tools", "wrong")
        r = c.get("/bunker/state")
        assert r.status_code == 403
        assert r.json() == expected
        # Current quirk: short-circuit auth responses have no security/cache headers.
        assert "content-security-policy" not in r.headers
        assert "x-content-type-options" not in r.headers
        assert "cache-control" not in r.headers
        # Host rejection runs before Origin validation too.
        r = c.post("/no-such-route", headers={"host": "evil.example", "Origin": "http://evil.example"})
        assert r.status_code == 403
        assert r.json() == expected
        assert "content-security-policy" not in r.headers

    def test_valid_local_auth_state_shape_and_security_headers(self, app_client_factory):
        _, c = app_client_factory()
        r = c.get("/bunker/state")
        assert r.status_code == 200
        body = r.json()
        assert isinstance(body["live"], bool)
        assert body["safe"] == sorted(android_runtime.LIVE_SAFE)
        assert r.headers["content-security-policy"] == PODS_CSP
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["content-type"] == "application/json"

    def test_origin_policy_and_precedence(self, app_client_factory):
        _, c = app_client_factory()
        bad = {"Origin": "http://evil.example"}
        ok = {"Origin": PODS_ORIGIN}
        # GET/HEAD are not Origin-checked.
        assert c.get("/bunker/state", headers=bad).status_code == 200
        head = c.head("/bunker/state", headers=bad)
        assert head.status_code == 405  # GET route has no automatic HEAD; not an Origin 403
        assert head.status_code != 403
        # Non-GET requires absent or exact Origin.
        for headers in (bad, {"Origin": "null"}):
            r = c.post("/no-such-route", headers=headers)
            assert r.status_code == 403
            assert r.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
        assert c.post("/no-such-route").status_code == 404
        assert c.post("/no-such-route", headers=ok).status_code == 404
        # Cookie and Host/cookie admission run before the Origin check.
        c.cookies.set("lunar_tools", "wrong")
        r = c.post("/no-such-route", headers={"Origin": "http://evil.example"})
        assert r.status_code == 403
        assert r.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}
        c.cookies.set("lunar_tools", "token")
        r = c.post("/no-such-route", headers={"host": "evil.example", "Origin": "http://evil.example"})
        assert r.status_code == 403
        assert r.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}

    def test_default_not_found_and_method_not_allowed_shapes(self, app_client_factory):
        _, c = app_client_factory()
        r = c.get("/no-such-route")
        assert r.status_code == 404
        assert r.json() == {"detail": "Not Found"}
        assert r.headers["content-type"] == "application/json"
        assert r.headers["content-security-policy"] == PODS_CSP
        assert r.headers["cache-control"] == "no-store"
        r = c.get("/backups/create")
        assert r.status_code == 405
        assert r.json() == {"detail": "Method Not Allowed"}
        assert r.headers["cache-control"] == "no-store"
        r = c.get("/users/not-an-int")
        assert r.status_code == 422
        assert "detail" in r.json()
        assert r.headers["content-type"] == "application/json"

    def test_static_cache_rules_and_etag_head(self, app_client_factory):
        app, c = app_client_factory()
        prefix = app.state.static_prefix
        versioned = prefix + "/static/css/automata.css"
        for method in ("get", "head"):
            r = getattr(c, method)(versioned)
            assert r.status_code == 200
            assert r.headers["cache-control"] == "private, max-age=31536000, immutable"
            if method == "get":
                assert r.headers["content-type"] == "text/css; charset=utf-8"
        # HEAD bypasses Origin validation like GET; static files answer it.
        assert c.head(versioned, headers={"Origin": "http://evil.example"}).status_code == 200
        legacy = c.get("/static/css/automata.css")
        assert legacy.status_code == 200
        assert legacy.headers["content-type"] == "text/css; charset=utf-8"
        assert legacy.headers["cache-control"] == "private, no-cache"
        etag = legacy.headers["etag"]
        cached = c.get("/static/css/automata.css", headers={"If-None-Match": etag})
        assert cached.status_code == 304
        assert cached.headers["cache-control"] == "private, no-cache"
        missing = c.get("/static/missing.css")
        assert missing.status_code == 404
        assert missing.headers["cache-control"] == "no-store"
        versioned_missing = c.get(prefix + "/static/missing.css")
        assert versioned_missing.status_code == 404
        assert versioned_missing.headers["cache-control"] == "no-store"
        # Auth runs before static files in local mode (both versioned and legacy URLs).
        c.cookies.clear()
        assert c.get(versioned).status_code == 403
        assert c.get("/static/css/automata.css").status_code == 403

    @pytest.fixture
    def guarded_app_factory(self, app_client_factory, monkeypatch):
        @contextmanager
        def guarded_app(*, served=False, live=True, close_error="", pause_error="", resume_error=""):
            live_box = {"live": live}
            calls = {"close": 0, "pause": 0, "resume": []}
            self._cleanups.callback(setattr, self, "guard_calls", None)

            def close():
                calls["close"] += 1
                return close_error

            def pause():
                calls["pause"] += 1
                return pause_error

            def resume(title=True):
                calls["resume"].append(bool(title))
                return resume_error

            with monkeypatch.context() as patch:
                patch.setattr(android_runtime, "LIVE_SAFE", frozenset({"/_test/safe"}))
                patch.setattr(android_runtime, "CLOSES", frozenset({"/_test/close"}))
                patch.setattr(android_runtime, "game_live", lambda: live_box["live"])
                patch.setattr(android_runtime, "close_game", close)
                patch.setattr(android_runtime, "pause_game", pause)
                patch.setattr(android_runtime, "resume_game", resume)
                origin = "http://192.168.1.5:8090" if served else PODS_ORIGIN
                app, c = app_client_factory(served=served, base_url=origin)
                app.state.served = served
                mode = {"response": ("ok", 200)}
                called = {"handler": 0}

                @app.get("/_test/read")
                def read():
                    called["handler"] += 1
                    return {"ok": True}

                @app.post("/_test/safe")
                def safe():
                    called["handler"] += 1
                    return {"ok": True}

                @app.post("/_test/close")
                def close_route():
                    called["handler"] += 1
                    return JSONResponse({"next": android_runtime.next_step()}) if served else {"ok": True}

                @app.post("/_test/action")
                def action():
                    called["handler"] += 1
                    kind = mode["response"][0]
                    if kind == "raise":
                        raise RuntimeError("boom")
                    if kind == "unchanged":
                        return JSONResponse({"ok": True}, headers={"X-Bunker-Unchanged": "1"})
                    if kind == "keep":
                        return JSONResponse({"ok": True}, headers={"X-Bunker-Keep-Playing": "1"})
                    if kind == "error400":
                        return JSONResponse({"ok": False}, status_code=400)
                    if kind == "redirect_error":
                        return RedirectResponse("/x?error=nope", status_code=303)
                    if kind == "redirect_message":
                        return RedirectResponse("/x?message=done", status_code=303)
                    return JSONResponse({"ok": True})

                yield {"app": app, "client": c, "origin": origin, "calls": calls, "live": live_box, "mode": mode, "called": called}

        return guarded_app

    def test_game_guard_live_safe_close_and_no_live(self, guarded_app_factory):
        with guarded_app_factory(live=False) as g:
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            assert r.status_code == 200
            assert g["calls"] == {"close": 0, "pause": 0, "resume": []}
        with guarded_app_factory(live=True) as g:
            c = g["client"]
            assert c.get("/_test/read").status_code == 200
            assert g["calls"]["pause"] == 0
            assert c.post("/_test/safe", headers={"Origin": PODS_ORIGIN}).status_code == 200
            assert g["calls"]["pause"] == 0
            r = c.post("/_test/close", headers={"Origin": PODS_ORIGIN})
            assert r.status_code == 200
            assert g["calls"] == {"close": 1, "pause": 0, "resume": []}

    @pytest.mark.parametrize(
        ("kind", "title"),
        [
            ("ok", True),
            ("unchanged", False),
            ("keep", False),
            ("error400", False),
            ("redirect_error", False),
            ("redirect_message", True),
        ],
        ids=["ok", "unchanged", "keep", "error400", "redirect_error", "redirect_message"],
    )
    def test_game_guard_ordinary_mutation_resume_title_decisions(self, guarded_app_factory, kind, title):
        with guarded_app_factory(live=True) as g:
            g["mode"]["response"] = (kind, 200)
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            assert r.status_code not in (403, 500)
            assert g["calls"]["pause"] == 1
            assert g["calls"]["resume"] == [title]

    def test_game_guard_error_paths(self, guarded_app_factory, monkeypatch):
        with guarded_app_factory(live=True, close_error="closed failed") as g:
            r = g["client"].post("/_test/close", headers={"Origin": PODS_ORIGIN})
            assert r.status_code == 500
            assert r.json() == {"ok": False, "error": "closed failed"}
            assert g["called"]["handler"] == 0
        with guarded_app_factory(live=True, pause_error="pause failed") as g:
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            assert r.status_code == 500
            assert r.json() == {"ok": False, "error": "pause failed"}
            assert g["called"]["handler"] == 0
        warnings = []

        def warning(*args, **kwargs):
            warnings.append((args, kwargs))

        with monkeypatch.context() as patch:
            patch.setattr(android_runtime.log, "warning", warning)
            with guarded_app_factory(live=True, resume_error="resume failed") as g:
                r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
                assert r.status_code == 200
                assert g["calls"]["resume"] == [True]
                assert len(warnings) == 1
        with guarded_app_factory(live=True) as g:
            g["mode"]["response"] = ("raise", 200)
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            assert r.status_code == 500
            assert r.json() == {"ok": False, "error": "boom"}
            assert g["calls"]["resume"] == [True]

    def test_served_close_path_skips_close_and_uses_restart_context(self, guarded_app_factory):
        with guarded_app_factory(served=True, live=True) as g:
            r = g["client"].post("/_test/close", headers={"Origin": g["origin"]})
            assert r.status_code == 200
            assert r.json() == {"next": bunker_text.t("pods.runtime.restart_devices")}
            assert g["calls"]["close"] == 0
            assert g["calls"]["pause"] == 1
            assert g["calls"]["resume"] == [True]


class TestArchiveHTTP(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _archive_fixture(self, _cleanup_stack, monkeypatch):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        work = Path(self.temp.name)
        self.assets, self.archive, self.tools, self.saves = (work / "server", work / "archive", work / "tools", work / "saves")
        (self.assets / "assets/revisions/0/assetbundle/text/en").mkdir(parents=True)
        (self.assets / "assets/release").mkdir(parents=True)
        (self.assets / "assets/release/20240404193219.bin.e").write_bytes(b"master")
        with configured_runtime(self.saves, self.assets, self.tools, lambda *a: "{}", print):
            # Stub the background index builder: /setup and IndexPending pages call
            # Builder.start(), which would otherwise leave an archive-index thread
            # running against the temp fixture after the test cleans it up.
            self.builder_starts = 0

            def record_start(builder):
                self.builder_starts += 1

            with monkeypatch.context() as patch:
                patch.setattr(archive_app.Builder, "start", record_start)
                yield

    @pytest.fixture
    def make_app_factory(self, _archive_fixture):
        def make_app(served=False, names=()):
            converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}
            app = android_archive.create_app(
                self.assets, self.archive, "token", PODS_ORIGIN, converters=converters, served=served, names=names
            )
            client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
            if not served:
                client.cookies.set("lunar_archive", "token")
            return app, client

        return make_app

    def test_local_auth_and_quirk(self, make_app_factory):
        _, c = make_app_factory()
        c.cookies.clear()
        r = c.get("/api/status")
        assert r.status_code == 403
        assert r.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}
        assert r.headers["content-type"] == "application/json"
        assert "cache-control" not in r.headers
        assert "content-security-policy" not in r.headers
        assert "x-content-type-options" not in r.headers
        c.cookies.set("lunar_archive", "wrong")
        assert c.get("/api/status").status_code == 403
        assert c.get("/api/status", headers={"host": "evil.example"}).status_code == 403

    def test_headers_setup_status_and_static(self, make_app_factory):
        app, c = make_app_factory()
        status = c.get("/api/status")
        assert status.status_code == 200
        assert set(status.json()) == {"running", "done", "total", "step", "error", "ready"}
        assert status.headers["content-type"] == "application/json"
        assert status.headers["cache-control"] == "no-store"
        assert status.headers["content-security-policy"] == ARCHIVE_CSP
        assert status.headers["x-content-type-options"] == "nosniff"
        setup = c.get("/setup")
        assert setup.status_code == 200
        assert setup.headers["content-type"] == "text/html; charset=utf-8"
        assert setup.headers["cache-control"] == "no-store"
        assert setup.headers["content-security-policy"] == ARCHIVE_CSP
        assert b'id="blocks"' in setup.content
        assert b'role="progressbar"' in setup.content
        assert b'id="step"' in setup.content
        assert self.builder_starts == 1
        r = c.get("/")
        assert r.status_code == 307
        assert r.headers["location"] == "/setup"
        assert r.headers["cache-control"] == "no-store"
        prefix = app.state.static_prefix
        for url, cache in (
            (prefix + "/static/css/automata.css", "private, max-age=31536000, immutable"),
            ("/static/css/automata.css", "private, no-cache"),
        ):
            s = c.get(url)
            assert s.status_code == 200, url
            assert s.headers["content-type"] == "text/css; charset=utf-8", url
            assert s.headers["cache-control"] == cache, url
        assert c.get("/static/missing.css").headers["cache-control"] == "no-store"

    def test_core_archive_mounts_static_once_and_installs_core_middleware(self, make_app_factory, monkeypatch):
        compute = static_core.compute_static_prefix
        digest_calls = []
        reload_calls = []
        original_reload = bunker_text.reload

        def counted(*args, **kwargs):
            digest_calls.append(args)
            return compute(*args, **kwargs)

        def legacy_mount(*args, **kwargs):
            raise AssertionError("legacy archive static mount used")

        def counted_reload(*args, **kwargs):
            reload_calls.append(args)
            return original_reload(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(static_core, "compute_static_prefix", counted)
            patch.setattr(archive_app.pod_static, "mount", legacy_mount)
            patch.setattr(bunker_text, "reload", counted_reload)
            app, client = make_app_factory()
            setup = client.get("/setup")
            assert setup.status_code == 200
            prefix = app.state.static_prefix
            assert f'href="{prefix}/static/css/automata.css"' in setup.text
            assert f'href="{prefix}/archive-static/archive.css"' in setup.text
            assert len(reload_calls) == 1
            assert client.get("/static/css/automata.css").status_code == 200
            assert len(reload_calls) == 1
        assert len(digest_calls) == 1
        paths = [getattr(route, "path", None) for route in app.routes]
        for path in (prefix + "/static", prefix + "/archive-static", "/static", "/archive-static"):
            assert paths.count(path) == 1, path
        assert sum(1 for middleware in app.user_middleware if middleware.cls is ResponseHeadersMiddleware) == 1

    def test_ready_index_setup_redirects_to_home(self, make_app_factory):
        self.archive.mkdir(parents=True)
        revision = self.assets / "assets/revisions/0"
        master = self.assets / "assets/release/20240404193219.bin.e"
        with closing(sqlite3.connect(self.archive / "archive.db")) as db, db:
            db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
            db.execute("INSERT INTO meta VALUES ('signature', ?)", (json.dumps(index.signature(revision, master)),))
        _, c = make_app_factory()
        status = c.get("/api/status")
        assert status.status_code == 200
        assert status.json()["ready"]
        setup = c.get("/setup")
        assert setup.status_code == 307
        assert setup.headers["location"] == "/"
        assert setup.headers["cache-control"] == "no-store"
        assert setup.headers["content-security-policy"] == ARCHIVE_CSP
        assert self.builder_starts == 0

    def test_origin_served_auth_and_read_only_post(self, make_app_factory):
        _, c = make_app_factory()
        # Before the index is built, index-backed pages show the progress page
        # at the requested URL rather than a 500; setup retry is the only POST.
        story = c.get("/story")
        assert story.status_code == 200
        assert story.headers["content-type"] == "text/html; charset=utf-8"
        assert story.headers["cache-control"] == "no-store"
        assert story.headers["content-security-policy"] == ARCHIVE_CSP
        assert b'id="blocks"' in story.content
        assert b'role="progressbar"' in story.content
        assert b'id="step"' in story.content
        assert self.builder_starts == 1
        retry = c.post("/setup/retry", headers={"Origin": PODS_ORIGIN})
        assert retry.status_code == 303
        assert retry.headers["location"] == "/setup"
        assert self.builder_starts == 2
        missing = c.get("/no-such-route")
        assert missing.status_code == 404
        assert missing.json() == {"detail": "Not Found"}
        assert missing.headers["content-type"] == "application/json"
        assert missing.headers["cache-control"] == "no-store"
        bad = {"Origin": "http://evil.example"}
        assert c.post("/api/status", headers=bad).status_code == 403
        assert c.post("/api/status", headers={"Origin": PODS_ORIGIN}).status_code == 405
        _app, served = make_app_factory(served=True, names=("studio.local",))
        served.base_url = "http://192.168.1.5:8091"
        assert served.get("/api/status", headers={"host": "192.168.1.5:8091"}).status_code == 200
        bad_host = served.get("/api/status", headers={"host": "evil.example"})
        assert bad_host.status_code == 403
        assert bad_host.json() == {"ok": False, "error": bunker_text.t("common.unknown_host")}
        bad_both = served.post("/setup/retry", headers={"host": "evil.example", "Origin": "http://evil.example"})
        assert bad_both.status_code == 403
        assert bad_both.json() == {"ok": False, "error": bunker_text.t("common.unknown_host")}
        bad_origin = served.post("/setup/retry", headers={"host": "192.168.1.5:8091", "Origin": "http://evil.example"})
        assert bad_origin.status_code == 403
        assert bad_origin.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
        allowed = served.post("/no-such-route", headers={"host": "192.168.1.5:8091", "Origin": "http://192.168.1.5:8091"})
        assert allowed.status_code == 404


class TestArchiveMediaHTTP(HTTPTestBase):
    """Archive media routes on a tiny temporary asset tree and index."""

    PNG = b"\x89PNG\r\n\x1a\narchive-png"

    @pytest.fixture(autouse=True)
    def _archive_media_fixture(self, _cleanup_stack):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.assets, self.archive_dir, self.tools, self.saves = (
            self.work / "server",
            self.work / "archive",
            self.work / "tools",
            self.work / "saves",
        )
        self.revision = self.assets / "assets/revisions/0"
        self.bundle = self.revision / "assetbundle"
        (self.bundle / "text/en").mkdir(parents=True)
        (self.assets / "assets/release").mkdir(parents=True)
        self.master = self.assets / "assets/release/20240404193219.bin.e"
        self.master.write_bytes(b"master")
        with configured_runtime(self.saves, self.assets, self.tools, lambda *a: "{}", print):
            self.failures = {}
            self.write_fixtures()
            self.write_index()
            yield

    def write_fixtures(self):
        for path, data in (
            ("ui/still/picture.assetbundle", b"image"),
            ("audio/bgm/bgm_1_1.assetbundle", b"audio"),
            ("3d/actor/ch008001/mesh/sk_ch008001.assetbundle", b"mesh"),
            ("3d/background/unique/bg007001/bg007001.assetbundle", b"environment"),
            ("3d/motion/ch008/general/anim_tw_ch008_idle.assetbundle", b"clip"),
        ):
            target = self.bundle / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        resources = self.revision / "resources"
        resources.mkdir(parents=True)
        (resources / "intro.mp4").write_bytes(b"mp4-bytes")
        (resources / "notes.txt").write_bytes(b"not a movie")

    def write_index(self):
        self.archive_dir.mkdir(parents=True)
        with sqlite3.connect(self.archive_dir / "archive.db") as db:
            db.executescript("""
                CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE text(key TEXT PRIMARY KEY, value TEXT, folder TEXT);
                CREATE TABLE text_local(lang TEXT, key TEXT, value TEXT, PRIMARY KEY(lang, key));
                CREATE TABLE scene(id INTEGER PRIMARY KEY, area TEXT, kind TEXT, season INT, chapter INT, grp TEXT,
                                   name TEXT, sort INT, lines INT);
                CREATE TABLE line(scene INT, seq INT, text TEXT, voice TEXT, key TEXT, speaker TEXT);
                CREATE TABLE movie(name TEXT PRIMARY KEY, file TEXT, size INT);
                CREATE TABLE costume(asset TEXT PRIMARY KEY, character INT, costume INT, rarity INT);
                CREATE TABLE image(category TEXT, grp TEXT, name TEXT, path TEXT PRIMARY KEY, title TEXT, section TEXT,
                                   sort INT);
                CREATE TABLE character_voice(character INT, kind TEXT, seq INT, path TEXT);
                CREATE TABLE music(track TEXT, part INT, path TEXT PRIMARY KEY);
                CREATE TABLE story_group(kind TEXT, grp TEXT, title TEXT, PRIMARY KEY(kind, grp));
                CREATE TABLE library(section INT, heading TEXT, heading_sort INT, title TEXT, sort INT, text TEXT, art TEXT);
                CREATE TABLE model(asset TEXT PRIMARY KEY, section INT, family TEXT, family_name TEXT, name TEXT);
                CREATE TABLE music_use(track TEXT, section INT, sort INT, place TEXT);
            """)
            db.execute("INSERT INTO meta VALUES ('signature', ?)", (json.dumps(index.signature(self.revision, self.master)),))
            db.execute("INSERT INTO meta VALUES ('schedule:events', '[]')")
            db.execute("INSERT INTO music VALUES ('1', 1, 'audio/bgm/bgm_1_1.assetbundle')")
            db.execute("INSERT INTO music_use VALUES ('1', 0, 0, 'Place')")

    def decode(self, bundle, target, size):
        if "decode" in self.failures:
            return self.failures["decode"]
        Path(target).write_bytes(self.PNG)
        return ""

    def sound(self, bundle, target):
        if "sound" in self.failures:
            return self.failures["sound"]
        if str(target).endswith(".wav"):
            with wave.open(str(target), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(8000)
                out.writeframes(b"\x00\x00" * 16)
        else:
            Path(target).write_bytes(b"OggS")
        return ""

    def model(self, folder, target):
        if "model" in self.failures:
            return self.failures["model"]
        Path(target).write_bytes(b"glTF")
        return ""

    def motion(self, clip, actor, target):
        if "motion" in self.failures:
            return self.failures["motion"]
        Path(target).write_text('{"frames":[]}')
        return ""

    @pytest.fixture
    def client(self, _archive_media_fixture):
        converters = {"decode": self.decode, "sound": self.sound, "model": self.model, "motion": self.motion, "scenario": None}
        app = android_archive.create_app(self.assets, self.archive_dir, "token", PODS_ORIGIN, converters=converters)
        client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        client.cookies.set("lunar_archive", "token")
        return client

    def check_media_headers(self, response, cache="private, max-age=86400"):
        assert response.headers["cache-control"] == cache
        assert response.headers["content-security-policy"] == ARCHIVE_CSP
        assert response.headers["x-content-type-options"] == "nosniff"

    def test_media_success_headers_and_bodies(self, client):
        for size in ("thumb", "view", "full"):
            image = client.get(f"/media/image/{size}/ui/still/picture.assetbundle")
            assert image.status_code == 200
            assert image.content == self.PNG
            assert image.headers["content-type"] == "image/png"
            self.check_media_headers(image)
        audio = client.get("/media/audio/audio/bgm/bgm_1_1.assetbundle")
        assert audio.status_code == 200
        assert audio.content == b"OggS"
        assert audio.headers["content-type"] == "audio/ogg"
        self.check_media_headers(audio)
        pcm = client.get("/media/audio/audio/bgm/bgm_1_1.assetbundle?pcm=true")
        assert pcm.status_code == 200
        assert pcm.content.startswith(b"RIFF")
        assert pcm.headers["content-type"] == "audio/wav"
        self.check_media_headers(pcm)
        # Movie FileResponse was not given CACHED, so the wrapper's cache policy makes it no-store.
        movie = client.get("/media/movie/intro.mp4")
        assert movie.status_code == 200
        assert movie.content == b"mp4-bytes"
        assert movie.headers["content-type"] == "video/mp4"
        self.check_media_headers(movie, cache="no-store")
        model = client.get("/media/model/ch008001.glb")
        assert model.status_code == 200
        assert model.content == b"glTF"
        assert model.headers["content-type"] == "model/gltf-binary"
        self.check_media_headers(model)
        environment = client.get("/media/environment/bg007001.glb")
        assert environment.status_code == 200
        assert environment.content == b"glTF"
        assert environment.headers["content-type"] == "model/gltf-binary"
        self.check_media_headers(environment)
        motion = client.get("/media/motion/ch008001/anim_tw_ch008_idle.json")
        assert motion.status_code == 200
        assert motion.content == b'{"frames":[]}'
        assert motion.headers["content-type"] == "application/json"
        self.check_media_headers(motion)
        waveform = client.get("/media/waveform/1/1")
        assert waveform.status_code == 200
        body = waveform.json()
        assert set(body) == {"seconds", "peaks"}
        assert (body["seconds"], len(body["peaks"])) == (0.002, 16)
        assert waveform.headers["content-type"] == "application/json"
        self.check_media_headers(waveform)

    def test_media_missing_invalid_and_unready_are_404(self, client):
        missing = (
            "/media/image/thumb/ui/still/missing.assetbundle",
            "/media/image/huge/ui/still/picture.assetbundle",
            "/media/audio/audio/bgm/missing.assetbundle",
            "/media/movie/missing.mp4",
            "/media/movie/notes.txt",  # exists but wrong suffix
            "/media/model/ch999999.glb",
            "/media/environment/bg000000.glb",
            "/media/motion/ch008001/anim_tw_ch008_missing.json",
            "/media/motion/ch008001/not-a-clip.json",
            "/media/waveform/2/1",
        )
        for url in missing:
            response = client.get(url)
            assert response.status_code == 404
            assert response.json() == {"detail": "Not Found"}
            assert response.headers["content-type"] == "application/json"
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["content-security-policy"] == ARCHIVE_CSP
            assert response.headers["x-content-type-options"] == "nosniff"
        (self.archive_dir / "archive.db").unlink()
        unready = client.get("/media/waveform/1/1")
        assert unready.status_code == 404
        assert unready.json() == {"detail": "Not Found"}
        self.check_media_headers(unready, cache="no-store")

    @pytest.mark.parametrize(
        ("url", "detail"),
        [
            ("/media/image/thumb/ui/still/picture.assetbundle", "bad image"),
            ("/media/audio/audio/bgm/bgm_1_1.assetbundle", "bad sound"),
            ("/media/model/ch008001.glb", "bad model"),
            ("/media/environment/bg007001.glb", "bad model"),
            ("/media/motion/ch008001/anim_tw_ch008_idle.json", "bad motion"),
            ("/media/waveform/1/1", "Unprocessable Entity"),
        ],
        ids=["image", "audio", "model", "environment", "motion", "waveform"],
    )
    def test_media_conversion_errors_are_422_with_detail_shapes(self, client, url, detail):
        self.failures.update(decode="bad image", sound="bad sound", model="bad model", motion="bad motion")
        response = client.get(url)
        assert response.status_code == 422
        assert response.json() == {"detail": detail}
        assert response.headers["content-type"] == "application/json"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-security-policy"] == ARCHIVE_CSP
        assert response.headers["x-content-type-options"] == "nosniff"

    def test_media_method_matrix_auth_and_origin_precedence(self, client):
        paths = (
            "/media/image/thumb/ui/still/picture.assetbundle",
            "/media/audio/audio/bgm/bgm_1_1.assetbundle",
            "/media/movie/intro.mp4",
            "/media/model/ch008001.glb",
            "/media/environment/bg007001.glb",
            "/media/motion/ch008001/anim_tw_ch008_idle.json",
            "/media/waveform/1/1",
        )
        for path in paths:
            for method in ("post", "put", "delete", "patch"):
                response = getattr(client, method)(path)
                assert response.status_code == 405
                assert response.json() == {"detail": "Method Not Allowed"}
                assert response.headers["cache-control"] == "no-store"
                assert response.headers["content-security-policy"] == ARCHIVE_CSP
                assert response.headers["x-content-type-options"] == "nosniff"
            # FastAPI GET routes do not register HEAD here: baseline returns 405.
            head = client.head(path)
            assert head.status_code == 405
            assert head.headers["cache-control"] == "no-store"
            evil = client.post(path, headers={"Origin": "http://evil.example"})
            assert evil.status_code == 403
            assert evil.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
            for header in ("cache-control", "content-security-policy", "x-content-type-options"):
                assert header not in evil.headers
            allowed = client.post(path, headers={"Origin": PODS_ORIGIN})
            assert allowed.status_code == 405
            assert allowed.headers["cache-control"] == "no-store"
        # GET is not Origin-checked; auth/Host checks still precede Origin on mutations.
        image = paths[0]
        assert client.get(image, headers={"Origin": "http://evil.example"}).status_code == 200
        client.cookies.set("lunar_archive", "wrong")
        bad_origin = client.post(image, headers={"Origin": "http://evil.example"})
        assert bad_origin.status_code == 403
        assert bad_origin.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}
        for header in ("cache-control", "content-security-policy", "x-content-type-options"):
            assert header not in bad_origin.headers
        client.cookies.clear()
        missing_cookie = client.get(image)
        assert missing_cookie.status_code == 403
        assert missing_cookie.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}
        for header in ("cache-control", "content-security-policy", "x-content-type-options"):
            assert header not in missing_cookie.headers


class TestSecondScreenHTTP(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _second_screen_fixture(self, _cleanup_stack):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        self.work = Path(self.temp.name)
        with configured_runtime(self.work / "saves", self.work / "server", self.work / "tools", lambda *a: "{}", print):
            yield

    @pytest.fixture
    def client_factory(self, _second_screen_fixture):
        def client(cookie="token"):
            app = second_runtime.create_app("token", PODS_ORIGIN)
            c = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
            if cookie is not None:
                c.cookies.set("lunar_second", cookie)
            return app, c

        return client

    def test_auth_headers_origin_and_redirect(self, client_factory):
        _app, c = client_factory(cookie=None)
        r = c.get("/second/state")
        assert r.status_code == 403
        assert r.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}
        assert "cache-control" not in r.headers
        assert "content-security-policy" not in r.headers
        _, c = client_factory()
        assert c.get("/second/state").json() == {"battle": False}
        assert c.get("/second/state").headers["content-type"] == "application/json"
        assert c.get("/second/state").headers["cache-control"] == "no-store"
        page = c.get("/second/bunker")
        assert page.headers["content-type"] == "text/html; charset=utf-8"
        assert page.headers["content-security-policy"] == PODS_CSP
        assert page.headers["x-content-type-options"] == "nosniff"
        r = c.get("/")
        assert r.status_code == 307
        assert r.headers["location"] == "/second/map"
        assert c.get("/second/state", headers={"host": "evil.example"}).status_code == 403
        evil = c.get("/second/state", headers={"Origin": "http://evil.example"})
        assert evil.status_code == 200
        post = c.post("/second/state", headers={"Origin": "http://evil.example"})
        assert post.status_code == 403
        assert post.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
        assert post.headers["content-type"] == "application/json"
        assert c.post("/second/state").status_code == 405
        missing = c.get("/second/missing")
        assert missing.status_code == 404
        assert missing.headers["content-type"] == "application/json"

    def test_static_versioning_and_cache(self, client_factory):
        app, c = client_factory()
        path = app.state.static_prefix + "/static/css/automata.css"
        assert c.get(path).headers["cache-control"] == "private, max-age=31536000, immutable"
        assert c.get("/static/css/automata.css").headers["cache-control"] == "private, no-cache"
        missing = c.get("/static/missing.css")
        assert missing.status_code == 404
        assert missing.headers["cache-control"] == "no-store"
        c.cookies.clear()
        assert c.get(path).status_code == 403

    def test_every_registered_route_is_get_only_with_origin_precedence(self, client_factory):
        app, client = client_factory()
        paths = [re.sub(r"\{[^}]+\}", "1", route.path) for route in app.routes if isinstance(route, APIRoute)]
        assert set(paths) == {
            "/",
            "/second/bunker",
            "/second/state",
            "/second/map",
            "/second/map/state",
            "/second/map/live",
            "/second/map/picture/1.png",
            "/second/battle",
            "/second/battle/state",
            "/decks/portrait/1.png",
            "/decks/icon/1/1.png",
        }
        for path in paths:
            for method in ("post", "put", "delete", "patch"):
                response = getattr(client, method)(path)
                assert response.status_code == 405, method
                assert response.json() == {"detail": "Method Not Allowed"}
                assert response.headers["cache-control"] == "no-store"
                assert response.headers["content-security-policy"] == PODS_CSP
                assert response.headers["x-content-type-options"] == "nosniff"
            # FastAPI GET routes do not register HEAD here: baseline returns 405.
            head = client.head(path)
            assert head.status_code == 405
            assert head.headers["cache-control"] == "no-store"
            evil = client.post(path, headers={"Origin": "http://evil.example"})
            assert evil.status_code == 403
            assert evil.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
            for header in ("cache-control", "content-security-policy", "x-content-type-options"):
                assert header not in evil.headers
            allowed = client.post(path, headers={"Origin": PODS_ORIGIN})
            assert allowed.status_code == 405
            assert allowed.headers["cache-control"] == "no-store"
        client.cookies.set("lunar_second", "wrong")
        precedence = client.post("/second/map/live?chapter=0", headers={"Origin": "http://evil.example"})
        assert precedence.status_code == 403
        assert precedence.json() == {"ok": False, "error": bunker_text.t("common.private_session_required")}

    def test_state_map_live_and_battle_json_shapes_and_headers(self, client_factory):
        _, client = client_factory()
        state = client.get("/second/state")
        assert state.status_code == 200
        assert state.json() == {"battle": False}
        assert state.headers["content-type"] == "application/json"
        assert state.headers["cache-control"] == "no-store"
        assert state.headers["content-security-policy"] == PODS_CSP
        assert state.headers["x-content-type-options"] == "nosniff"
        root = client.get("/")
        assert root.status_code == 307
        assert root.headers["location"] == "/second/map"
        assert root.headers["cache-control"] == "no-store"
        assert root.headers["content-security-policy"] == PODS_CSP
        map_state = client.get("/second/map/state?chapter=0")
        assert map_state.status_code == 200
        body = map_state.json()
        assert set(body) == {"chapter", "chapters", "notices", "picture", "turn", "starts", "obelisks", "pickups", "here", "version"}
        assert body["chapter"] == 0
        assert len(body["chapters"]) == 1
        assert set(body["chapters"][0]) == {"id", "name", "group", "reached", "current", "left"}
        assert body["chapters"][0]["id"] == 0
        assert (body["notices"], body["picture"], body["turn"], body["starts"], body["obelisks"], body["pickups"], body["here"]) == (
            [],
            None,
            0,
            [],
            [],
            [],
            None,
        )
        assert re.search(r"^[0-9a-f]{12}$", body["version"])
        assert map_state.headers["content-type"] == "application/json"
        assert map_state.headers["cache-control"] == "no-store"
        assert map_state.headers["content-security-policy"] == PODS_CSP
        assert map_state.headers["x-content-type-options"] == "nosniff"
        map_live = client.get("/second/map/live?chapter=0")
        assert map_live.status_code == 200
        assert map_live.json() == {"here": None}
        assert map_live.headers["content-type"] == "application/json"
        assert map_live.headers["cache-control"] == "no-store"
        assert map_live.headers["content-security-policy"] == PODS_CSP
        assert map_live.headers["x-content-type-options"] == "nosniff"
        battle = client.get("/second/battle/state")
        assert battle.status_code == 200
        assert battle.json() == {"live": None, "card": None, "version": ""}
        assert battle.headers["content-type"] == "application/json"
        assert battle.headers["cache-control"] == "no-store"
        assert battle.headers["content-security-policy"] == PODS_CSP
        assert battle.headers["x-content-type-options"] == "nosniff"

    def test_map_live_file_fresh_stale_malformed_and_missing(self, client_factory, monkeypatch):
        saves = self.work / "saves"
        saves.mkdir(parents=True, exist_ok=True)
        live_path = saves / "map.now"
        seen = []

        def place(tables, save, user_id, chapter, files, values):
            seen.append(values)
            return {"u": 0.25, "v": 0.5, "turn": 0} if values is not None else None

        _, client = client_factory()
        with monkeypatch.context() as patch:
            patch.setattr(second_map, "_tables", lambda: None)
            patch.setattr(second_map, "_save", lambda: ("", None))
            patch.setattr(second_map, "_files", lambda: None)
            patch.setattr(second_map, "live_place", place)
            patch.setattr(second_map, "_now_ms", lambda: 10_000)
            live_path.write_text('{"t": 7000, "x": 1, "y": 0, "z": 2, "yaw": 0}')
            fresh = client.get("/second/map/live?chapter=0")
            assert fresh.status_code == 200
            assert fresh.json() == {"here": {"u": 0.25, "v": 0.5, "turn": 0}}
            assert seen[-1] == {"x": 1.0, "z": 2.0, "yaw": 0.0}
            assert fresh.headers["cache-control"] == "no-store"
            assert fresh.headers["content-security-policy"] == PODS_CSP
            assert fresh.headers["x-content-type-options"] == "nosniff"
            for text in ('{"t": 6999, "x": 1, "y": 0, "z": 2, "yaw": 0}', "not json"):
                live_path.write_text(text)
                stale = client.get("/second/map/live?chapter=0")
                assert stale.status_code == 200
                assert stale.json() == {"here": None}
                assert seen[-1] is None
                assert stale.headers["cache-control"] == "no-store"
            live_path.unlink()
            missing = client.get("/second/map/live?chapter=0")
            assert missing.status_code == 200
            assert missing.json() == {"here": None}
            assert seen[-1] is None
            assert missing.headers["cache-control"] == "no-store"

    def test_battle_live_file_fresh_stale_malformed_and_missing(self, client_factory, monkeypatch):
        saves = self.work / "saves"
        saves.mkdir(parents=True, exist_ok=True)
        live_path = saves / "battle.now"
        payload = {"t": 47_000, "party": [], "enemies": []}
        _, client = client_factory()
        with monkeypatch.context() as patch:
            patch.setattr(second_battle, "_now_ms", lambda: 50_000)
            live_path.write_text(json.dumps(payload))
            assert client.get("/second/state").json() == {"battle": True}
            fresh = client.get("/second/battle/state")
            assert fresh.status_code == 200
            assert fresh.json() == {"live": payload, "card": None, "version": ""}
            assert fresh.headers["cache-control"] == "no-store"
            assert fresh.headers["content-security-policy"] == PODS_CSP
            assert fresh.headers["x-content-type-options"] == "nosniff"
            for text in (json.dumps({**payload, "t": 46_999}), "not json"):
                live_path.write_text(text)
                assert client.get("/second/state").json() == {"battle": False}
                stale = client.get("/second/battle/state")
                assert stale.status_code == 200
                assert stale.json() == {"live": None, "card": None, "version": ""}
                assert stale.headers["cache-control"] == "no-store"
            live_path.unlink()
            assert client.get("/second/state").json() == {"battle": False}
            missing = client.get("/second/battle/state")
            assert missing.json() == {"live": None, "card": None, "version": ""}
            assert missing.headers["cache-control"] == "no-store"

    def test_map_picture_success_and_missing_cache_rules(self, client_factory, monkeypatch):
        assetbundle = self.work / "server/assets/revisions/0/assetbundle"
        maps = assetbundle / "ui/world_map/map"
        maps.mkdir(parents=True)
        (maps / "wm_map_000.assetbundle").write_bytes(b"map")
        (maps / "picture.assetbundle").write_bytes(b"picture")

        def world_map(bundle, target):
            Path(target).write_text(
                json.dumps({"imageDirection": 0, "picture": "map/picture.assetbundle", "levels": [{"sceneId": 1, "startPoint": [0, 0, 0]}]})
            )
            return ""

        def texture(bundle, target, size):
            Path(target).write_bytes(b"\x89PNG\r\n\x1a\nworld")
            return ""

        _, client = client_factory()
        with monkeypatch.context() as patch:
            patch.setattr(android_runtime, "WORLD_MAP", world_map)
            patch.setattr(android_runtime, "TEXTURE", texture)
            ok = client.get("/second/map/picture/0.png")
            assert ok.status_code == 200
            assert ok.content == b"\x89PNG\r\n\x1a\nworld"
            assert ok.headers["content-type"] == "image/png"
            # Baseline cache_headers has no /second/map/picture/ rule, so successful pictures are no-store.
            assert ok.headers["cache-control"] == "no-store"
            assert ok.headers["content-security-policy"] == PODS_CSP
            assert ok.headers["x-content-type-options"] == "nosniff"
            missing = client.get("/second/map/picture/1.png")
            assert missing.status_code == 404
            assert missing.content == b""
            assert missing.headers["cache-control"] == "no-store"
            assert missing.headers["content-security-policy"] == PODS_CSP
            assert missing.headers["x-content-type-options"] == "nosniff"


class TestExternalModsHTTP(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _external_mods_fixture(self, _cleanup_stack):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        work = Path(self.temp.name)
        self.assets, self.tools, self.saves = work / "server", work / "tools", work / "saves"
        with configured_runtime(self.saves, self.assets, self.tools, lambda *a: "{}", print):
            old_safe = android_runtime.LIVE_SAFE
            self._cleanups.callback(setattr, android_runtime, "LIVE_SAFE", old_safe)
            yield

    @pytest.fixture
    def make_app_factory(self, _external_mods_fixture):
        def make_app(platform="android"):
            app = android_runtime.create_app("token", PODS_ORIGIN)
            pages.install(app, self.tools, platform)
            c = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
            c.cookies.set("lunar_tools", "token")
            return app, c

        return make_app

    def test_routes_origin_check_and_live_safe_extension(self, make_app_factory, monkeypatch):
        base_safe = android_runtime.LIVE_SAFE
        app, c = make_app_factory()
        assert app.state.external_mods
        assert "/external-mods/remove" in _route_paths(app)
        # Registration extends the app's core guard, not the process-wide base set.
        assert base_safe == android_runtime.LIVE_SAFE
        state = c.get("/bunker/state").json()
        assert state["safe"] == sorted(base_safe | {"/external-mods/import", "/external-mods/restore", "/external-mods/remove"})
        manager = c.get("/external-mods")
        assert manager.status_code == 200
        assert manager.headers["content-type"] == "text/html; charset=utf-8"
        assert manager.headers["cache-control"] == "no-store"
        library = c.get("/external-mods/library")
        assert library.status_code == 200
        assert library.headers["content-type"] == "application/json"
        assert library.headers["cache-control"] == "no-store"
        evil = c.post("/external-mods/apply", json=[], headers={"Origin": "http://evil.example"})
        assert evil.status_code == 403
        assert evil.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
        missing_origin_bodies = (
            ("/external-mods/import?review=1", {"files": {"file": ("pack.zip", b"not a zip")}}),
            ("/external-mods/restore", {"json": {"id": "pack-one", "digest": "d", "prior": "p"}}),
            ("/external-mods/remove", {"json": {"id": "pack-one", "enabled": True, "values": {}, "digest": "d"}}),
            ("/external-mods/apply", {"json": []}),
        )
        for url, body in missing_origin_bodies:
            missing_origin = c.post(url, **body)
            assert missing_origin.status_code == 403
            assert missing_origin.json() == {"detail": "Open External Mods inside Pod Programs."}
            assert missing_origin.headers["content-type"] == "application/json"
            assert "x-bunker-unchanged" not in missing_origin.headers
        with monkeypatch.context() as patch:
            patch.setattr(pages, "activate", lambda tools, rows, platform: [])
            unchanged = c.post("/external-mods/apply", json=[], headers={"Origin": PODS_ORIGIN})
            assert unchanged.status_code == 200
            assert unchanged.json() == {"rebuilt": []}
            assert unchanged.headers["x-bunker-unchanged"] == "1"
            assert unchanged.headers["content-type"] == "application/json"
            assert unchanged.headers["cache-control"] == "no-store"
        with monkeypatch.context() as patch:
            patch.setattr(pages, "activate", lambda tools, rows, platform: ["pack"])
            changed = c.post("/external-mods/apply", json=[], headers={"Origin": PODS_ORIGIN})
            assert changed.status_code == 200
            assert changed.json() == {"rebuilt": ["pack"]}
            assert "x-bunker-unchanged" not in changed.headers

        def activation_failure(tools, rows, platform):
            raise OSError("activation failed")

        with monkeypatch.context() as patch:
            patch.setattr(pages, "activate", activation_failure)
            failed = c.post("/external-mods/apply", json=[], headers={"Origin": PODS_ORIGIN})
            assert failed.status_code == 400
            assert failed.json() == {"detail": "activation failed"}
            assert failed.headers["content-type"] == "application/json"
            assert "x-bunker-unchanged" not in failed.headers
        # Bad rows and pack failures surface as 400 with JSON detail, not 500.
        bad_remove = c.post("/external-mods/remove", json={}, headers={"Origin": PODS_ORIGIN})
        assert bad_remove.status_code == 400
        assert isinstance(bad_remove.json()["detail"], str)
        assert "x-bunker-unchanged" not in bad_remove.headers

        def restore_failure(*args, **kwargs):
            raise OSError("restore failed")

        with monkeypatch.context() as patch:
            patch.setattr(pages.updates, "restore", restore_failure)
            bad_restore = c.post("/external-mods/restore", json={"id": "k", "digest": "d", "prior": "p"}, headers={"Origin": PODS_ORIGIN})
            assert bad_restore.status_code == 400
            assert bad_restore.json() == {"detail": "restore failed"}

        def install_pack_failure(*args, **kwargs):
            raise BadZipFile("bad zip")

        with monkeypatch.context() as patch:
            patch.setattr(pages, "install_pack", install_pack_failure)
            bad_import = c.post("/external-mods/import", files={"file": ("pack.zip", b"not a zip")}, headers={"Origin": PODS_ORIGIN})
            assert bad_import.status_code == 400
            assert bad_import.json() == {"detail": "bad zip"}

    def test_platform_gating_and_invalid_platform(self, make_app_factory):
        base_safe = android_runtime.LIVE_SAFE
        app, c = make_app_factory(platform="linux")
        assert "/external-mods/remove" not in _route_paths(app)
        linux_safe = c.get("/bunker/state").json()["safe"]
        assert "/external-mods/remove" not in linux_safe
        assert "/external-mods/import" in linux_safe
        assert "/external-mods/apply" in _route_paths(app)
        assert base_safe == android_runtime.LIVE_SAFE
        missing = c.post("/external-mods/remove", json={}, headers={"Origin": PODS_ORIGIN})
        assert missing.status_code == 404
        assert missing.json() == {"detail": "Not Found"}
        app, c = make_app_factory(platform="android")
        assert "/external-mods/remove" in _route_paths(app)
        android_safe = c.get("/bunker/state").json()["safe"]
        assert "/external-mods/remove" in android_safe
        assert base_safe == android_runtime.LIVE_SAFE
        with pytest.raises(ValueError, match="Unknown player platform"):
            pages.install(android_runtime.create_app("token", PODS_ORIGIN), self.tools, "bogus")

    def test_not_installed_in_served_mode(self):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        assert not (getattr(app.state, "external_mods", False))
        pages.install(app, self.tools, "android")
        assert not (getattr(app.state, "external_mods", False))
        c = TestClient(app, base_url="http://127.0.0.1:8090", follow_redirects=False)
        assert c.get("/external-mods").status_code == 404


class TestPhase4MigrationHTTP(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _phase4_fixture(self, _cleanup_stack):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.assets, self.tools, self.saves = self.work / "server", self.work / "tools", self.work / "saves"
        with configured_runtime(self.saves, self.assets, self.tools, lambda *a: "{}", print):
            yield

    def test_next_step_short_circuits_served_restart_before_live_probe(self, monkeypatch):
        live_calls = []

        def live():
            live_calls.append("live")
            return True

        with monkeypatch.context() as patch:
            patch.setattr(android_runtime, "game_live", live)
            token = RESTART_DEVICES.set(True)
            try:
                assert android_runtime.next_step() == bunker_text.t("pods.runtime.restart_devices")
            finally:
                RESTART_DEVICES.reset(token)
            assert live_calls == []
            assert android_runtime.next_step() == bunker_text.t("pods.runtime.title_screen")
            assert live_calls == ["live"]
        with monkeypatch.context() as patch:
            patch.setattr(android_runtime, "game_live", lambda: False)
            assert android_runtime.next_step() == bunker_text.t("pods.runtime.deploy")

    def test_create_app_keeps_install_game_guard_hook_for_desktop_wrappers(self, monkeypatch):
        original = android_runtime.install_game_guard
        installed = []

        def desktop_install(app, live, close):
            installed.append(app)
            original(app, live, close)

            @app.middleware("http")
            async def desktop_guard_hook(request, call_next):
                response = await call_next(request)
                response.headers["x-desktop-guard-hook"] = "1"
                return response

        with monkeypatch.context() as patch:
            patch.setattr(android_runtime, "install_game_guard", desktop_install)
            app = android_runtime.create_app("token", PODS_ORIGIN)
        assert installed == [app]
        assert isinstance(app.state.game_guard, GameGuard)
        client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        assert "x-desktop-guard-hook" not in client.get("/bunker/state").headers
        client.cookies.set("lunar_tools", "token")
        response = client.get("/bunker/state")
        assert response.status_code == 200
        assert response.headers["x-desktop-guard-hook"] == "1"

    def test_served_closes_real_route_renders_restart_devices_and_local_messages_stay(self, monkeypatch):
        events = {"close": 0, "pause": 0, "resume": []}
        live_box = {"live": False}

        def _new_day_message(client, origin):
            response = client.post("/patcher/new-day", headers={"Origin": origin})
            assert response.status_code == 303
            return parse_qs(urlparse(response.headers["location"]).query)["message"][0]

        def close():
            events["close"] += 1
            live_box["live"] = False
            return ""

        def pause():
            events["pause"] += 1
            return ""

        def resume(title=True):
            events["resume"].append(bool(title))
            return ""

        with monkeypatch.context() as patch:
            patch.setattr(android_patcher, "start_new_day", lambda now_ms=None: None)
            patch.setattr(android_runtime, "game_live", lambda: live_box["live"])
            patch.setattr(android_runtime, "close_game", close)
            patch.setattr(android_runtime, "pause_game", pause)
            patch.setattr(android_runtime, "resume_game", resume)
            served_app = android_runtime.create_app("token", "http://127.0.0.1:8888", served=True)
            served = TestClient(served_app, base_url="http://192.168.1.5:8090", follow_redirects=False)
            live_box["live"] = True
            message = _new_day_message(served, "http://192.168.1.5:8090")
            assert message == bunker_text.t("pods.patcher.new_day_started", next=bunker_text.t("pods.runtime.restart_devices"))
            assert events == {"close": 0, "pause": 1, "resume": [True]}
            local_app = android_runtime.create_app("token", PODS_ORIGIN)
            local = TestClient(local_app, base_url=PODS_ORIGIN, follow_redirects=False)
            local.cookies.set("lunar_tools", "token")
            events.update(close=0, pause=0, resume=[])
            live_box["live"] = False
            message = _new_day_message(local, PODS_ORIGIN)
            assert message == bunker_text.t("pods.patcher.new_day_started", next=bunker_text.t("pods.runtime.deploy"))
            assert events == {"close": 0, "pause": 0, "resume": []}
            events.update(close=0, pause=0, resume=[])
            live_box["live"] = True
            message = _new_day_message(local, PODS_ORIGIN)
            assert message == bunker_text.t("pods.patcher.new_day_started", next=bunker_text.t("pods.runtime.deploy"))
            assert events == {"close": 1, "pause": 0, "resume": []}

    def test_pods_core_wiring_serializes_and_bounds_media_slots(self, monkeypatch):
        with monkeypatch.context() as patch:
            patch.setattr(android_runtime, "game_live", lambda: False)
            app = android_runtime.create_app("token", PODS_ORIGIN)
        result = run_serializer_slot_probe(
            app,
            base_url=PODS_ORIGIN,
            cookies={"lunar_tools": "token"},
            serial_path="/serial-probe",
            media_path="/program-art/probe",
        )
        assert result.active_during == (1, 3)
        assert (result.max_serial, result.max_media) == (1, 3)

    def test_pods_editor_shortcut_gets_headers_and_bypasses_guard(self, monkeypatch):
        calls = {"close": 0, "pause": 0, "resume": 0}

        def device_player():
            return 42

        def close():
            calls["close"] += 1
            return ""

        def pause():
            calls["pause"] += 1
            return ""

        def resume(title=True):
            calls["resume"] += 1
            return ""

        with monkeypatch.context() as patch:
            patch.setattr(android_players, "device_player", device_player)
            patch.setattr(android_runtime, "game_live", lambda: True)
            patch.setattr(android_runtime, "close_game", close)
            patch.setattr(android_runtime, "pause_game", pause)
            patch.setattr(android_runtime, "resume_game", resume)
            app = android_runtime.create_app("token", PODS_ORIGIN)
            client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
            client.cookies.set("lunar_tools", "token")
            response = client.get("/weapons")
        assert response.status_code == 303
        assert response.headers["location"] == "/users/42/edit/weapons"
        assert response.headers["content-security-policy"] == PODS_CSP
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-store"
        assert calls == {"close": 0, "pause": 0, "resume": 0}

    def test_platforms_install_uses_adapter_and_explicit_day_reset_hook(self):
        class Sink:
            def __init__(self):
                self.routers = []

            def prepend_router(self, router):
                self.routers.append(router)

        sink = Sink()
        custom = APIRouter()

        @custom.get("/_platform/ping")
        def ping():
            return {"ok": True}

        hook_calls = []

        def hook():
            hook_calls.append("reset")

        dispose = android_platforms.install(sink, platform_router=custom, day_reset_hook=hook)
        assert callable(dispose)
        self._cleanups.callback(dispose)
        assert sink.routers == [custom]
        self.saves.mkdir(parents=True, exist_ok=True)
        android_calendar.mark_client_days_reset()
        assert hook_calls == ["reset"]
        dispose()
        android_calendar.mark_client_days_reset()
        assert hook_calls == ["reset"]

    def test_day_reset_hooks_are_disposed_and_replaced_per_app(self):
        self.saves.mkdir(parents=True, exist_ok=True)
        first_app, second_app = FastAPI(), FastAPI()
        calls = []

        def first():
            calls.append("first")

        def second():
            calls.append("second")

        def replacement():
            calls.append("replacement")

        dispose_first = android_platforms.install(first_app, day_reset_hook=first)
        dispose_second = android_platforms.install(second_app, day_reset_hook=second)
        self._cleanups.callback(dispose_first)
        self._cleanups.callback(dispose_second)
        assert first_app.state.day_reset_disposer is dispose_first
        assert second_app.state.day_reset_disposer is dispose_second
        android_calendar.mark_client_days_reset()
        assert calls == ["first", "second"]
        calls.clear()
        dispose_first()
        dispose_first()  # idempotent
        android_calendar.mark_client_days_reset()
        assert calls == ["second"]
        calls.clear()
        dispose_replacement = android_platforms.install(second_app, day_reset_hook=replacement)
        self._cleanups.callback(dispose_replacement)
        android_calendar.mark_client_days_reset()
        assert calls == ["replacement"]
        calls.clear()
        dispose_replacement()
        android_calendar.mark_client_days_reset()
        assert calls == []

    def test_archive_create_app_accepts_explicit_master_provider_and_language(self, monkeypatch):
        revision = self.assets / "assets/revisions/0"
        (revision / "assetbundle/text/en").mkdir(parents=True)
        master = self.assets / "assets/release/20240404193219.bin.e"
        master.parent.mkdir(parents=True)
        master.write_bytes(b"master")
        calls = []

        def provider(assets, archive_root):
            calls.append((assets, archive_root))
            return master, False

        def default_provider(*args, **kwargs):
            raise AssertionError("default provider called")

        def default_pack(*args, **kwargs):
            raise AssertionError("default pack called")

        language = self.work / "translation/active.json"
        with monkeypatch.context() as patch:
            patch.setattr(android_archive, "original_master", default_provider)
            patch.setattr(android_archive, "active_pack", default_pack)
            app = android_archive.create_app(
                self.assets,
                self.work / "archive",
                "token",
                PODS_ORIGIN,
                converters={"decode": None, "sound": None, "model": None, "motion": None, "scenario": None},
                original_master_provider=provider,
                language=language,
            )
        assert calls == [(self.assets, self.work / "archive")]
        assert app.state.summon_list == self.work / "saves" / "summon-list.json"
        client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        client.cookies.set("lunar_archive", "token")
        status = client.get("/api/status")
        assert status.status_code == 200
        assert status.headers["content-security-policy"] == ARCHIVE_CSP

    def test_desktop_composition_accepts_injected_fakes(self, monkeypatch):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        archive = FastAPI()
        calls = {}

        def provider(assets, archive_root):
            calls["provider"] = (assets, archive_root)
            return self.work / "master", True

        def archive_factory(*args, **kwargs):
            calls["factory"] = (args, kwargs)
            return archive

        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}

        def platform_install(target):
            calls["platform"] = target

        tabs = APIRouter()

        @tabs.get("/second/injected-tab")
        def injected_tab():
            return {"ok": True}

        def world_map(bundle, target):
            return ""

        class Sock:
            def getsockname(self):
                return ("127.0.0.1", 8091)

            def close(self):
                pass

        def default_factory(*args, **kwargs):
            raise AssertionError("default factory called")

        def default_provider(*args, **kwargs):
            raise AssertionError("default provider called")

        with monkeypatch.context() as patch:
            patch.setattr(android_archive, "create_app", default_factory)
            patch.setattr(android_archive, "original_master", default_provider)
            patch.setattr(desktop_runtime, "_serve", lambda *args, **kwargs: None)
            patch.setattr(desktop_runtime, "_bind", lambda host, port: Sock())
            patch.setattr(android_runtime, "WORLD_MAP", android_runtime.WORLD_MAP)
            desktop_runtime.serve_others(
                app,
                str(self.work / "saves"),
                str(self.assets),
                str(self.tools),
                "127.0.0.1",
                8090,
                archive_factory=archive_factory,
                archive_converters=converters,
                original_master_provider=provider,
                platform_install=platform_install,
                second_tabs_router=tabs,
                world_map=world_map,
            )
            assert android_runtime.WORLD_MAP is world_map
            assert android_runtime.WORLD_MAP("bundle", "target") == ""
        args, kwargs = calls["factory"]
        assert args[0] == self.assets
        assert args[1] == (self.work / "saves").resolve().parent / "archive"
        assert args[2:4] == ("", "")
        assert args[4] is converters
        assert (kwargs["served"], kwargs["names"]) == (True, ())
        assert kwargs["original_master_provider"] is provider
        assert calls["platform"] is app
        client = TestClient(app, base_url="http://192.168.1.5:8097", follow_redirects=False)
        assert client.get("/second/injected-tab").status_code == 200

    def test_desktop_composition_requires_provider_aware_archive_factory(self, monkeypatch):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}
        origin_master = self.tools / "patcher" / "origin.bin.e"
        origin_master.parent.mkdir(parents=True)
        origin_master.write_bytes(b"origin")
        calls = []

        def old_factory(assets, root, token, origin, archive_converters, served=False, names=()):
            calls.append((assets, root))
            return FastAPI()

        class UninspectableFactory:
            def __init__(self):
                self.calls = []

            @property
            def __signature__(self):
                raise ValueError("no signature")

            def __call__(self, *args, **kwargs):
                self.calls.append((args, kwargs))
                return FastAPI()

        bind_calls = []
        serve_calls = []

        def unexpected_bind(*args, **kwargs):
            bind_calls.append((args, kwargs))
            raise AssertionError("_bind must not be called")

        def unexpected_serve(*args, **kwargs):
            serve_calls.append((args, kwargs))
            raise AssertionError("_serve must not be called")

        def default_provider(*args, **kwargs):
            raise AssertionError("default provider called")

        with monkeypatch.context() as patch:
            patch.setattr(desktop_runtime, "_serve", unexpected_serve)
            patch.setattr(desktop_runtime, "_bind", unexpected_bind)
            patch.setattr(android_archive, "original_master", default_provider)
            with pytest.raises(TypeError, match="original_master_provider"):
                desktop_runtime.serve_others(
                    app,
                    str(self.work / "saves"),
                    str(self.assets),
                    str(self.tools),
                    "127.0.0.1",
                    8090,
                    archive_factory=old_factory,
                    archive_converters=converters,
                )
            uninspectable = UninspectableFactory()
            with pytest.raises(TypeError, match="original_master_provider"):
                desktop_runtime.serve_others(
                    app,
                    str(self.work / "saves"),
                    str(self.assets),
                    str(self.tools),
                    "127.0.0.1",
                    8090,
                    archive_factory=uninspectable,
                    archive_converters=converters,
                )
        assert calls == []
        assert uninspectable.calls == []
        assert bind_calls == []
        assert serve_calls == []

    def test_desktop_composition_closes_socket_when_archive_factory_raises(self, monkeypatch):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}

        class Sock:
            def __init__(self):
                self.closed = 0

            def getsockname(self):
                return ("127.0.0.1", 8091)

            def close(self):
                self.closed += 1

        def raising_factory(assets, root, token, origin, archive_converters, *, served=False, names=(), original_master_provider=None):
            raise RuntimeError("archive startup failed")

        sock = Sock()
        bind_calls = []
        serve_calls = []

        def bind(host, port):
            bind_calls.append((host, port))
            return sock

        def serve(*args, **kwargs):
            serve_calls.append((args, kwargs))

        def default_provider(*args, **kwargs):
            raise AssertionError("default provider called")

        with monkeypatch.context() as patch:
            patch.setattr(desktop_runtime, "_serve", serve)
            patch.setattr(desktop_runtime, "_bind", bind)
            patch.setattr(android_archive, "original_master", default_provider)
            with pytest.raises(RuntimeError, match="archive startup failed"):
                desktop_runtime.serve_others(
                    app,
                    str(self.work / "saves"),
                    str(self.assets),
                    str(self.tools),
                    "127.0.0.1",
                    8090,
                    archive_factory=raising_factory,
                    archive_converters=converters,
                )
        assert bind_calls == [("127.0.0.1", 8091)]
        assert sock.closed == 1
        assert serve_calls == []

    def test_desktop_composition_accepts_explicit_provider_parameter(self, monkeypatch):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        archive = FastAPI()
        seen = {}

        def provider(assets, archive_root):
            return self.work / "master", True

        def explicit_factory(assets, root, token, origin, archive_converters, *, served=False, names=(), original_master_provider=None):
            seen.update(provider=original_master_provider, served=served, names=names, converters=archive_converters)
            return archive

        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}

        class Sock:
            def getsockname(self):
                return ("127.0.0.1", 8091)

            def close(self):
                pass

        def default_provider(*args, **kwargs):
            raise AssertionError("default provider called")

        with monkeypatch.context() as patch:
            patch.setattr(desktop_runtime, "_serve", lambda *args, **kwargs: None)
            patch.setattr(desktop_runtime, "_bind", lambda host, port: Sock())
            patch.setattr(android_archive, "original_master", default_provider)
            patch.setattr(android_runtime, "WORLD_MAP", android_runtime.WORLD_MAP)
            desktop_runtime.serve_others(
                app,
                str(self.work / "saves"),
                str(self.assets),
                str(self.tools),
                "127.0.0.1",
                8090,
                archive_factory=explicit_factory,
                archive_converters=converters,
                original_master_provider=provider,
                platform_install=lambda target: None,
            )
        assert seen["provider"] is provider
        assert (seen["served"], seen["names"]) == (True, ())
        assert seen["converters"] is converters

    def test_desktop_start_uses_injected_app_factory(self, monkeypatch):
        app = FastAPI()
        calls = []
        warmed = []

        def app_factory(*args, **kwargs):
            calls.append((args, kwargs))
            return app

        class Sock:
            def getsockname(self):
                return ("127.0.0.1", 12345)

        def default_factory(*args, **kwargs):
            raise AssertionError("default factory called")

        def configure(*args, **kwargs):
            return SimpleNamespace(SHIM_LUNAR_TEAR_REF="")

        with monkeypatch.context() as patch:
            patch.setattr(android_runtime, "create_app", default_factory)
            patch.setattr(desktop_runtime, "_bind", lambda host, port: Sock())
            patch.setattr(desktop_runtime, "_serve", lambda *args, **kwargs: None)
            patch.setattr(android_runtime, "configure", configure)
            patch.setattr(android_runtime, "prepare_data", lambda: None)
            patch.setattr(android_runtime, "TEXTURE", android_runtime.TEXTURE)
            patch.setattr(android_runtime, "PACKS", android_runtime.PACKS)
            patch.setattr(android_runtime, "game_live", android_runtime.game_live)
            patch.setattr(android_runtime, "close_game", android_runtime.close_game)
            patch.setattr(android_runtime, "pause_game", android_runtime.pause_game)
            patch.setattr(android_runtime, "resume_game", android_runtime.resume_game)
            # Not run here: its thread would still read this test's folder while the folder is removed.
            patch.setattr(desktop_runtime.bunker_warm, "start", warmed.append)
            started = desktop_runtime.start(str(self.saves), str(self.assets), str(self.tools), app_factory=app_factory)
        args, kwargs = calls[0]
        assert args == (started["token"], started["url"])
        assert kwargs == {}
        assert app.state.desktop_pods
        assert len(warmed) == 1


class TestServedPodsHTTP(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _served_pods_fixture(self, _cleanup_stack):
        self.temp = workspace()
        self._cleanups.callback(self.temp.cleanup)
        self.work = Path(self.temp.name)
        with configured_runtime(self.work / "saves", self.work / "server", self.work / "tools", lambda *a: "{}", print):
            yield

    def test_served_host_allowlist_and_origin_without_cookie(self):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True, names=("studio.tail1234.ts.net",))
        c = TestClient(app, base_url="http://192.168.1.5:8090", follow_redirects=False)
        hosts = [
            "192.168.1.5:8090",
            "127.0.0.1:8090",
            "localhost:8090",
            "[fd7a::1]:8090",
            "studio.tail1234.ts.net:8090",
            "STUDIO.TAIL1234.TS.NET.:8090",
        ]
        for host in hosts:
            assert c.get("/bunker/state", headers={"host": host}).status_code == 200, host
        src = _local_hostname()
        assert c.get("/bunker/state", headers={"host": src + ":8090"}).status_code == 200
        for host in ("evil.example:8090", "192.168.1.5.evil.example:8090", ""):
            r = c.get("/bunker/state", headers={"host": host})
            assert r.status_code == 403, host
            assert r.json() == {"ok": False, "error": bunker_text.t("common.unknown_host")}
        assert c.post("/no-such-route", headers={"Origin": "http://evil.example"}).status_code == 403
        assert c.post("/no-such-route", headers={"Origin": "http://192.168.1.5:8090"}).status_code == 404

    def test_desktop_listen_archive_links_backlink_and_port_offset(self, monkeypatch):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True, names=("studio.local",))
        archive = FastAPI()
        archive_call = {}
        bind_calls = []

        class Sock:
            def getsockname(self):
                return ("127.0.0.1", 8098)

            def close(self):
                pass

        def create_archive(assets, root, token, origin, archive_converters, *, served=False, names=(), original_master_provider=None):
            archive_call.update(
                assets=assets,
                root=root,
                served=served,
                names=names,
                original_master_provider=original_master_provider,
            )
            return archive

        def bind(host, port):
            bind_calls.append((host, port))
            return Sock()

        with monkeypatch.context() as patch:
            patch.setattr(android_archive, "create_app", create_archive)
            patch.setattr(android_archive, "original_master", android_archive.original_master)
            patch.setattr(desktop_runtime, "_serve", lambda *args, **kwargs: None)
            patch.setattr(desktop_runtime, "_bind", bind)
            patch.setattr(android_runtime, "WORLD_MAP", android_runtime.WORLD_MAP)
            patch.setattr(android_calendar, "mark_client_days_reset", android_calendar.mark_client_days_reset)
            dispose = desktop_runtime.serve_others(
                app, str(self.work / "saves"), str(self.work / "server"), str(self.work / "tools"), LAN_HOST, 8097, ("studio.local",)
            )
            if dispose is not None:
                self._cleanups.callback(dispose)
        assert bind_calls == [(LAN_HOST, 8098)]
        assert (archive_call["served"], archive_call["names"]) == (True, ("studio.local",))
        provider = archive_call["original_master_provider"]
        origin_master = self.work / "tools" / "patcher" / "origin.bin.e"
        origin_master.parent.mkdir(parents=True)
        origin_master.write_bytes(b"origin")
        assert provider(self.work / "server", self.work / "archive") == (origin_master, True)
        client = TestClient(app, base_url="http://192.168.1.5:8097", follow_redirects=False)
        for url, location in (
            ("/bunker/archive", "http://192.168.1.5:8098/"),
            ("/bunker/archive?tab=1&q=a%20b", "http://192.168.1.5:8098/?tab=1&q=a%20b"),
            ("/bunker/archive/story/main/1/1?x=1", "http://192.168.1.5:8098/story/main/1/1?x=1"),
        ):
            response = client.get(url)
            assert response.status_code == 303
            assert response.headers["location"] == location
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["content-security-policy"] == PODS_CSP
            assert response.headers["x-content-type-options"] == "nosniff"
        bad_origin = client.post("/bunker/archive", headers={"Origin": "http://evil.example"})
        assert bad_origin.status_code == 403
        assert bad_origin.json() == {"ok": False, "error": bunker_text.t("common.invalid_origin")}
        assert client.post("/bunker/archive", headers={"Origin": "http://192.168.1.5:8097"}).status_code == 405
        assert archive.state.programs_url == "/bunker/programs"
        backlink = TestClient(archive, follow_redirects=False)
        for host, location in (
            ("192.168.1.5:8098", "http://192.168.1.5:8097/"),
            ("[fd7a::1]:8098", "http://[fd7a::1]:8097/"),
            ("studio.local:8098", "http://studio.local:8097/"),
        ):
            response = backlink.get("/bunker/programs", headers={"host": host})
            assert response.status_code == 303
            assert response.headers["location"] == location
