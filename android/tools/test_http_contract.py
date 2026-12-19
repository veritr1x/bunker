#!/usr/bin/env python3
"""Characterization tests for the external HTTP contract.

These pin current observable behaviour of Pod Programs, the Archive, the second
screen runtime, served mode, and the game guard before the HTTP layer is
rewritten. Where the current code has a known quirk (e.g. auth short-circuits
skipping security/cache headers) the test says so explicitly.

Needs the Android Python requirements and the prepared Tools sources
(scripts/prepare.py), like test_pods_served.py.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import tempfile
import unittest
import wave
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))

import android_runtime
import bunker_text
from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.testclient import TestClient
from http_testlib import (
    assert_cacheable_etag,
    assert_not_cached,
    assert_not_modified,
    assert_rejected_headers,
    run_serializer_slot_probe,
)

PODS_ORIGIN = "http://testserver"
PODS_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
ARCHIVE_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data: blob:; connect-src 'self' blob:; media-src 'self'; frame-ancestors 'none'; "
               "form-action 'self'; base-uri 'none'")


def workspace() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory()


class PodProgramsHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        work = Path(self.temp.name)
        self.assets, self.tools, self.saves = work / "server", work / "tools", work / "saves"
        android_runtime.configure(self.saves, self.assets, self.tools, lambda *a: "{}", print)

    def app_client(self, served=False, names=(), base_url=PODS_ORIGIN):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=served, names=names)
        client = TestClient(app, base_url=base_url, follow_redirects=False)
        client.cookies.set("lunar_tools", "token")
        return app, client

    def test_local_auth_rejects_bad_cookie_or_host_with_pods_envelope(self):
        _, c = self.app_client()
        c.cookies.clear()
        expected = {"ok": False, "error": bunker_text.t("common.private_session_required")}
        for headers in ({}, {"host": "evil.example"}):
            r = c.get("/bunker/state", headers=headers)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json(), expected)
        c.cookies.set("lunar_tools", "wrong")
        r = c.get("/bunker/state")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), expected)
        # Current quirk: short-circuit auth responses have no security/cache headers.
        self.assertNotIn("content-security-policy", r.headers)
        self.assertNotIn("x-content-type-options", r.headers)
        self.assertNotIn("cache-control", r.headers)
        # Host rejection runs before Origin validation too.
        r = c.post("/no-such-route", headers={"host": "evil.example", "Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), expected)
        self.assertNotIn("content-security-policy", r.headers)

    def test_valid_local_auth_state_shape_and_security_headers(self):
        _, c = self.app_client()
        r = c.get("/bunker/state")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIsInstance(body["live"], bool)
        self.assertEqual(body["safe"], sorted(android_runtime.LIVE_SAFE))
        assert_cacheable_etag(r, csp=PODS_CSP)
        self.assertEqual(r.headers["content-type"], "application/json")

    def test_origin_policy_and_precedence(self):
        _, c = self.app_client()
        bad = {"Origin": "http://evil.example"}
        ok = {"Origin": PODS_ORIGIN}
        # GET/HEAD are not Origin-checked.
        self.assertEqual(c.get("/bunker/state", headers=bad).status_code, 200)
        head = c.head("/bunker/state", headers=bad)
        self.assertEqual(head.status_code, 405)  # GET route has no automatic HEAD; not an Origin 403
        self.assertNotEqual(head.status_code, 403)
        # Non-GET requires absent or exact Origin.
        for headers in (bad, {"Origin": "null"}):
            r = c.post("/no-such-route", headers=headers)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
        self.assertEqual(c.post("/no-such-route").status_code, 404)
        self.assertEqual(c.post("/no-such-route", headers=ok).status_code, 404)
        # Cookie and Host/cookie admission run before the Origin check.
        c.cookies.set("lunar_tools", "wrong")
        r = c.post("/no-such-route", headers={"Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), {"ok": False, "error": bunker_text.t("common.private_session_required")})
        c.cookies.set("lunar_tools", "token")
        r = c.post("/no-such-route", headers={"host": "evil.example", "Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), {"ok": False, "error": bunker_text.t("common.private_session_required")})

    def test_default_not_found_and_method_not_allowed_shapes(self):
        _, c = self.app_client()
        r = c.get("/no-such-route")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json(), {"detail": "Not Found"})
        self.assertEqual(r.headers["content-type"], "application/json")
        self.assertEqual(r.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(r.headers["cache-control"], "no-store")
        r = c.get("/backups/create")
        self.assertEqual(r.status_code, 405)
        self.assertEqual(r.json(), {"detail": "Method Not Allowed"})
        self.assertEqual(r.headers["cache-control"], "no-store")
        r = c.get("/users/not-an-int")
        self.assertEqual(r.status_code, 422)
        self.assertIn("detail", r.json())
        self.assertEqual(r.headers["content-type"], "application/json")

    def test_static_cache_rules_and_etag_head(self):
        app, c = self.app_client()
        prefix = app.state.static_prefix
        versioned = prefix + "/static/css/automata.css"
        for method in ("get", "head"):
            r = getattr(c, method)(versioned)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers["cache-control"], "private, max-age=31536000, immutable")
            if method == "get":
                self.assertEqual(r.headers["content-type"], "text/css; charset=utf-8")
        # HEAD bypasses Origin validation like GET; static files answer it.
        self.assertEqual(c.head(versioned, headers={"Origin": "http://evil.example"}).status_code, 200)
        legacy = c.get("/static/css/automata.css")
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.headers["content-type"], "text/css; charset=utf-8")
        self.assertEqual(legacy.headers["cache-control"], "private, no-cache")
        etag = legacy.headers["etag"]
        cached = c.get("/static/css/automata.css", headers={"If-None-Match": etag})
        self.assertEqual(cached.status_code, 304)
        self.assertEqual(cached.headers["cache-control"], "private, no-cache")
        missing = c.get("/static/missing.css")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.headers["cache-control"], "no-store")
        versioned_missing = c.get(prefix + "/static/missing.css")
        self.assertEqual(versioned_missing.status_code, 404)
        self.assertEqual(versioned_missing.headers["cache-control"], "no-store")
        # Auth runs before static files in local mode (both versioned and legacy URLs).
        c.cookies.clear()
        self.assertEqual(c.get(versioned).status_code, 403)
        self.assertEqual(c.get("/static/css/automata.css").status_code, 403)

    def test_read_only_get_etag_conditional_and_exclusions(self):
        _app, c = self.app_client()
        first = c.get("/bunker/state")
        etag = assert_cacheable_etag(first, csp=PODS_CSP)
        cached = c.get("/bunker/state", headers={"If-None-Match": etag})
        assert_not_modified(cached, first)
        self.assertEqual(c.get("/bunker/state", headers={"If-None-Match": '"other"'}).status_code, 200)
        # A changed live state changes the body ETag and returns the new representation.
        with patch.object(android_runtime, "game_live", lambda: True):
            changed = c.get("/bunker/state", headers={"If-None-Match": etag})
            self.assertTrue(changed.json()["live"])
            changed_etag = assert_cacheable_etag(changed, csp=PODS_CSP)
            self.assertNotEqual(changed_etag, etag)
            assert_not_modified(c.get("/bunker/state", headers={"If-None-Match": changed_etag}), changed)
        # GET-only dynamic routes do not expose HEAD; the response is a header-less-body 405 without an ETag.
        head = c.head("/bunker/state", headers={"If-None-Match": "*"})
        assert_not_cached(head, 405)
        # Redirects, errors and mutations stay uncached without ETags.
        assert_not_cached(c.get("/story", headers={"If-None-Match": "*"}), 303)
        assert_not_cached(c.get("/no-such-route", headers={"If-None-Match": "*"}), 404)
        assert_not_cached(c.post("/bunker/state", headers={"If-None-Match": "*"}), 405)
        # Auth failures keep the baseline header-less 403 quirk, even with a conditional header.
        c.cookies.clear()
        assert_rejected_headers(c.get("/bunker/state", headers={"If-None-Match": "*"}))

    @contextmanager
    def guarded_app(self, *, served=False, live=True, close_error="", pause_error="", resume_error=""):
        live_box = {"live": live}
        calls = {"close": 0, "pause": 0, "resume": []}
        self.addCleanup(lambda: setattr(self, "guard_calls", None))

        def close():
            calls["close"] += 1
            return close_error

        def pause():
            calls["pause"] += 1
            return pause_error

        def resume(title=True):
            calls["resume"].append(bool(title))
            return resume_error

        with patch.object(android_runtime, "LIVE_SAFE", frozenset({"/_test/safe"})), \
                patch.object(android_runtime, "CLOSES", frozenset({"/_test/close"})), \
                patch.object(android_runtime, "game_live", lambda: live_box["live"]), \
                patch.object(android_runtime, "close_game", close), \
                patch.object(android_runtime, "pause_game", pause), \
                patch.object(android_runtime, "resume_game", resume):
            origin = "http://192.168.1.5:8090" if served else PODS_ORIGIN
            app, c = self.app_client(served=served, base_url=origin)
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

            yield {"app": app, "client": c, "origin": origin, "calls": calls, "live": live_box,
                   "mode": mode, "called": called}

    def test_game_guard_live_safe_close_and_no_live(self):
        with self.guarded_app(live=False) as g:
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(g["calls"], {"close": 0, "pause": 0, "resume": []})
        with self.guarded_app(live=True) as g:
            c = g["client"]
            self.assertEqual(c.get("/_test/read").status_code, 200)
            self.assertEqual(g["calls"]["pause"], 0)
            self.assertEqual(c.post("/_test/safe", headers={"Origin": PODS_ORIGIN}).status_code, 200)
            self.assertEqual(g["calls"]["pause"], 0)
            r = c.post("/_test/close", headers={"Origin": PODS_ORIGIN})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(g["calls"], {"close": 1, "pause": 0, "resume": []})

    def test_game_guard_ordinary_mutation_resume_title_decisions(self):
        cases = [
            ("ok", True),
            ("unchanged", False),
            ("keep", False),
            ("error400", False),
            ("redirect_error", False),
            ("redirect_message", True),
        ]
        for kind, title in cases:
            with self.subTest(kind=kind), self.guarded_app(live=True) as g:
                g["mode"]["response"] = (kind, 200)
                r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
                self.assertNotIn(r.status_code, (403, 500))
                self.assertEqual(g["calls"]["pause"], 1)
                self.assertEqual(g["calls"]["resume"], [title])

    def test_game_guard_error_paths(self):
        with self.guarded_app(live=True, close_error="closed failed") as g:
            r = g["client"].post("/_test/close", headers={"Origin": PODS_ORIGIN})
            self.assertEqual(r.status_code, 500)
            self.assertEqual(r.json(), {"ok": False, "error": "closed failed"})
            self.assertEqual(g["called"]["handler"], 0)
        with self.guarded_app(live=True, pause_error="pause failed") as g:
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            self.assertEqual(r.status_code, 500)
            self.assertEqual(r.json(), {"ok": False, "error": "pause failed"})
            self.assertEqual(g["called"]["handler"], 0)
        with self.guarded_app(live=True, resume_error="resume failed") as g, \
                patch.object(android_runtime.log, "warning") as warning:
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(g["calls"]["resume"], [True])
            self.assertEqual(warning.call_count, 1)
        with self.guarded_app(live=True) as g:
            g["mode"]["response"] = ("raise", 200)
            r = g["client"].post("/_test/action", headers={"Origin": PODS_ORIGIN})
            self.assertEqual(r.status_code, 500)
            self.assertEqual(r.json(), {"ok": False, "error": "boom"})
            self.assertEqual(g["calls"]["resume"], [True])

    def test_served_close_path_skips_close_and_uses_restart_context(self):
        with self.guarded_app(served=True, live=True) as g:
            r = g["client"].post("/_test/close", headers={"Origin": g["origin"]})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {"next": bunker_text.t("pods.runtime.restart_devices")})
            self.assertEqual(g["calls"]["close"], 0)
            self.assertEqual(g["calls"]["pause"], 1)
            self.assertEqual(g["calls"]["resume"], [True])


class ArchiveHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        work = Path(self.temp.name)
        self.assets, self.archive, self.tools, self.saves = (
            work / "server", work / "archive", work / "tools", work / "saves")
        (self.assets / "assets/revisions/0/assetbundle/text/en").mkdir(parents=True)
        (self.assets / "assets/release").mkdir(parents=True)
        (self.assets / "assets/release/20240404193219.bin.e").write_bytes(b"master")
        android_runtime.configure(self.saves, self.assets, self.tools, lambda *a: "{}", print)
        # Stub the background index builder: /setup and IndexPending pages call
        # Builder.start(), which would otherwise leave an archive-index thread
        # running against the temp fixture after the test cleans it up.
        import archive.app as archive_app
        self.builder_starts = 0

        def record_start(builder):
            self.builder_starts += 1

        patcher = patch.object(archive_app.Builder, "start", record_start)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_app(self, served=False, names=()):
        import android_archive
        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}
        app = android_archive.create_app(self.assets, self.archive, "token", PODS_ORIGIN,
                                         converters=converters, served=served, names=names)
        client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        if not served:
            client.cookies.set("lunar_archive", "token")
        return app, client

    def test_local_auth_and_quirk(self):
        _, c = self.make_app()
        c.cookies.clear()
        r = c.get("/api/status")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), {"ok": False, "error": bunker_text.t("common.private_session_required")})
        self.assertEqual(r.headers["content-type"], "application/json")
        self.assertNotIn("cache-control", r.headers)
        self.assertNotIn("content-security-policy", r.headers)
        self.assertNotIn("x-content-type-options", r.headers)
        c.cookies.set("lunar_archive", "wrong")
        self.assertEqual(c.get("/api/status").status_code, 403)
        self.assertEqual(c.get("/api/status", headers={"host": "evil.example"}).status_code, 403)

    def test_headers_setup_status_and_static(self):
        app, c = self.make_app()
        status = c.get("/api/status")
        self.assertEqual(set(status.json()), {"running", "done", "total", "step", "error", "ready"})
        self.assertEqual(status.headers["content-type"], "application/json")
        assert_cacheable_etag(status, csp=ARCHIVE_CSP)
        setup = c.get("/setup")
        self.assertEqual(setup.status_code, 200)
        self.assertEqual(setup.headers["content-type"], "text/html; charset=utf-8")
        assert_not_cached(setup, 200)
        self.assertEqual(setup.headers["content-security-policy"], ARCHIVE_CSP)
        self.assertIn(b'id="blocks"', setup.content)
        self.assertIn(b'role="progressbar"', setup.content)
        self.assertIn(b'id="step"', setup.content)
        self.assertEqual(self.builder_starts, 1)
        r = c.get("/")
        self.assertEqual(r.status_code, 307)
        self.assertEqual(r.headers["location"], "/setup")
        assert_not_cached(r, 307)
        prefix = app.state.static_prefix
        for url, cache in ((prefix + "/static/css/automata.css", "private, max-age=31536000, immutable"),
                           ("/static/css/automata.css", "private, no-cache")):
            s = c.get(url)
            self.assertEqual(s.status_code, 200, url)
            self.assertEqual(s.headers["content-type"], "text/css; charset=utf-8", url)
            self.assertEqual(s.headers["cache-control"], cache, url)
        self.assertEqual(c.get("/static/missing.css").headers["cache-control"], "no-store")

    def test_read_only_get_etag_conditional_and_setup_no_store(self):
        _, c = self.make_app()
        status = c.get("/api/status")
        etag = assert_cacheable_etag(status, csp=ARCHIVE_CSP)
        cached = c.get("/api/status", headers={"If-None-Match": etag})
        assert_not_modified(cached, status)
        assert_not_cached(c.get("/setup", headers={"If-None-Match": "*"}), 200)
        assert_not_cached(c.get("/story", headers={"If-None-Match": "*"}), 200)
        assert_not_cached(c.get("/", headers={"If-None-Match": "*"}), 307)
        assert_not_cached(c.get("/no-such-route", headers={"If-None-Match": "*"}), 404)
        c.cookies.clear()
        assert_rejected_headers(c.get("/api/status", headers={"If-None-Match": "*"}))

    def test_core_archive_mounts_static_once_and_installs_core_middleware(self):
        import archive.app as archive_app
        import bunker_http.static as static_core
        import bunker_text
        from bunker_http import ResponseHeadersMiddleware
        compute = static_core.compute_static_prefix
        digest_calls = []

        def counted(*args, **kwargs):
            digest_calls.append(args)
            return compute(*args, **kwargs)

        with patch.object(static_core, "compute_static_prefix", side_effect=counted), \
                patch.object(archive_app.pod_static, "mount", side_effect=AssertionError("legacy archive static mount used")), \
                patch.object(bunker_text, "reload", wraps=bunker_text.reload) as reload_mock:
            app, client = self.make_app()
            setup = client.get("/setup")
            self.assertEqual(setup.status_code, 200)
            prefix = app.state.static_prefix
            self.assertIn(f'href="{prefix}/static/css/automata.css"', setup.text)
            self.assertIn(f'href="{prefix}/archive-static/archive.css"', setup.text)
            self.assertEqual(reload_mock.call_count, 1)
            self.assertEqual(client.get("/static/css/automata.css").status_code, 200)
            self.assertEqual(reload_mock.call_count, 1)
        self.assertEqual(len(digest_calls), 1)
        paths = [getattr(route, "path", None) for route in app.routes]
        for path in (prefix + "/static", prefix + "/archive-static", "/static", "/archive-static"):
            self.assertEqual(paths.count(path), 1, path)
        self.assertEqual(sum(1 for middleware in app.user_middleware if middleware.cls is ResponseHeadersMiddleware), 1)

    def test_ready_index_setup_redirects_to_home(self):
        from archive import index
        self.archive.mkdir(parents=True)
        revision = self.assets / "assets/revisions/0"
        master = self.assets / "assets/release/20240404193219.bin.e"
        with sqlite3.connect(self.archive / "archive.db") as db:
            db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
            db.execute("INSERT INTO meta VALUES ('signature', ?)",
                       (json.dumps(index.signature(revision, master)),))
        _, c = self.make_app()
        status = c.get("/api/status")
        self.assertEqual(status.status_code, 200)
        self.assertTrue(status.json()["ready"])
        setup = c.get("/setup")
        self.assertEqual(setup.status_code, 307)
        self.assertEqual(setup.headers["location"], "/")
        self.assertEqual(setup.headers["cache-control"], "no-store")
        self.assertEqual(setup.headers["content-security-policy"], ARCHIVE_CSP)
        self.assertEqual(self.builder_starts, 0)

    def test_origin_served_auth_and_read_only_post(self):
        _, c = self.make_app()
        # Before the index is built, index-backed pages show the progress page
        # at the requested URL rather than a 500; setup retry is the only POST.
        story = c.get("/story")
        self.assertEqual(story.status_code, 200)
        self.assertEqual(story.headers["content-type"], "text/html; charset=utf-8")
        self.assertEqual(story.headers["cache-control"], "no-store")
        self.assertEqual(story.headers["content-security-policy"], ARCHIVE_CSP)
        self.assertIn(b'id="blocks"', story.content)
        self.assertIn(b'role="progressbar"', story.content)
        self.assertIn(b'id="step"', story.content)
        self.assertEqual(self.builder_starts, 1)
        retry = c.post("/setup/retry", headers={"Origin": PODS_ORIGIN})
        self.assertEqual(retry.status_code, 303)
        self.assertEqual(retry.headers["location"], "/setup")
        self.assertEqual(self.builder_starts, 2)
        missing = c.get("/no-such-route")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json(), {"detail": "Not Found"})
        self.assertEqual(missing.headers["content-type"], "application/json")
        self.assertEqual(missing.headers["cache-control"], "no-store")
        bad = {"Origin": "http://evil.example"}
        self.assertEqual(c.post("/api/status", headers=bad).status_code, 403)
        self.assertEqual(c.post("/api/status", headers={"Origin": PODS_ORIGIN}).status_code, 405)
        _app, served = self.make_app(served=True, names=("studio.local",))
        served.base_url = "http://192.168.1.5:8091"
        self.assertEqual(served.get("/api/status", headers={"host": "192.168.1.5:8091"}).status_code, 200)
        bad_host = served.get("/api/status", headers={"host": "evil.example"})
        self.assertEqual(bad_host.status_code, 403)
        self.assertEqual(bad_host.json(), {"ok": False, "error": bunker_text.t("common.unknown_host")})
        bad_both = served.post("/setup/retry", headers={"host": "evil.example", "Origin": "http://evil.example"})
        self.assertEqual(bad_both.status_code, 403)
        self.assertEqual(bad_both.json(), {"ok": False, "error": bunker_text.t("common.unknown_host")})
        bad_origin = served.post("/setup/retry", headers={"host": "192.168.1.5:8091", "Origin": "http://evil.example"})
        self.assertEqual(bad_origin.status_code, 403)
        self.assertEqual(bad_origin.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
        allowed = served.post("/no-such-route", headers={"host": "192.168.1.5:8091",
                                                         "Origin": "http://192.168.1.5:8091"})
        self.assertEqual(allowed.status_code, 404)


class ArchiveMediaHTTP(unittest.TestCase):
    """Archive media routes on a tiny temporary asset tree and index."""

    PNG = b"\x89PNG\r\n\x1a\narchive-png"

    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.assets, self.archive_dir, self.tools, self.saves = (
            self.work / "server", self.work / "archive", self.work / "tools", self.work / "saves")
        self.revision = self.assets / "assets/revisions/0"
        self.bundle = self.revision / "assetbundle"
        (self.bundle / "text/en").mkdir(parents=True)
        (self.assets / "assets/release").mkdir(parents=True)
        self.master = self.assets / "assets/release/20240404193219.bin.e"
        self.master.write_bytes(b"master")
        android_runtime.configure(self.saves, self.assets, self.tools, lambda *a: "{}", print)
        self.failures = {}
        self.write_fixtures()
        self.write_index()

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
        from archive import index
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
            db.execute("INSERT INTO meta VALUES ('signature', ?)",
                       (json.dumps(index.signature(self.revision, self.master)),))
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

    def make_app(self):
        import android_archive
        converters = {"decode": self.decode, "sound": self.sound, "model": self.model, "motion": self.motion,
                      "scenario": None}
        app = android_archive.create_app(self.assets, self.archive_dir, "token", PODS_ORIGIN, converters=converters)
        client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        client.cookies.set("lunar_archive", "token")
        return app, client

    def assert_media_headers(self, response, cache="private, max-age=86400"):
        self.assertEqual(response.headers["cache-control"], cache)
        self.assertEqual(response.headers["content-security-policy"], ARCHIVE_CSP)
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_media_success_headers_and_bodies(self):
        _, client = self.make_app()
        for size in ("thumb", "view", "full"):
            with self.subTest(size=size):
                image = client.get(f"/media/image/{size}/ui/still/picture.assetbundle")
                self.assertEqual(image.status_code, 200)
                self.assertEqual(image.content, self.PNG)
                self.assertEqual(image.headers["content-type"], "image/png")
                self.assert_media_headers(image)
        audio = client.get("/media/audio/audio/bgm/bgm_1_1.assetbundle")
        self.assertEqual(audio.status_code, 200)
        self.assertEqual(audio.content, b"OggS")
        self.assertEqual(audio.headers["content-type"], "audio/ogg")
        self.assert_media_headers(audio)
        pcm = client.get("/media/audio/audio/bgm/bgm_1_1.assetbundle?pcm=true")
        self.assertEqual(pcm.status_code, 200)
        self.assertTrue(pcm.content.startswith(b"RIFF"))
        self.assertEqual(pcm.headers["content-type"], "audio/wav")
        self.assert_media_headers(pcm)
        # Movie FileResponse was not given CACHED, so the wrapper's cache policy makes it no-store.
        movie = client.get("/media/movie/intro.mp4")
        self.assertEqual(movie.status_code, 200)
        self.assertEqual(movie.content, b"mp4-bytes")
        self.assertEqual(movie.headers["content-type"], "video/mp4")
        self.assert_media_headers(movie, cache="no-store")
        model = client.get("/media/model/ch008001.glb")
        self.assertEqual(model.status_code, 200)
        self.assertEqual(model.content, b"glTF")
        self.assertEqual(model.headers["content-type"], "model/gltf-binary")
        self.assert_media_headers(model)
        environment = client.get("/media/environment/bg007001.glb")
        self.assertEqual(environment.status_code, 200)
        self.assertEqual(environment.content, b"glTF")
        self.assertEqual(environment.headers["content-type"], "model/gltf-binary")
        self.assert_media_headers(environment)
        motion = client.get("/media/motion/ch008001/anim_tw_ch008_idle.json")
        self.assertEqual(motion.status_code, 200)
        self.assertEqual(motion.content, b'{"frames":[]}')
        self.assertEqual(motion.headers["content-type"], "application/json")
        self.assert_media_headers(motion)
        waveform = client.get("/media/waveform/1/1")
        self.assertEqual(waveform.status_code, 200)
        body = waveform.json()
        self.assertEqual(set(body), {"seconds", "peaks"})
        self.assertEqual((body["seconds"], len(body["peaks"])), (0.002, 16))
        self.assertEqual(waveform.headers["content-type"], "application/json")
        self.assert_media_headers(waveform)

    def test_media_missing_invalid_and_unready_are_404(self):
        _, client = self.make_app()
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
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json(), {"detail": "Not Found"})
                self.assertEqual(response.headers["content-type"], "application/json")
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["content-security-policy"], ARCHIVE_CSP)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        (self.archive_dir / "archive.db").unlink()
        unready = client.get("/media/waveform/1/1")
        self.assertEqual(unready.status_code, 404)
        self.assertEqual(unready.json(), {"detail": "Not Found"})
        self.assert_media_headers(unready, cache="no-store")

    def test_media_conversion_errors_are_422_with_detail_shapes(self):
        _, client = self.make_app()
        self.failures.update(decode="bad image", sound="bad sound", model="bad model", motion="bad motion")
        cases = (
            ("/media/image/thumb/ui/still/picture.assetbundle", "bad image"),
            ("/media/audio/audio/bgm/bgm_1_1.assetbundle", "bad sound"),
            ("/media/model/ch008001.glb", "bad model"),
            ("/media/environment/bg007001.glb", "bad model"),
            ("/media/motion/ch008001/anim_tw_ch008_idle.json", "bad motion"),
            ("/media/waveform/1/1", "Unprocessable Entity"),
        )
        for url, detail in cases:
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"detail": detail})
                self.assertEqual(response.headers["content-type"], "application/json")
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["content-security-policy"], ARCHIVE_CSP)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_media_method_matrix_auth_and_origin_precedence(self):
        _, client = self.make_app()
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
            with self.subTest(path=path):
                for method in ("post", "put", "delete", "patch"):
                    response = getattr(client, method)(path)
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(response.json(), {"detail": "Method Not Allowed"})
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertEqual(response.headers["content-security-policy"], ARCHIVE_CSP)
                    self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                # FastAPI GET routes do not register HEAD here: baseline returns 405.
                head = client.head(path)
                self.assertEqual(head.status_code, 405)
                self.assertEqual(head.headers["cache-control"], "no-store")
                evil = client.post(path, headers={"Origin": "http://evil.example"})
                self.assertEqual(evil.status_code, 403)
                self.assertEqual(evil.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
                for header in ("cache-control", "content-security-policy", "x-content-type-options"):
                    self.assertNotIn(header, evil.headers)
                allowed = client.post(path, headers={"Origin": PODS_ORIGIN})
                self.assertEqual(allowed.status_code, 405)
                self.assertEqual(allowed.headers["cache-control"], "no-store")
        # GET is not Origin-checked; auth/Host checks still precede Origin on mutations.
        image = paths[0]
        self.assertEqual(client.get(image, headers={"Origin": "http://evil.example"}).status_code, 200)
        client.cookies.set("lunar_archive", "wrong")
        bad_origin = client.post(image, headers={"Origin": "http://evil.example"})
        self.assertEqual(bad_origin.status_code, 403)
        self.assertEqual(bad_origin.json(),
                         {"ok": False, "error": bunker_text.t("common.private_session_required")})
        for header in ("cache-control", "content-security-policy", "x-content-type-options"):
            self.assertNotIn(header, bad_origin.headers)
        client.cookies.clear()
        missing_cookie = client.get(image)
        self.assertEqual(missing_cookie.status_code, 403)
        self.assertEqual(missing_cookie.json(),
                         {"ok": False, "error": bunker_text.t("common.private_session_required")})
        for header in ("cache-control", "content-security-policy", "x-content-type-options"):
            self.assertNotIn(header, missing_cookie.headers)


class SecondScreenHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        android_runtime.configure(self.work / "saves", self.work / "server", self.work / "tools",
                                  lambda *a: "{}", print)
        import second_runtime
        self.second_runtime = second_runtime

    def client(self, cookie="token"):
        app = self.second_runtime.create_app("token", PODS_ORIGIN)
        c = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        if cookie is not None:
            c.cookies.set("lunar_second", cookie)
        return app, c

    def test_auth_headers_origin_and_redirect(self):
        _app, c = self.client(cookie=None)
        r = c.get("/second/state")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), {"ok": False, "error": bunker_text.t("common.private_session_required")})
        self.assertNotIn("cache-control", r.headers)
        self.assertNotIn("content-security-policy", r.headers)
        _, c = self.client()
        self.assertEqual(c.get("/second/state").json(), {"battle": False})
        self.assertEqual(c.get("/second/state").headers["content-type"], "application/json")
        self.assertEqual(c.get("/second/state").headers["cache-control"], "no-store")
        page = c.get("/second/bunker")
        self.assertEqual(page.headers["content-type"], "text/html; charset=utf-8")
        self.assertEqual(page.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(page.headers["x-content-type-options"], "nosniff")
        r = c.get("/")
        self.assertEqual(r.status_code, 307)
        self.assertEqual(r.headers["location"], "/second/map")
        self.assertEqual(c.get("/second/state", headers={"host": "evil.example"}).status_code, 403)
        evil = c.get("/second/state", headers={"Origin": "http://evil.example"})
        self.assertEqual(evil.status_code, 200)
        post = c.post("/second/state", headers={"Origin": "http://evil.example"})
        self.assertEqual(post.status_code, 403)
        self.assertEqual(post.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
        self.assertEqual(post.headers["content-type"], "application/json")
        self.assertEqual(c.post("/second/state").status_code, 405)
        missing = c.get("/second/missing")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.headers["content-type"], "application/json")

    def test_static_versioning_and_cache(self):
        app, c = self.client()
        path = app.state.static_prefix + "/static/css/automata.css"
        self.assertEqual(c.get(path).headers["cache-control"], "private, max-age=31536000, immutable")
        self.assertEqual(c.get("/static/css/automata.css").headers["cache-control"], "private, no-cache")
        missing = c.get("/static/missing.css")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.headers["cache-control"], "no-store")
        c.cookies.clear()
        self.assertEqual(c.get(path).status_code, 403)

    def test_every_registered_route_is_get_only_with_origin_precedence(self):
        from fastapi.routing import APIRoute
        app, client = self.client()
        paths = [re.sub(r"\{[^}]+\}", "1", route.path) for route in app.routes if isinstance(route, APIRoute)]
        self.assertEqual(set(paths), {
            "/", "/second/bunker", "/second/state", "/second/map", "/second/map/state", "/second/map/live",
            "/second/map/picture/1.png", "/second/battle", "/second/battle/state",
            "/decks/portrait/1.png", "/decks/icon/1/1.png"})
        for path in paths:
            with self.subTest(path=path):
                for method in ("post", "put", "delete", "patch"):
                    response = getattr(client, method)(path)
                    self.assertEqual(response.status_code, 405, method)
                    self.assertEqual(response.json(), {"detail": "Method Not Allowed"})
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertEqual(response.headers["content-security-policy"], PODS_CSP)
                    self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                # FastAPI GET routes do not register HEAD here: baseline returns 405.
                head = client.head(path)
                self.assertEqual(head.status_code, 405)
                self.assertEqual(head.headers["cache-control"], "no-store")
                evil = client.post(path, headers={"Origin": "http://evil.example"})
                self.assertEqual(evil.status_code, 403)
                self.assertEqual(evil.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
                for header in ("cache-control", "content-security-policy", "x-content-type-options"):
                    self.assertNotIn(header, evil.headers)
                allowed = client.post(path, headers={"Origin": PODS_ORIGIN})
                self.assertEqual(allowed.status_code, 405)
                self.assertEqual(allowed.headers["cache-control"], "no-store")
        client.cookies.set("lunar_second", "wrong")
        precedence = client.post("/second/map/live?chapter=0", headers={"Origin": "http://evil.example"})
        self.assertEqual(precedence.status_code, 403)
        self.assertEqual(precedence.json(),
                         {"ok": False, "error": bunker_text.t("common.private_session_required")})

    def test_state_map_live_and_battle_json_shapes_and_headers(self):
        _, client = self.client()
        state = client.get("/second/state")
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json(), {"battle": False})
        self.assertEqual(state.headers["content-type"], "application/json")
        self.assertEqual(state.headers["cache-control"], "no-store")
        self.assertEqual(state.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(state.headers["x-content-type-options"], "nosniff")
        root = client.get("/")
        self.assertEqual(root.status_code, 307)
        self.assertEqual(root.headers["location"], "/second/map")
        self.assertEqual(root.headers["cache-control"], "no-store")
        self.assertEqual(root.headers["content-security-policy"], PODS_CSP)
        map_state = client.get("/second/map/state?chapter=0")
        self.assertEqual(map_state.status_code, 200)
        body = map_state.json()
        self.assertEqual(set(body), {"chapter", "chapters", "notices", "picture", "turn", "starts", "obelisks",
                                      "pickups", "here", "version"})
        self.assertEqual(body["chapter"], 0)
        self.assertEqual(len(body["chapters"]), 1)
        self.assertEqual(set(body["chapters"][0]), {"id", "name", "group", "reached", "current", "left"})
        self.assertEqual(body["chapters"][0]["id"], 0)
        self.assertEqual((body["notices"], body["picture"], body["turn"], body["starts"], body["obelisks"],
                          body["pickups"], body["here"]), ([], None, 0, [], [], [], None))
        self.assertRegex(body["version"], r"^[0-9a-f]{12}$")
        self.assertEqual(map_state.headers["content-type"], "application/json")
        assert_cacheable_etag(map_state, csp=PODS_CSP)
        map_live = client.get("/second/map/live?chapter=0")
        self.assertEqual(map_live.status_code, 200)
        self.assertEqual(map_live.json(), {"here": None})
        self.assertEqual(map_live.headers["content-type"], "application/json")
        assert_not_cached(map_live)
        self.assertEqual(map_live.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(map_live.headers["x-content-type-options"], "nosniff")
        battle = client.get("/second/battle/state")
        self.assertEqual(battle.status_code, 200)
        self.assertEqual(battle.json(), {"live": None, "card": None, "version": ""})
        self.assertEqual(battle.headers["content-type"], "application/json")
        assert_not_cached(battle)
        self.assertEqual(battle.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(battle.headers["x-content-type-options"], "nosniff")

    def test_page_and_map_state_etag_conditional_while_live_polls_stay_no_store(self):
        import second_map
        _, client = self.client()
        page = client.get("/second/bunker")
        assert_cacheable_etag(page, csp=PODS_CSP)
        assert_not_modified(client.get("/second/bunker", headers={"If-None-Match": page.headers["etag"]}), page)
        map_state = client.get("/second/map/state?chapter=0")
        etag = assert_cacheable_etag(map_state, csp=PODS_CSP)
        assert_not_modified(client.get("/second/map/state?chapter=0", headers={"If-None-Match": etag}), map_state)
        changed_state = {"picture": None, "turn": 0, "starts": [], "obelisks": [], "pickups": [], "here": None, "version": "changed"}
        with patch.object(second_map, "chapter_state", lambda tables, save, user_id, chapter, files, read=None: changed_state):
            changed = client.get("/second/map/state?chapter=0", headers={"If-None-Match": etag})
        changed_etag = assert_cacheable_etag(changed, csp=PODS_CSP)
        self.assertNotEqual(changed_etag, etag)
        for path in ("/second/state", "/second/map/live?chapter=0", "/second/battle/state"):
            with self.subTest(path=path):
                assert_not_cached(client.get(path, headers={"If-None-Match": "*"}), 200)
        for path in ("/no-such-route", "/second/missing"):
            with self.subTest(path=path):
                assert_not_cached(client.get(path, headers={"If-None-Match": "*"}), 404)
        client.cookies.clear()
        assert_rejected_headers(client.get("/second/bunker", headers={"If-None-Match": "*"}))

    def test_map_live_file_fresh_stale_malformed_and_missing(self):
        import second_map
        saves = self.work / "saves"
        saves.mkdir(parents=True, exist_ok=True)
        live_path = saves / "map.now"
        seen = []

        def place(tables, save, user_id, chapter, files, values):
            seen.append(values)
            return {"u": 0.25, "v": 0.5, "turn": 0} if values is not None else None

        _, client = self.client()
        with patch.object(second_map, "_tables", lambda: None), \
                patch.object(second_map, "_save", lambda: ("", None)), \
                patch.object(second_map, "_files", lambda: None), \
                patch.object(second_map, "live_place", place), \
                patch.object(second_map, "_now_ms", lambda: 10_000):
            live_path.write_text('{"t": 7000, "x": 1, "y": 0, "z": 2, "yaw": 0}')
            fresh = client.get("/second/map/live?chapter=0")
            self.assertEqual(fresh.status_code, 200)
            self.assertEqual(fresh.json(), {"here": {"u": 0.25, "v": 0.5, "turn": 0}})
            self.assertEqual(seen[-1], {"x": 1.0, "z": 2.0, "yaw": 0.0})
            self.assertEqual(fresh.headers["cache-control"], "no-store")
            self.assertEqual(fresh.headers["content-security-policy"], PODS_CSP)
            self.assertEqual(fresh.headers["x-content-type-options"], "nosniff")
            for text in ('{"t": 6999, "x": 1, "y": 0, "z": 2, "yaw": 0}', "not json"):
                with self.subTest(text=text):
                    live_path.write_text(text)
                    stale = client.get("/second/map/live?chapter=0")
                    self.assertEqual(stale.status_code, 200)
                    self.assertEqual(stale.json(), {"here": None})
                    self.assertIsNone(seen[-1])
                    self.assertEqual(stale.headers["cache-control"], "no-store")
            live_path.unlink()
            missing = client.get("/second/map/live?chapter=0")
            self.assertEqual(missing.status_code, 200)
            self.assertEqual(missing.json(), {"here": None})
            self.assertIsNone(seen[-1])
            self.assertEqual(missing.headers["cache-control"], "no-store")

    def test_battle_live_file_fresh_stale_malformed_and_missing(self):
        import second_battle
        saves = self.work / "saves"
        saves.mkdir(parents=True, exist_ok=True)
        live_path = saves / "battle.now"
        payload = {"t": 47_000, "party": [], "enemies": []}
        _, client = self.client()
        with patch.object(second_battle, "_now_ms", lambda: 50_000):
            live_path.write_text(json.dumps(payload))
            self.assertEqual(client.get("/second/state").json(), {"battle": True})
            fresh = client.get("/second/battle/state")
            self.assertEqual(fresh.status_code, 200)
            self.assertEqual(fresh.json(), {"live": payload, "card": None, "version": ""})
            self.assertEqual(fresh.headers["cache-control"], "no-store")
            self.assertEqual(fresh.headers["content-security-policy"], PODS_CSP)
            self.assertEqual(fresh.headers["x-content-type-options"], "nosniff")
            for text in (json.dumps({**payload, "t": 46_999}), "not json"):
                with self.subTest(text=text):
                    live_path.write_text(text)
                    self.assertEqual(client.get("/second/state").json(), {"battle": False})
                    stale = client.get("/second/battle/state")
                    self.assertEqual(stale.status_code, 200)
                    self.assertEqual(stale.json(), {"live": None, "card": None, "version": ""})
                    self.assertEqual(stale.headers["cache-control"], "no-store")
            live_path.unlink()
            self.assertEqual(client.get("/second/state").json(), {"battle": False})
            missing = client.get("/second/battle/state")
            self.assertEqual(missing.json(), {"live": None, "card": None, "version": ""})
            self.assertEqual(missing.headers["cache-control"], "no-store")

    def test_map_picture_success_and_missing_cache_rules(self):
        assetbundle = self.work / "server/assets/revisions/0/assetbundle"
        maps = assetbundle / "ui/world_map/map"
        maps.mkdir(parents=True)
        (maps / "wm_map_000.assetbundle").write_bytes(b"map")
        (maps / "picture.assetbundle").write_bytes(b"picture")

        def world_map(bundle, target):
            Path(target).write_text(json.dumps({
                "imageDirection": 0, "picture": "map/picture.assetbundle",
                "levels": [{"sceneId": 1, "startPoint": [0, 0, 0]}]}))
            return ""

        def texture(bundle, target, size):
            Path(target).write_bytes(b"\x89PNG\r\n\x1a\nworld")
            return ""

        _, client = self.client()
        with patch.object(android_runtime, "WORLD_MAP", world_map), \
                patch.object(android_runtime, "TEXTURE", texture):
            ok = client.get("/second/map/picture/0.png")
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.content, b"\x89PNG\r\n\x1a\nworld")
            self.assertEqual(ok.headers["content-type"], "image/png")
            # Baseline cache_headers has no /second/map/picture/ rule, so successful pictures are no-store.
            self.assertEqual(ok.headers["cache-control"], "no-store")
            self.assertEqual(ok.headers["content-security-policy"], PODS_CSP)
            self.assertEqual(ok.headers["x-content-type-options"], "nosniff")
            missing = client.get("/second/map/picture/1.png")
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing.content, b"")
            self.assertEqual(missing.headers["cache-control"], "no-store")
            self.assertEqual(missing.headers["content-security-policy"], PODS_CSP)
            self.assertEqual(missing.headers["x-content-type-options"], "nosniff")


class ExternalModsHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        work = Path(self.temp.name)
        self.assets, self.tools, self.saves = work / "server", work / "tools", work / "saves"
        android_runtime.configure(self.saves, self.assets, self.tools, lambda *a: "{}", print)
        old_safe = android_runtime.LIVE_SAFE
        self.addCleanup(setattr, android_runtime, "LIVE_SAFE", old_safe)

    def make_app(self, platform="android"):
        from external_mods import pages
        app = android_runtime.create_app("token", PODS_ORIGIN)
        pages.install(app, self.tools, platform)
        c = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        c.cookies.set("lunar_tools", "token")
        return app, c

    @staticmethod
    def route_paths(app):
        return {getattr(route, "path", None) for route in app.routes}

    def test_routes_origin_check_and_live_safe_extension(self):
        from external_mods import pages
        base_safe = android_runtime.LIVE_SAFE
        app, c = self.make_app()
        self.assertTrue(app.state.external_mods)
        self.assertIn("/external-mods/remove", self.route_paths(app))
        # Registration extends the app's core guard, not the process-wide base set.
        self.assertEqual(android_runtime.LIVE_SAFE, base_safe)
        state = c.get("/bunker/state").json()
        self.assertEqual(state["safe"], sorted(base_safe | {"/external-mods/import", "/external-mods/restore",
                                                              "/external-mods/remove"}))
        manager = c.get("/external-mods")
        self.assertEqual(manager.status_code, 200)
        self.assertEqual(manager.headers["content-type"], "text/html; charset=utf-8")
        self.assertEqual(manager.headers["cache-control"], "private, no-cache")
        self.assertRegex(manager.headers["etag"], r'^"[0-9a-f]{64}"$')
        library = c.get("/external-mods/library")
        self.assertEqual(library.status_code, 200)
        self.assertEqual(library.headers["content-type"], "application/json")
        self.assertEqual(library.headers["cache-control"], "private, no-cache")
        self.assertRegex(library.headers["etag"], r'^"[0-9a-f]{64}"$')
        evil = c.post("/external-mods/apply", json=[], headers={"Origin": "http://evil.example"})
        self.assertEqual(evil.status_code, 403)
        self.assertEqual(evil.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
        missing_origin_bodies = (
            ("/external-mods/import?review=1", {"files": {"file": ("pack.zip", b"not a zip")}}),
            ("/external-mods/restore", {"json": {"id": "pack-one", "digest": "d", "prior": "p"}}),
            ("/external-mods/remove", {"json": {"id": "pack-one", "enabled": True, "values": {}, "digest": "d"}}),
            ("/external-mods/apply", {"json": []}),
        )
        for url, body in missing_origin_bodies:
            with self.subTest(url=url):
                missing_origin = c.post(url, **body)
                self.assertEqual(missing_origin.status_code, 403)
                self.assertEqual(missing_origin.json(), {"detail": "Open External Mods inside Pod Programs."})
                self.assertEqual(missing_origin.headers["content-type"], "application/json")
                self.assertNotIn("x-bunker-unchanged", missing_origin.headers)
        with patch.object(pages, "activate", lambda tools, rows, platform: []):
            unchanged = c.post("/external-mods/apply", json=[], headers={"Origin": PODS_ORIGIN})
            self.assertEqual(unchanged.status_code, 200)
            self.assertEqual(unchanged.json(), {"rebuilt": []})
            self.assertEqual(unchanged.headers["x-bunker-unchanged"], "1")
            self.assertEqual(unchanged.headers["content-type"], "application/json")
            self.assertEqual(unchanged.headers["cache-control"], "no-store")
        with patch.object(pages, "activate", lambda tools, rows, platform: ["pack"]):
            changed = c.post("/external-mods/apply", json=[], headers={"Origin": PODS_ORIGIN})
            self.assertEqual(changed.status_code, 200)
            self.assertEqual(changed.json(), {"rebuilt": ["pack"]})
            self.assertNotIn("x-bunker-unchanged", changed.headers)
        with patch.object(pages, "activate", side_effect=OSError("activation failed")):
            failed = c.post("/external-mods/apply", json=[], headers={"Origin": PODS_ORIGIN})
            self.assertEqual(failed.status_code, 400)
            self.assertEqual(failed.json(), {"detail": "activation failed"})
            self.assertEqual(failed.headers["content-type"], "application/json")
            self.assertNotIn("x-bunker-unchanged", failed.headers)
        # Bad rows and pack failures surface as 400 with JSON detail, not 500.
        bad_remove = c.post("/external-mods/remove", json={}, headers={"Origin": PODS_ORIGIN})
        self.assertEqual(bad_remove.status_code, 400)
        self.assertIsInstance(bad_remove.json()["detail"], str)
        self.assertNotIn("x-bunker-unchanged", bad_remove.headers)
        with patch.object(pages.updates, "restore", side_effect=OSError("restore failed")):
            bad_restore = c.post("/external-mods/restore", json={"id": "k", "digest": "d", "prior": "p"},
                                 headers={"Origin": PODS_ORIGIN})
            self.assertEqual(bad_restore.status_code, 400)
            self.assertEqual(bad_restore.json(), {"detail": "restore failed"})
        from zipfile import BadZipFile
        with patch.object(pages, "install_pack", side_effect=BadZipFile("bad zip")):
            bad_import = c.post("/external-mods/import", files={"file": ("pack.zip", b"not a zip")},
                                headers={"Origin": PODS_ORIGIN})
            self.assertEqual(bad_import.status_code, 400)
            self.assertEqual(bad_import.json(), {"detail": "bad zip"})

    def test_platform_gating_and_invalid_platform(self):
        from external_mods import pages
        base_safe = android_runtime.LIVE_SAFE
        app, c = self.make_app(platform="linux")
        self.assertNotIn("/external-mods/remove", self.route_paths(app))
        linux_safe = c.get("/bunker/state").json()["safe"]
        self.assertNotIn("/external-mods/remove", linux_safe)
        self.assertIn("/external-mods/import", linux_safe)
        self.assertIn("/external-mods/apply", self.route_paths(app))
        self.assertEqual(android_runtime.LIVE_SAFE, base_safe)
        missing = c.post("/external-mods/remove", json={}, headers={"Origin": PODS_ORIGIN})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json(), {"detail": "Not Found"})
        app, c = self.make_app(platform="android")
        self.assertIn("/external-mods/remove", self.route_paths(app))
        android_safe = c.get("/bunker/state").json()["safe"]
        self.assertIn("/external-mods/remove", android_safe)
        self.assertEqual(android_runtime.LIVE_SAFE, base_safe)
        with self.assertRaises(ValueError):
            pages.install(android_runtime.create_app("token", PODS_ORIGIN), self.tools, "bogus")

    def test_not_installed_in_served_mode(self):
        from external_mods import pages
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        self.assertFalse(getattr(app.state, "external_mods", False))
        pages.install(app, self.tools, "android")
        self.assertFalse(getattr(app.state, "external_mods", False))
        c = TestClient(app, base_url="http://127.0.0.1:8090", follow_redirects=False)
        self.assertEqual(c.get("/external-mods").status_code, 404)


class Phase4MigrationHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.assets, self.tools, self.saves = self.work / "server", self.work / "tools", self.work / "saves"
        android_runtime.configure(self.saves, self.assets, self.tools, lambda *a: "{}", print)

    def test_next_step_short_circuits_served_restart_before_live_probe(self):
        from bunker_http import RESTART_DEVICES
        live_calls = []

        def live():
            live_calls.append("live")
            return True

        with patch.object(android_runtime, "game_live", live):
            token = RESTART_DEVICES.set(True)
            try:
                self.assertEqual(android_runtime.next_step(), bunker_text.t("pods.runtime.restart_devices"))
            finally:
                RESTART_DEVICES.reset(token)
            self.assertEqual(live_calls, [])
            self.assertEqual(android_runtime.next_step(), bunker_text.t("pods.runtime.title_screen"))
            self.assertEqual(live_calls, ["live"])
        with patch.object(android_runtime, "game_live", lambda: False):
            self.assertEqual(android_runtime.next_step(), bunker_text.t("pods.runtime.deploy"))

    def test_served_closes_real_route_renders_restart_devices_and_local_messages_stay(self):
        from urllib.parse import parse_qs, urlparse

        import android_patcher
        events = {"close": 0, "pause": 0, "resume": []}
        live_box = {"live": False}

        def _new_day_message(client, origin):
            response = client.post("/patcher/new-day", headers={"Origin": origin})
            self.assertEqual(response.status_code, 303)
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

        with patch.object(android_patcher, "start_new_day", lambda now_ms=None: None), \
                patch.object(android_runtime, "game_live", lambda: live_box["live"]), \
                patch.object(android_runtime, "close_game", close), \
                patch.object(android_runtime, "pause_game", pause), \
                patch.object(android_runtime, "resume_game", resume):
            served_app = android_runtime.create_app("token", "http://127.0.0.1:8888", served=True)
            served = TestClient(served_app, base_url="http://192.168.1.5:8090", follow_redirects=False)
            live_box["live"] = True
            message = _new_day_message(served, "http://192.168.1.5:8090")
            self.assertEqual(message, bunker_text.t("pods.patcher.new_day_started",
                                                    next=bunker_text.t("pods.runtime.restart_devices")))
            self.assertEqual(events, {"close": 0, "pause": 1, "resume": [True]})
            local_app = android_runtime.create_app("token", PODS_ORIGIN)
            local = TestClient(local_app, base_url=PODS_ORIGIN, follow_redirects=False)
            local.cookies.set("lunar_tools", "token")
            events.update(close=0, pause=0, resume=[])
            live_box["live"] = False
            message = _new_day_message(local, PODS_ORIGIN)
            self.assertEqual(message, bunker_text.t("pods.patcher.new_day_started",
                                                    next=bunker_text.t("pods.runtime.deploy")))
            self.assertEqual(events, {"close": 0, "pause": 0, "resume": []})
            events.update(close=0, pause=0, resume=[])
            live_box["live"] = True
            message = _new_day_message(local, PODS_ORIGIN)
            self.assertEqual(message, bunker_text.t("pods.patcher.new_day_started",
                                                    next=bunker_text.t("pods.runtime.deploy")))
            self.assertEqual(events, {"close": 1, "pause": 0, "resume": []})

    def test_pods_core_wiring_serializes_and_bounds_media_slots(self):
        with patch.object(android_runtime, "game_live", lambda: False):
            app = android_runtime.create_app("token", PODS_ORIGIN)
        result = run_serializer_slot_probe(
            app,
            base_url=PODS_ORIGIN,
            cookies={"lunar_tools": "token"},
            serial_path="/serial-probe",
            media_path="/program-art/probe",
        )
        self.assertEqual(result.active_during, (1, 3))
        self.assertEqual((result.max_serial, result.max_media), (1, 3))

    def test_pods_editor_shortcut_gets_headers_and_bypasses_guard(self):
        import android_players
        calls = {"close": 0, "pause": 0, "resume": 0}

        def close():
            calls["close"] += 1
            return ""

        def pause():
            calls["pause"] += 1
            return ""

        def resume(title=True):
            calls["resume"] += 1
            return ""

        with patch.object(android_players, "device_player", return_value=42), \
                patch.object(android_runtime, "game_live", lambda: True), \
                patch.object(android_runtime, "close_game", close), \
                patch.object(android_runtime, "pause_game", pause), \
                patch.object(android_runtime, "resume_game", resume):
            app = android_runtime.create_app("token", PODS_ORIGIN)
            client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
            client.cookies.set("lunar_tools", "token")
            response = client.get("/weapons")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/users/42/edit/weapons")
        self.assertEqual(response.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(calls, {"close": 0, "pause": 0, "resume": 0})

    def test_platforms_install_uses_adapter_and_explicit_day_reset_hook(self):
        import android_calendar
        import android_platforms
        from fastapi import APIRouter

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
        self.assertTrue(callable(dispose))
        self.addCleanup(dispose)
        self.assertEqual(sink.routers, [custom])
        self.saves.mkdir(parents=True, exist_ok=True)
        android_calendar.mark_client_days_reset()
        self.assertEqual(hook_calls, ["reset"])
        dispose()
        android_calendar.mark_client_days_reset()
        self.assertEqual(hook_calls, ["reset"])

    def test_day_reset_hooks_are_disposed_and_replaced_per_app(self):
        import android_calendar
        import android_platforms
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
        self.addCleanup(dispose_first)
        self.addCleanup(dispose_second)
        self.assertIs(first_app.state.day_reset_disposer, dispose_first)
        self.assertIs(second_app.state.day_reset_disposer, dispose_second)
        android_calendar.mark_client_days_reset()
        self.assertEqual(calls, ["first", "second"])
        calls.clear()
        dispose_first()
        dispose_first()  # idempotent
        android_calendar.mark_client_days_reset()
        self.assertEqual(calls, ["second"])
        calls.clear()
        dispose_replacement = android_platforms.install(second_app, day_reset_hook=replacement)
        self.addCleanup(dispose_replacement)
        android_calendar.mark_client_days_reset()
        self.assertEqual(calls, ["replacement"])
        calls.clear()
        dispose_replacement()
        android_calendar.mark_client_days_reset()
        self.assertEqual(calls, [])

    def test_archive_create_app_accepts_explicit_master_provider_and_language(self):
        import android_archive
        revision = self.assets / "assets/revisions/0"
        (revision / "assetbundle/text/en").mkdir(parents=True)
        master = self.assets / "assets/release/20240404193219.bin.e"
        master.parent.mkdir(parents=True)
        master.write_bytes(b"master")
        calls = []

        def provider(assets, archive_root):
            calls.append((assets, archive_root))
            return master, False

        language = self.work / "translation/active.json"
        with patch.object(android_archive, "original_master", side_effect=AssertionError("default provider called")), \
                patch.object(android_archive, "active_pack", side_effect=AssertionError("default pack called")):
            app = android_archive.create_app(self.assets, self.work / "archive", "token", PODS_ORIGIN,
                                             converters={"decode": None, "sound": None, "model": None,
                                                         "motion": None, "scenario": None},
                                             original_master_provider=provider, language=language)
        self.assertEqual(calls, [(self.assets, self.work / "archive")])
        self.assertEqual(app.state.summon_list, self.work / "saves" / "summon-list.json")
        client = TestClient(app, base_url=PODS_ORIGIN, follow_redirects=False)
        client.cookies.set("lunar_archive", "token")
        status = client.get("/api/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.headers["content-security-policy"], ARCHIVE_CSP)

    def test_desktop_composition_accepts_injected_fakes(self):
        import android_archive
        import desktop_runtime
        from fastapi import APIRouter
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        archive = FastAPI()
        calls = {}

        def provider(assets, archive_root):
            calls["provider"] = (assets, archive_root)
            return Path("/tmp/master"), True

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

        with patch.object(android_archive, "create_app", side_effect=AssertionError("default factory called")), \
                patch.object(android_archive, "original_master", side_effect=AssertionError("default provider called")), \
                patch.object(desktop_runtime, "_serve"), \
                patch.object(desktop_runtime, "_bind") as bind, \
                patch.object(android_runtime, "WORLD_MAP", android_runtime.WORLD_MAP):
            bind.return_value.getsockname.return_value = ("127.0.0.1", 8091)
            desktop_runtime.serve_others(app, str(self.work / "saves"), str(self.assets), str(self.tools),
                                         "127.0.0.1", 8090, archive_factory=archive_factory,
                                         archive_converters=converters, original_master_provider=provider,
                                         platform_install=platform_install, second_tabs_router=tabs,
                                         world_map=world_map)
            self.assertIs(android_runtime.WORLD_MAP, world_map)
            self.assertEqual(android_runtime.WORLD_MAP("bundle", "target"), "")
        args, kwargs = calls["factory"]
        self.assertEqual(args[0], self.assets)
        self.assertEqual(args[1], (self.work / "saves").resolve().parent / "archive")
        self.assertEqual(args[2:4], ("", ""))
        self.assertIs(args[4], converters)
        self.assertEqual((kwargs["served"], kwargs["names"]), (True, ()))
        self.assertIs(kwargs["original_master_provider"], provider)
        self.assertIs(calls["platform"], app)
        client = TestClient(app, base_url="http://192.168.1.5:8097", follow_redirects=False)
        self.assertEqual(client.get("/second/injected-tab").status_code, 200)

    def test_desktop_composition_requires_provider_aware_archive_factory(self):
        import android_archive
        import desktop_runtime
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

        with patch.object(desktop_runtime, "_serve") as serve, patch.object(desktop_runtime, "_bind") as bind, \
                patch.object(android_archive, "original_master", side_effect=AssertionError("default provider called")):
            with self.subTest(factory="old-signature"), self.assertRaisesRegex(TypeError, "original_master_provider"):
                desktop_runtime.serve_others(
                    app, str(self.work / "saves"), str(self.assets), str(self.tools),
                    "127.0.0.1", 8090, archive_factory=old_factory, archive_converters=converters,
                )
            uninspectable = UninspectableFactory()
            with self.subTest(factory="uninspectable"), self.assertRaisesRegex(TypeError, "original_master_provider"):
                desktop_runtime.serve_others(
                    app, str(self.work / "saves"), str(self.assets), str(self.tools),
                    "127.0.0.1", 8090, archive_factory=uninspectable, archive_converters=converters,
                )
        self.assertEqual(calls, [])
        self.assertEqual(uninspectable.calls, [])
        bind.assert_not_called()
        serve.assert_not_called()

    def test_desktop_composition_closes_socket_when_archive_factory_raises(self):
        import android_archive
        import desktop_runtime
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}

        class Sock:
            def __init__(self):
                self.closed = 0

            def getsockname(self):
                return ("127.0.0.1", 8091)

            def close(self):
                self.closed += 1

        def raising_factory(assets, root, token, origin, archive_converters, *, served=False, names=(),
                            original_master_provider=None):
            raise RuntimeError("archive startup failed")

        sock = Sock()
        with patch.object(desktop_runtime, "_serve") as serve, \
                patch.object(desktop_runtime, "_bind", return_value=sock) as bind, \
                patch.object(android_archive, "original_master", side_effect=AssertionError("default provider called")), \
                self.assertRaisesRegex(RuntimeError, "archive startup failed"):
            desktop_runtime.serve_others(
                app, str(self.work / "saves"), str(self.assets), str(self.tools), "127.0.0.1", 8090,
                archive_factory=raising_factory, archive_converters=converters,
            )
        bind.assert_called_once_with("127.0.0.1", 8091)
        self.assertEqual(sock.closed, 1)
        serve.assert_not_called()

    def test_desktop_composition_accepts_explicit_provider_parameter(self):
        import android_archive
        import desktop_runtime
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True)
        archive = FastAPI()
        seen = {}

        def provider(assets, archive_root):
            return Path("/tmp/master"), True

        def explicit_factory(assets, root, token, origin, archive_converters, *, served=False, names=(),
                             original_master_provider=None):
            seen.update(provider=original_master_provider, served=served, names=names, converters=archive_converters)
            return archive

        converters = {"decode": None, "sound": None, "model": None, "motion": None, "scenario": None}
        with patch.object(desktop_runtime, "_serve"), patch.object(desktop_runtime, "_bind") as bind, \
                patch.object(android_archive, "original_master", side_effect=AssertionError("default provider called")), \
                patch.object(android_runtime, "WORLD_MAP", android_runtime.WORLD_MAP):
            bind.return_value.getsockname.return_value = ("127.0.0.1", 8091)
            desktop_runtime.serve_others(
                app, str(self.work / "saves"), str(self.assets), str(self.tools), "127.0.0.1", 8090,
                archive_factory=explicit_factory, archive_converters=converters,
                original_master_provider=provider, platform_install=lambda target: None,
            )
        self.assertIs(seen["provider"], provider)
        self.assertEqual((seen["served"], seen["names"]), (True, ()))
        self.assertIs(seen["converters"], converters)

    def test_desktop_start_uses_injected_app_factory(self):
        from types import SimpleNamespace

        import desktop_runtime
        app = FastAPI()
        calls = []

        def app_factory(*args, **kwargs):
            calls.append((args, kwargs))
            return app

        class Sock:
            def getsockname(self):
                return ("127.0.0.1", 12345)

        with patch.object(android_runtime, "create_app", side_effect=AssertionError("default factory called")), \
                patch.object(desktop_runtime, "_bind", return_value=Sock()), \
                patch.object(desktop_runtime, "_serve"), \
                patch.object(android_runtime, "configure", return_value=SimpleNamespace(SHIM_LUNAR_TEAR_REF="")), \
                patch.object(android_runtime, "prepare_data"), \
                patch.object(android_runtime, "TEXTURE", android_runtime.TEXTURE), \
                patch.object(android_runtime, "PACKS", android_runtime.PACKS), \
                patch.object(android_runtime, "game_live", android_runtime.game_live), \
                patch.object(android_runtime, "close_game", android_runtime.close_game), \
                patch.object(android_runtime, "pause_game", android_runtime.pause_game), \
                patch.object(android_runtime, "resume_game", android_runtime.resume_game):
            started = desktop_runtime.start(str(self.saves), str(self.assets), str(self.tools), app_factory=app_factory)
        args, kwargs = calls[0]
        self.assertEqual(args, (started["token"], started["url"]))
        self.assertEqual(kwargs, {})
        self.assertTrue(app.state.desktop_pods)


class ServedPodsHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = workspace()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        android_runtime.configure(self.work / "saves", self.work / "server", self.work / "tools",
                                  lambda *a: "{}", print)

    def test_served_host_allowlist_and_origin_without_cookie(self):
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True, names=("studio.tail1234.ts.net",))
        c = TestClient(app, base_url="http://192.168.1.5:8090", follow_redirects=False)
        hosts = ["192.168.1.5:8090", "127.0.0.1:8090", "localhost:8090", "[fd7a::1]:8090",
                 "studio.tail1234.ts.net:8090", "STUDIO.TAIL1234.TS.NET.:8090"]
        for host in hosts:
            self.assertEqual(c.get("/bunker/state", headers={"host": host}).status_code, 200, host)
        src = self.local_hostname()
        self.assertEqual(c.get("/bunker/state", headers={"host": src + ":8090"}).status_code, 200)
        for host in ("evil.example:8090", "192.168.1.5.evil.example:8090", ""):
            r = c.get("/bunker/state", headers={"host": host})
            self.assertEqual(r.status_code, 403, host)
            self.assertEqual(r.json(), {"ok": False, "error": bunker_text.t("common.unknown_host")})
        self.assertEqual(c.post("/no-such-route", headers={"Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(c.post("/no-such-route", headers={"Origin": "http://192.168.1.5:8090"}).status_code, 404)

    def test_desktop_listen_archive_links_backlink_and_port_offset(self):
        import android_archive
        import android_calendar
        import desktop_runtime
        app = android_runtime.create_app("token", PODS_ORIGIN, served=True, names=("studio.local",))
        archive = FastAPI()
        with patch.object(android_archive, "create_app", return_value=archive) as make, \
                patch.object(android_archive, "original_master", android_archive.original_master), \
                patch.object(desktop_runtime, "_serve"), \
                patch.object(desktop_runtime, "_bind") as bind, \
                patch.object(android_runtime, "WORLD_MAP", android_runtime.WORLD_MAP), \
                patch.object(android_calendar, "mark_client_days_reset", android_calendar.mark_client_days_reset):
            bind.return_value.getsockname.return_value = ("127.0.0.1", 8098)
            dispose = desktop_runtime.serve_others(app, str(self.work / "saves"), str(self.work / "server"),
                                                  str(self.work / "tools"), "0.0.0.0", 8097, ("studio.local",))
            if dispose is not None:
                self.addCleanup(dispose)
        bind.assert_called_once_with("0.0.0.0", 8098)
        self.assertEqual((make.call_args.kwargs["served"], make.call_args.kwargs["names"]),
                         (True, ("studio.local",)))
        provider = make.call_args.kwargs["original_master_provider"]
        origin_master = self.work / "tools" / "patcher" / "origin.bin.e"
        origin_master.parent.mkdir(parents=True)
        origin_master.write_bytes(b"origin")
        self.assertEqual(provider(self.work / "server", self.work / "archive"), (origin_master, True))
        client = TestClient(app, base_url="http://192.168.1.5:8097", follow_redirects=False)
        for url, location in (
            ("/bunker/archive", "http://192.168.1.5:8098/"),
            ("/bunker/archive?tab=1&q=a%20b", "http://192.168.1.5:8098/?tab=1&q=a%20b"),
            ("/bunker/archive/story/main/1/1?x=1", "http://192.168.1.5:8098/story/main/1/1?x=1"),
        ):
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"], location)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["content-security-policy"], PODS_CSP)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        bad_origin = client.post("/bunker/archive", headers={"Origin": "http://evil.example"})
        self.assertEqual(bad_origin.status_code, 403)
        self.assertEqual(bad_origin.json(), {"ok": False, "error": bunker_text.t("common.invalid_origin")})
        self.assertEqual(client.post("/bunker/archive", headers={"Origin": "http://192.168.1.5:8097"}).status_code, 405)
        self.assertEqual(archive.state.programs_url, "/bunker/programs")
        backlink = TestClient(archive, follow_redirects=False)
        for host, location in (
            ("192.168.1.5:8098", "http://192.168.1.5:8097/"),
            ("[fd7a::1]:8098", "http://[fd7a::1]:8097/"),
            ("studio.local:8098", "http://studio.local:8097/"),
        ):
            with self.subTest(host=host):
                response = backlink.get("/bunker/programs", headers={"host": host})
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"], location)

    @staticmethod
    def local_hostname():
        import socket
        return socket.gethostname().split(".")[0]


if __name__ == "__main__":
    unittest.main()
