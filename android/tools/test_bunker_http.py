#!/usr/bin/env python3
"""Unit tests for the strictly typed shared HTTP core (bunker_http).

Covers auth/Host/Origin admission modes and precedence, CSP/nosniff/cache and
static mounting, the game-live guard matrix, error envelopes, typed request
state, and the legacy-route adapter seam. Uses temporary workspaces only.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "android/app/src/main/python"))

import bunker_http
import bunker_http.app as bunker_app
import bunker_http.auth as bunker_auth
import bunker_http.caching as bunker_caching
import bunker_http.config as bunker_config
import bunker_http.errors as bunker_errors
import bunker_http.guard as bunker_guard
import bunker_http.headers as bunker_headers
import bunker_http.legacy as bunker_legacy
import bunker_http.middleware as bunker_middleware
import bunker_http.state as bunker_state
import bunker_http.static as bunker_static
import bunker_http.types as bunker_types
import pod_static
from bunker_http import (
    ARCHIVE_CSP,
    PODS_CSP,
    RESTART_DEVICES,
    AppConfig,
    AppFactory,
    CacheConfig,
    ErrorConfig,
    GameGuard,
    GameHooks,
    GuardTexts,
    LocalAuth,
    RequestStateConfig,
    SecurityConfig,
    ServedAuth,
    StaticConfig,
    apply_cache_headers,
    changed_game,
    compute_static_prefix,
    conditional_get,
    install_guard,
    is_static,
    known_host,
    middleware_from_dispatch,
    mount_legacy,
    mount_versioned,
    reload_middleware,
    request_state,
    serialize_requests,
)
from bunker_http.state import RequestState
from http_testlib import run_serializer_slot_probe

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from bunker_http.config import AuthConfig
    from bunker_http.middleware import InnerMiddlewareFactory
    from httpx import Response as HTTPXResponse
    from starlette.middleware.base import RequestResponseEndpoint

LOCAL_ORIGIN = "http://127.0.0.1:7331"
SERVED_ORIGIN = "http://192.168.1.5:8090"
FIXED_SESSION = "test-session-token"


def _workspace(case: unittest.TestCase) -> Path:
    temp: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    return Path(temp.name)


def _write(path: Path, content: bytes = b"sample") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _static_trees(root: Path) -> tuple[Path, Path]:
    web = root / "web-static"
    archive = root / "archive-static"
    _write(web / "css" / "automata.css", b"body{color:red}")
    _write(web / "fonts" / "test.woff2", b"font-data")
    _write(archive / "viewer.js", b"console.log('archive');")
    return web, archive


class FakeText:
    def __init__(self) -> None:
        self.texts: dict[str, str] = {
            "common.private_session_required": "private session required",
            "common.unknown_host": "unknown host",
            "common.invalid_origin": "invalid origin",
            "pods.runtime.restart_devices": "restart devices",
            "pods.runtime.title_screen": "title screen",
            "pods.runtime.deploy": "deploy",
        }
        self.requested: list[str] = []

    def __call__(self, key: str) -> str:
        self.requested.append(key)
        return self.texts.get(key, key)


class FakeControl:
    def __init__(self) -> None:
        self.live_flag = False
        self.close_error = ""
        self.pause_error = ""
        self.resume_error = ""
        self.calls: list[str] = []
        self.resume_titles: list[bool] = []
        self.handler_calls: list[str] = []

    def live(self) -> bool:
        return self.live_flag

    def close(self) -> str:
        self.calls.append("close")
        return self.close_error

    def pause(self) -> str:
        self.calls.append("pause")
        return self.pause_error

    def resume(self, title: bool) -> str:
        self.calls.append("resume")
        self.resume_titles.append(title)
        return self.resume_error

    def reset(self) -> None:
        self.calls.clear()
        self.resume_titles.clear()
        self.handler_calls.clear()


def _local_auth(
    *,
    origin: str = LOCAL_ORIGIN,
    cookie_name: str = "lunar_tools",
    token: str = FIXED_SESSION,
    check_origin: bool = True,
    headers_on_rejection: bool = False,
) -> LocalAuth:
    return LocalAuth.for_origin(
        origin=origin,
        cookie_name=cookie_name,
        token=token,
        check_origin=check_origin,
        headers_on_rejection=headers_on_rejection,
    )


def _served_auth(names: tuple[str, ...] = (), *, headers_on_rejection: bool = False) -> ServedAuth:
    return ServedAuth.for_names(names=names, headers_on_rejection=headers_on_rejection)


def _config(
    *,
    auth: AuthConfig,
    text: FakeText,
    csp: str = PODS_CSP,
    web: Path | None = None,
    archive: Path | None = None,
    mount_legacy_static: bool = True,
    catch_unhandled: bool = False,
    guard: GameGuard | None = None,
    visual: Callable[[Request], bool] | None = None,
    mirror_legacy: bool = True,
    inner_middleware: tuple[InnerMiddlewareFactory, ...] = (),
) -> AppConfig:
    request_state_config = (
        RequestStateConfig(visual=visual, mirror_legacy_attributes=mirror_legacy)
        if visual is not None
        else RequestStateConfig(mirror_legacy_attributes=mirror_legacy)
    )
    return AppConfig(
        name="Bunker Test",
        auth=auth,
        security=SecurityConfig(csp=csp),
        errors=ErrorConfig(t=text, catch_unhandled=catch_unhandled),
        static=StaticConfig(web_root=web, archive_root=archive, mount_legacy=mount_legacy_static),
        request_state=request_state_config,
        guard=guard,
        inner_middleware=inner_middleware,
    )


@dataclass(slots=True)
class AppFixture:
    work: Path
    web: Path
    archive: Path
    text: FakeText
    factory: AppFactory


def _app_fixture(
    case: unittest.TestCase,
    *,
    auth: AuthConfig,
    text: FakeText | None = None,
    csp: str = PODS_CSP,
    include_archive: bool = False,
    mount_legacy_static: bool = True,
    catch_unhandled: bool = False,
    guard: GameGuard | None = None,
    visual: Callable[[Request], bool] | None = None,
    mirror_legacy: bool = True,
    inner_middleware: tuple[InnerMiddlewareFactory, ...] = (),
) -> AppFixture:
    work = _workspace(case)
    web, archive = _static_trees(work)
    resolved_text = FakeText() if text is None else text
    factory = AppFactory(
        _config(
            auth=auth,
            text=resolved_text,
            csp=csp,
            web=web,
            archive=archive if include_archive else None,
            mount_legacy_static=mount_legacy_static,
            catch_unhandled=catch_unhandled,
            guard=guard,
            visual=visual,
            mirror_legacy=mirror_legacy,
            inner_middleware=inner_middleware,
        )
    )
    return AppFixture(work=work, web=web, archive=archive, text=resolved_text, factory=factory)


def _client(
    app: FastAPI,
    *,
    base_url: str = LOCAL_ORIGIN,
    cookie: tuple[str, str] | None = None,
    raise_server_exceptions: bool = True,
) -> TestClient:
    client = TestClient(app, base_url=base_url, follow_redirects=False, raise_server_exceptions=raise_server_exceptions)
    if cookie is not None:
        client.cookies.set(cookie[0], cookie[1])
    return client


class HTTPTestCase(unittest.TestCase):
    work: Path
    web: Path
    archive: Path
    text: FakeText
    factory: AppFactory

    def install_fixture(self, fixture: AppFixture) -> AppFixture:
        self.work = fixture.work
        self.web = fixture.web
        self.archive = fixture.archive
        self.text = fixture.text
        self.factory = fixture.factory
        return fixture

    def assert_rejected(
        self,
        response: HTTPXResponse,
        message: str,
        *,
        headers_present: bool = False,
        csp: str = PODS_CSP,
    ) -> None:
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"ok": False, "error": message})
        self.assertEqual(response.headers["content-type"], "application/json")
        if headers_present:
            self.assertEqual(response.headers["content-security-policy"], csp)
            self.assertEqual(response.headers["x-content-type-options"], "nosniff")
            self.assertEqual(response.headers["cache-control"], "no-store")
        else:
            self.assert_no_security_headers(response)

    def assert_security_headers(self, response: HTTPXResponse, csp: str = PODS_CSP, cache: str = "no-store") -> None:
        self.assertEqual(response.headers["content-security-policy"], csp)
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["cache-control"], cache)

    def assert_no_security_headers(self, response: HTTPXResponse) -> None:
        self.assertNotIn("cache-control", response.headers)
        self.assertNotIn("content-security-policy", response.headers)
        self.assertNotIn("x-content-type-options", response.headers)

    def assert_detail_response(
        self,
        response: HTTPXResponse,
        status_code: int,
        detail: str,
        *,
        csp: str = PODS_CSP,
    ) -> None:
        self.assertEqual(response.status_code, status_code)
        self.assertEqual(response.json(), {"detail": detail})
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assert_security_headers(response, csp=csp)


class PackageExportsTests(HTTPTestCase):
    def test_package_all_is_unique_resolvable_and_expected(self) -> None:
        names = list(bunker_http.__all__)
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(hasattr(bunker_http, name))
        combined: list[str] = []
        for module in (
            bunker_app,
            bunker_auth,
            bunker_caching,
            bunker_config,
            bunker_errors,
            bunker_guard,
            bunker_headers,
            bunker_legacy,
            bunker_middleware,
            bunker_state,
            bunker_static,
            bunker_types,
        ):
            with self.subTest(module=module.__name__):
                module_all = list(module.__all__)
                self.assertEqual(len(module_all), len(set(module_all)))
                for name in module_all:
                    with self.subTest(module=module.__name__, name=name):
                        self.assertTrue(hasattr(module, name))
                combined.extend(module_all)
        self.assertEqual(len(combined), len(set(combined)))
        self.assertEqual(set(names), set(combined))
        expected = {
            "ARCHIVE_CSP",
            "DEFAULT_CACHE_CONFIG",
            "DEFAULT_MEDIA_EXACT_PATHS",
            "DEFAULT_MEDIA_PREFIXES",
            "DEFAULT_STATIC_CONFIG",
            "PODS_CSP",
            "RESTART_DEVICES",
            "AppConfig",
            "AppFactory",
            "AppMode",
            "AuthConfig",
            "AuthFailure",
            "AuthOptions",
            "CacheConfig",
            "DispatchFunction",
            "ErrorConfig",
            "ErrorPayload",
            "GameControl",
            "GameGuard",
            "GameHooks",
            "GuardStatePayload",
            "GuardTexts",
            "InnerMiddlewareFactory",
            "JsonObject",
            "JsonValue",
            "LegacyAdapter",
            "LocalAuth",
            "RequestState",
            "RequestStateConfig",
            "ResponseHeadersMiddleware",
            "SecurityConfig",
            "ServedAuth",
            "StaticConfig",
            "Translator",
            "admit_request",
            "apply_cache_headers",
            "apply_security_headers",
            "changed_game",
            "compute_static_prefix",
            "conditional_get",
            "configure_static",
            "create_app",
            "error_response",
            "find_request_state",
            "install_guard",
            "is_static",
            "known_host",
            "middleware_from_dispatch",
            "mount_legacy",
            "mount_versioned",
            "reload_middleware",
            "request_state",
            "restart_devices_requested",
            "serialize_requests",
        }
        self.assertEqual(set(names), expected)


def _state_route(request: Request) -> JSONResponse:
    state = request_state(request)
    return JSONResponse(
        {
            "ok": True,
            "static_prefix": state.static_prefix,
            "served": state.served,
            "visual": state.visual,
            "legacy_static_prefix": request.state.static_prefix,
            "legacy_served": request.state.served,
            "legacy_visual": request.state.visual,
            "app_served": request.app.state.served,
            "app_static_prefix": request.app.state.static_prefix,
        }
    )


def _ok_route(request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, "path": request.url.path})


def _ping_route() -> JSONResponse:
    return JSONResponse({"ok": True})


class LocalAuthTests(HTTPTestCase):
    def setUp(self) -> None:
        self.install_fixture(
            _app_fixture(
                self,
                auth=_local_auth(),
                visual=lambda request: request.cookies.get("lunar_design", "new") == "new",
            )
        )
        app = self.factory.app
        app.add_api_route("/api/state", _state_route, methods=["GET"])
        app.add_api_route("/api/ping", _ping_route, methods=["GET", "HEAD"])
        app.add_api_route("/api/mutate", _ok_route, methods=["POST"])

        def count_route(count: int) -> JSONResponse:
            return JSONResponse({"count": count})

        app.add_api_route("/api/count/{count}", count_route, methods=["GET"])
        self.client = _client(app, cookie=("lunar_tools", "test-session-token"))

    def test_local_admission_success_state_and_headers(self) -> None:
        response = self.client.get("/api/state")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["static_prefix"], self.factory.static_prefix)
        self.assertEqual(body["legacy_static_prefix"], self.factory.static_prefix)
        self.assertEqual(body["app_static_prefix"], self.factory.static_prefix)
        self.assertFalse(body["served"])
        self.assertFalse(body["legacy_served"])
        self.assertFalse(body["app_served"])
        self.assertTrue(body["visual"])
        self.assertTrue(body["legacy_visual"])
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assert_security_headers(response)

        classic = _client(self.factory.app, cookie=("lunar_tools", "test-session-token"))
        classic.cookies.set("lunar_design", "classic")
        classic_response = classic.get("/api/state")
        self.assertEqual(classic_response.status_code, 200)
        self.assertFalse(classic_response.json()["visual"])
        self.assertFalse(classic_response.json()["legacy_visual"])

    def test_local_missing_wrong_cookie_and_host_are_indistinguishable(self) -> None:
        no_cookie = _client(self.factory.app)
        self.assert_rejected(no_cookie.get("/api/state"), "private session required")
        self.assertEqual(self.text.requested[-1], "common.private_session_required")

        wrong = _client(self.factory.app, cookie=("lunar_tools", "wrong"))
        self.assert_rejected(wrong.get("/api/state"), "private session required")
        self.assert_rejected(wrong.post("/api/mutate"), "private session required")

        other_cookie = _client(self.factory.app, cookie=("lunar_archive", "test-session-token"))
        self.assert_rejected(other_cookie.get("/api/state"), "private session required")

        bad_host = self.client.get("/api/state", headers={"host": "evil.example"})
        self.assert_rejected(bad_host, "private session required")

        # The text provider is consulted per request, so language reloads apply.
        self.text.texts["common.private_session_required"] = "translated session"
        self.assert_rejected(no_cookie.get("/api/state"), "translated session")
        self.assertEqual(self.text.requested[-1], "common.private_session_required")

    def test_local_origin_policy_and_precedence(self) -> None:
        bad_origin = {"Origin": "http://evil.example"}
        good_origin = {"Origin": LOCAL_ORIGIN}
        # GET/HEAD bypass Origin validation.
        self.assertEqual(self.client.get("/api/state", headers=bad_origin).status_code, 200)
        self.assertEqual(self.client.get("/api/state", headers={"Origin": "null"}).status_code, 200)
        self.assertEqual(self.client.head("/api/ping", headers=bad_origin).status_code, 200)

        # Non-GET requires absent or exact Origin.
        for headers in (bad_origin, {"Origin": "null"}, {"Origin": "http://127.0.0.1:9999"}):
            with self.subTest(headers=headers):
                response = self.client.post("/api/mutate", headers=headers)
                self.assert_rejected(response, "invalid origin")
                self.assertEqual(self.text.requested[-1], "common.invalid_origin")
        self.assertEqual(self.client.post("/api/mutate").status_code, 200)
        self.assertEqual(self.client.post("/api/mutate", headers=good_origin).status_code, 200)

        # Unmatched routes still go through auth/Origin before routing.
        self.assertEqual(self.client.post("/no-such-route").status_code, 404)
        self.assertEqual(self.client.post("/no-such-route", headers=good_origin).status_code, 404)
        self.assert_rejected(self.client.post("/no-such-route", headers=bad_origin), "invalid origin")

        # Host/cookie admission precedes Origin validation.
        wrong_cookie = _client(self.factory.app, cookie=("lunar_tools", "wrong"))
        self.assert_rejected(wrong_cookie.post("/api/mutate", headers=bad_origin), "private session required")
        bad_both = self.client.post("/api/mutate", headers={"host": "evil.example", "Origin": "http://evil.example"})
        self.assert_rejected(bad_both, "private session required")

    def test_local_docs_disabled_and_default_error_shapes(self) -> None:
        for path in ("/docs", "/redoc", "/openapi.json"):
            with self.subTest(path=path):
                self.assert_detail_response(self.client.get(path), 404, "Not Found")
        self.assert_detail_response(self.client.get("/api/missing"), 404, "Not Found")
        self.assert_detail_response(self.client.get("/api/mutate"), 405, "Method Not Allowed")
        invalid = self.client.get("/api/count/not-an-int")
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("detail", invalid.json())
        self.assertEqual(invalid.headers["content-type"], "application/json")
        self.assert_security_headers(invalid)

    def test_malformed_or_non_ascii_cookie_is_rejected_without_500(self) -> None:
        anonymous = _client(self.factory.app)
        for cookie_header in (
            b"lunar_tools=\xff",
            b"lunar_tools=t\xe9st",
            b'lunar_tools="unterminated\xff',
            b"lunar_tools=abc; malformed",
        ):
            with self.subTest(cookie_header=cookie_header):
                response = anonymous.get("/api/state", headers=[(b"cookie", cookie_header)])
                self.assert_rejected(response, "private session required")

    def test_local_static_cache_rules_and_auth_order(self) -> None:
        prefix = self.factory.static_prefix
        self.assertRegex(prefix, r"^/ui/[0-9a-f]{16}$")
        versioned = prefix + "/static/css/automata.css"
        for method in ("get", "head"):
            response = getattr(self.client, method)(versioned)
            self.assertEqual(response.status_code, 200)
            self.assert_security_headers(response, cache="private, max-age=31536000, immutable")
            if method == "get":
                self.assertEqual(response.headers["content-type"], "text/css; charset=utf-8")
        font = self.client.get(prefix + "/static/fonts/test.woff2")
        self.assertEqual(font.status_code, 200)
        self.assertEqual(font.headers["content-type"], "font/woff2")
        self.assertEqual(font.headers["cache-control"], "private, max-age=31536000, immutable")
        legacy = self.client.get("/static/css/automata.css")
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.headers["cache-control"], "private, no-cache")
        etag = legacy.headers["etag"]
        cached = self.client.get("/static/css/automata.css", headers={"If-None-Match": etag})
        self.assertEqual(cached.status_code, 304)
        self.assertEqual(cached.headers["cache-control"], "private, no-cache")
        missing = self.client.get("/static/missing.css")
        self.assertEqual(missing.status_code, 404)
        self.assert_security_headers(missing)
        missing_versioned = self.client.get(prefix + "/static/missing.css")
        self.assertEqual(missing_versioned.status_code, 404)
        self.assertEqual(missing_versioned.headers["cache-control"], "no-store")
        # Web-only Pods config does not mount archive-static.
        self.assertEqual(self.client.get(prefix + "/archive-static/viewer.js").status_code, 404)
        # Origin is bypassed on GET/HEAD, including static.
        self.assertEqual(self.client.head(versioned, headers={"Origin": "http://evil.example"}).status_code, 200)

        # Local auth runs before static files (both versioned and legacy URLs).
        anonymous = _client(self.factory.app)
        self.assert_rejected(anonymous.get(versioned), "private session required")
        head_rejected = anonymous.head(versioned)
        self.assertEqual(head_rejected.status_code, 403)
        self.assert_no_security_headers(head_rejected)
        self.assert_rejected(anonymous.get("/static/css/automata.css"), "private session required")
        self.assert_rejected(anonymous.get(prefix + "/static/missing.css"), "private session required")

    def test_headers_on_rejection_is_opt_in_for_future_hardening(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth(headers_on_rejection=True), csp=ARCHIVE_CSP)
        client = _client(fixture.factory.app, cookie=("lunar_tools", "wrong"))
        response = client.get("/no-such-route")
        self.assert_rejected(response, "private session required", headers_present=True, csp=ARCHIVE_CSP)


class ServedAuthTests(HTTPTestCase):
    def setUp(self) -> None:
        self.names = ("studio.tail1234.ts.net",)
        self.install_fixture(
            _app_fixture(
                self,
                auth=_served_auth(self.names),
                catch_unhandled=True,
            )
        )
        self.factory.app.add_api_route("/api/read", _state_route, methods=["GET"])
        self.factory.app.add_api_route("/api/ping", _ping_route, methods=["GET", "HEAD"])
        self.factory.app.add_api_route("/api/mutate", _ok_route, methods=["POST"])
        self.client = _client(self.factory.app, base_url=SERVED_ORIGIN)

    def test_served_host_allowlist_without_cookie(self) -> None:
        own = socket.gethostname().split(".")[0]
        accepted = [
            "192.168.1.5:8090",
            "127.0.0.1:8090",
            "localhost:8090",
            "localhost.:8090",
            "[fd7a::1]:8090",
            "[::1]:8090",
            "studio.tail1234.ts.net:8090",
            "STUDIO.TAIL1234.TS.NET.:8090",
            own + ":8090",
            own.upper() + ".local:8090",
        ]
        for host in accepted:
            with self.subTest(host=host):
                response = self.client.get("/api/read", headers={"host": host})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["served"])
                self.assertTrue(response.json()["app_served"])
                self.assert_security_headers(response)
        # Cookies are ignored in served mode.
        ignored_cookie = _client(self.factory.app, base_url=SERVED_ORIGIN, cookie=("lunar_tools", "wrong"))
        self.assertEqual(ignored_cookie.get("/api/read").status_code, 200)
        for host in ("evil.example:8090", "192.168.1.5.evil.example:8090", "studio.tail1234.ts.net.evil.example:8090", ""):
            with self.subTest(host=host):
                response = self.client.get("/api/read", headers={"host": host})
                self.assert_rejected(response, "unknown host")
        self.assertEqual(self.text.requested[-1], "common.unknown_host")

    def test_known_host_edge_cases(self) -> None:
        own = socket.gethostname().lower()
        short = own.split(".")[0]
        self.assertTrue(known_host("192.168.1.5:8090"))
        self.assertTrue(known_host("[fd7a::1]:8090"))
        self.assertTrue(known_host("LOCALHOST.:8090"))
        self.assertTrue(known_host(short.upper() + ".local.:8090"))
        self.assertTrue(known_host("Studio.Example:1234", ["studio.example"]))
        for host in ("", "evil.example:8090", "192.168.1.5.evil.example:8090", "fd7a::1", "[not-ip]:8090"):
            with self.subTest(host=host):
                self.assertFalse(known_host(host, ["studio.example"]))

    def test_served_origin_depends_on_host_and_precedence(self) -> None:
        origin = {"Origin": SERVED_ORIGIN}
        bad_origins = (
            {"Origin": "http://evil.example"},
            {"Origin": "null"},
            {"Origin": "http://192.168.1.5:9999"},
        )
        self.assertEqual(self.client.post("/api/mutate").status_code, 200)
        self.assertEqual(self.client.post("/api/mutate", headers=origin).status_code, 200)
        self.assertEqual(self.client.get("/api/read", headers={"Origin": "http://evil.example"}).status_code, 200)
        self.assertEqual(self.client.head("/api/ping", headers={"Origin": "http://evil.example"}).status_code, 200)
        for bad in bad_origins:
            with self.subTest(headers=bad):
                self.assert_rejected(self.client.post("/api/mutate", headers=bad), "invalid origin")
        # Origin must match the actual request Host, not the loopback origin.
        studio_host = "studio.tail1234.ts.net:8090"
        wrong = self.client.post("/api/mutate", headers={"host": studio_host, "Origin": SERVED_ORIGIN})
        self.assert_rejected(wrong, "invalid origin")
        right = self.client.post("/api/mutate", headers={"host": studio_host, "Origin": "http://" + studio_host})
        self.assertEqual(right.status_code, 200)
        dotted = "STUDIO.TAIL1234.TS.NET.:8090"
        self.assertEqual(
            self.client.post("/api/mutate", headers={"host": dotted, "Origin": "http://" + dotted}).status_code,
            200,
        )
        # Host check precedes Origin check.
        bad_both = self.client.post("/api/mutate", headers={"host": "evil.example:8090", "Origin": "http://evil.example:8090"})
        self.assert_rejected(bad_both, "unknown host")
        self.assert_rejected(self.client.post("/api/mutate", headers={"host": "evil.example:8090"}), "unknown host")

    def test_served_static_and_auth_order(self) -> None:
        prefix = self.factory.static_prefix
        versioned = prefix + "/static/css/automata.css"
        self.assertEqual(self.client.get(versioned).status_code, 200)
        self.assertEqual(self.client.get(versioned).headers["cache-control"], "private, max-age=31536000, immutable")
        self.assertEqual(self.client.get("/static/css/automata.css").headers["cache-control"], "private, no-cache")
        self.assertEqual(self.client.head(versioned, headers={"Origin": "http://evil.example"}).status_code, 200)
        self.assert_rejected(self.client.get(versioned, headers={"host": "evil.example:8090"}), "unknown host")
        self.assert_rejected(
            self.client.post("/static/css/automata.css", headers={"Origin": "http://evil.example"}),
            "invalid origin",
        )
        allowed_post = self.client.post("/static/css/automata.css", headers={"host": "192.168.1.5:8090", "Origin": SERVED_ORIGIN})
        self.assert_detail_response(allowed_post, 405, "Method Not Allowed")

    def test_headers_on_rejection_for_served_unknown_host_and_origin(self) -> None:
        fixture = _app_fixture(
            self,
            auth=_served_auth(self.names, headers_on_rejection=True),
            csp=ARCHIVE_CSP,
        )
        client = _client(fixture.factory.app, base_url=SERVED_ORIGIN)
        self.assert_rejected(
            client.get("/no-such-route", headers={"host": "evil.example:8090"}),
            "unknown host",
            headers_present=True,
            csp=ARCHIVE_CSP,
        )
        self.assert_rejected(
            client.post("/no-such-route", headers={"Origin": "null"}),
            "invalid origin",
            headers_present=True,
            csp=ARCHIVE_CSP,
        )

    def test_served_archive_equivalent_config(self) -> None:
        text = FakeText()
        factory = AppFactory(
            _config(
                auth=_served_auth(self.names),
                text=text,
                csp=ARCHIVE_CSP,
                web=self.web,
                archive=self.archive,
                catch_unhandled=False,
            )
        )
        factory.app.add_api_route("/archive/read", _ok_route, methods=["GET"])

        def archive_failure() -> JSONResponse:
            message = "archive boom"
            raise RuntimeError(message)

        factory.app.add_api_route("/archive/fail", archive_failure, methods=["GET"])
        self.assertNotEqual(factory.static_prefix, compute_static_prefix(self.web))
        client = _client(factory.app, base_url=SERVED_ORIGIN)
        response = client.get("/archive/read", headers={"host": "studio.tail1234.ts.net:8090"})
        self.assertEqual(response.status_code, 200)
        self.assert_security_headers(response, csp=ARCHIVE_CSP)
        self.assert_rejected(client.get("/archive/read", headers={"host": "evil.example:8090"}), "unknown host")
        self.assert_rejected(
            client.post("/archive/read", headers={"host": "evil.example:8090", "Origin": "http://evil.example:8090"}),
            "unknown host",
        )
        self.assert_rejected(
            client.post("/archive/read", headers={"Origin": "null"}),
            "invalid origin",
        )
        prefix = factory.static_prefix
        versioned_archive = client.get(prefix + "/archive-static/viewer.js")
        self.assertEqual(versioned_archive.status_code, 200)
        self.assert_security_headers(versioned_archive, csp=ARCHIVE_CSP, cache="private, max-age=31536000, immutable")
        legacy_archive = client.get("/archive-static/viewer.js")
        self.assertEqual(legacy_archive.status_code, 200)
        self.assert_security_headers(legacy_archive, csp=ARCHIVE_CSP, cache="private, no-cache")
        missing = client.get("/archive/missing")
        self.assert_detail_response(missing, 404, "Not Found", csp=ARCHIVE_CSP)
        with self.assertRaises(RuntimeError):
            client.get("/archive/fail")

    def test_local_archive_and_second_screen_equivalent_configs(self) -> None:
        archive_text = FakeText()
        archive_factory = AppFactory(
            _config(
                auth=_local_auth(cookie_name="lunar_archive"),
                text=archive_text,
                csp=ARCHIVE_CSP,
                web=self.web,
                archive=self.archive,
                catch_unhandled=False,
            )
        )
        archive_factory.app.add_api_route("/archive/page", _ok_route, methods=["GET"])
        archive_factory.app.add_api_route("/archive/mutate", _ok_route, methods=["POST"])
        archive = _client(
            archive_factory.app,
            cookie=("lunar_archive", "test-session-token"),
        )
        self.assertEqual(archive.get("/archive/page").status_code, 200)
        self.assert_security_headers(archive.get("/archive/page"), csp=ARCHIVE_CSP)
        self.assertEqual(
            archive.get(archive_factory.static_prefix + "/archive-static/viewer.js").headers["cache-control"],
            "private, max-age=31536000, immutable",
        )
        self.assertEqual(archive.get("/archive-static/viewer.js").headers["cache-control"], "private, no-cache")
        self.assertEqual(archive.post("/archive/mutate").status_code, 200)
        self.assertEqual(archive.post("/archive/mutate", headers={"Origin": LOCAL_ORIGIN}).status_code, 200)
        self.assert_rejected(archive.post("/archive/mutate", headers={"Origin": "http://evil.example"}), "invalid origin")
        self.assert_rejected(archive.post("/archive/mutate", headers={"Origin": "null"}), "invalid origin")
        self.assert_rejected(archive.get("/archive/page", headers={"host": "evil.example"}), "private session required")
        self.assert_rejected(
            archive.post("/archive/mutate", headers={"host": "evil.example", "Origin": "http://evil.example"}),
            "private session required",
        )
        anonymous_archive = _client(archive_factory.app)
        self.assert_rejected(
            anonymous_archive.get(archive_factory.static_prefix + "/static/css/automata.css"),
            "private session required",
        )
        self.assert_rejected(anonymous_archive.get("/archive/page"), "private session required")
        wrong_archive_cookie = _client(archive_factory.app, cookie=("lunar_tools", "test-session-token"))
        self.assert_rejected(wrong_archive_cookie.get("/archive/page"), "private session required")

        second_text = FakeText()
        second_factory = AppFactory(
            _config(
                auth=_local_auth(cookie_name="lunar_second"),
                text=second_text,
                csp=PODS_CSP,
                web=self.web,
                catch_unhandled=False,
            )
        )
        second_factory.app.add_api_route("/second/state", _ok_route, methods=["GET"])
        second = _client(second_factory.app, cookie=("lunar_second", "test-session-token"))
        state = second.get("/second/state")
        self.assertEqual(state.status_code, 200)
        self.assert_security_headers(state, csp=PODS_CSP)
        # Read-only second screen: mutations pass auth then hit FastAPI 405 with headers.
        self.assertEqual(second.post("/second/state").status_code, 405)
        self.assert_security_headers(second.post("/second/state"))
        self.assert_rejected(second.post("/second/state", headers={"Origin": "http://evil.example"}), "invalid origin")
        self.assertEqual(second.get("/second/state", headers={"Origin": "http://evil.example"}).status_code, 200)
        self.assert_rejected(second.get("/second/state", headers={"host": "evil.example"}), "private session required")
        self.assert_rejected(
            second.post("/second/state", headers={"host": "evil.example", "Origin": "http://evil.example"}),
            "private session required",
        )
        anonymous_second = _client(second_factory.app)
        self.assert_rejected(anonymous_second.get("/second/state"), "private session required")
        wrong_second = _client(second_factory.app, cookie=("lunar_second", "wrong"))
        self.assert_rejected(wrong_second.get("/second/state"), "private session required")
        self.assert_rejected(
            anonymous_second.get(second_factory.static_prefix + "/static/css/automata.css"),
            "private session required",
        )
        self.assertEqual(second.get("/archive-static/viewer.js").status_code, 404)


class StaticAndCacheTests(HTTPTestCase):
    def setUp(self) -> None:
        self.install_fixture(_app_fixture(self, auth=_local_auth(), include_archive=True))
        app = self.factory.app

        def cached_image() -> Response:
            return Response("img", media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})

        def plain_image() -> Response:
            return Response("img", media_type="image/png")

        def page() -> Response:
            return Response("<h1>page</h1>", media_type="text/html")

        def redirect() -> RedirectResponse:
            return RedirectResponse("/target", status_code=303)

        app.add_api_route("/media/image/x", cached_image, methods=["GET", "POST"])
        app.add_api_route("/media/movie/x", plain_image, methods=["GET"])
        app.add_api_route("/program-art/a/b", cached_image, methods=["GET"])
        app.add_api_route("/decks/portrait/1.png", cached_image, methods=["GET"])
        app.add_api_route("/decks/icon/kind/1.png", cached_image, methods=["GET"])
        app.add_api_route("/patcher/calendar/art", cached_image, methods=["GET"])
        app.add_api_route("/page", page, methods=["GET"])
        app.add_api_route("/redirect", redirect, methods=["GET"])
        self.client = _client(app, cookie=("lunar_tools", "test-session-token"))

    def test_static_prefix_matches_pod_static_delegation(self) -> None:
        prefix = compute_static_prefix(self.web, self.archive)
        self.assertEqual(prefix, self.factory.static_prefix)
        legacy_app = FastAPI()
        self.assertEqual(pod_static.mount(legacy_app, self.web, self.archive), prefix)
        self.assertEqual(legacy_app.state.static_prefix, prefix)
        self.assertEqual(mount_versioned(FastAPI(), self.web, self.archive), prefix)
        bare = FastAPI()
        mount_legacy(bare, self.web, self.archive)
        self.assertTrue(any(getattr(route, "path", None) == "/static" for route in bare.routes))
        self.assertTrue(any(getattr(route, "path", None) == "/archive-static" for route in bare.routes))

    def test_static_prefix_matches_fixed_golden_digest(self) -> None:
        work = _workspace(self)
        web = work / "web"
        archive = work / "arc"
        _write(web / "z.css", b"body{}")
        _write(web / "a" / "nested.txt", b"alpha\n")
        _write(web / "b.bin", b"\x00\x01\x02\xff")
        _write(archive / "y.woff2", b"font-bytes")
        _write(archive / "x" / "viewer.js", b"console.log(1);")
        # Independent fixed digest: SHA-256 over "/static", sorted POSIX
        # relative paths + raw file digests for web, then "/archive-static"
        # and the archive files; truncated to the first 16 hex characters.
        expected = "/ui/12470cdd82d2a580"
        self.assertEqual(compute_static_prefix(web, archive), expected)
        self.assertEqual(pod_static.mount(FastAPI(), web, archive), expected)
        self.assertEqual(mount_versioned(FastAPI(), web, archive), expected)

    def test_prefix_changes_with_contents_even_same_size_and_paths(self) -> None:
        original = compute_static_prefix(self.web, self.archive)
        (self.web / "css" / "automata.css").write_bytes(b"body{color:tan}")
        self.assertEqual((self.web / "css" / "automata.css").stat().st_size, len(b"body{color:red}"))
        changed = compute_static_prefix(self.web, self.archive)
        self.assertNotEqual(changed, original)
        _write(self.web / "css" / "extra.css", b"x")
        self.assertNotEqual(compute_static_prefix(self.web, self.archive), changed)
        archive_changed = compute_static_prefix(self.web, self.archive)
        (self.archive / "viewer.js").write_bytes(b"console.log('changed');")
        self.assertNotEqual(compute_static_prefix(self.web, self.archive), archive_changed)

    def test_media_preservation_dynamic_no_store_and_static_rules(self) -> None:
        for path in ("/media/image/x", "/program-art/a/b", "/decks/portrait/1.png", "/decks/icon/kind/1.png", "/patcher/calendar/art"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assert_security_headers(response, cache="private, max-age=86400")
        # Media response with no private route header falls through to no-store.
        self.assertEqual(self.client.get("/media/movie/x").headers["cache-control"], "no-store")
        # POST to a media path is never cached.
        self.assertEqual(self.client.post("/media/image/x").headers["cache-control"], "no-store")
        for path in ("/page", "/redirect", "/missing", "/media/movie/missing"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assert_security_headers(response)
        prefix = self.factory.static_prefix
        versioned = prefix + "/static/css/automata.css"
        self.assertEqual(self.client.get(versioned).headers["cache-control"], "private, max-age=31536000, immutable")
        self.assertEqual(self.client.get(versioned).headers["content-security-policy"], PODS_CSP)
        self.assertEqual(self.client.get(versioned + "missing").headers["cache-control"], "no-store")
        legacy = self.client.get("/static/css/automata.css")
        self.assertEqual(legacy.headers["cache-control"], "private, no-cache")
        self.assertEqual(legacy.headers["content-security-policy"], PODS_CSP)
        woff2 = self.client.get(prefix + "/static/fonts/test.woff2")
        self.assertEqual(woff2.headers["content-type"], "font/woff2")
        self.assertEqual(woff2.headers["cache-control"], "private, max-age=31536000, immutable")
        archive_js = self.client.get(prefix + "/archive-static/viewer.js")
        self.assertEqual(archive_js.headers["cache-control"], "private, max-age=31536000, immutable")
        self.assertEqual(archive_js.headers["content-type"], "text/javascript; charset=utf-8")

    def test_custom_cache_config_and_versioned_only_static(self) -> None:
        text = FakeText()
        cache = CacheConfig(
            media_prefixes=("/custom-media/",),
            media_exact_paths=(),
            versioned_cache_control="private, max-age=60",
            legacy_cache_control="private, no-cache, custom",
            no_store="no-store",
            woff2_content_type="font/woff2",
        )
        factory = AppFactory(
            AppConfig(
                name="Custom Cache",
                auth=_local_auth(),
                security=SecurityConfig(csp=PODS_CSP),
                errors=ErrorConfig(t=text),
                cache=cache,
                static=StaticConfig(web_root=self.web, archive_root=None, mount_legacy=False),
            )
        )

        def custom_media() -> Response:
            return Response("x", media_type="image/png", headers={"Cache-Control": "private, max-age=30"})

        def default_media() -> Response:
            return Response("x", media_type="image/png", headers={"Cache-Control": "private, max-age=30"})

        factory.app.add_api_route("/custom-media/x", custom_media, methods=["GET"])
        factory.app.add_api_route("/media/x", default_media, methods=["GET"])
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        self.assertEqual(client.get("/custom-media/x").headers["cache-control"], "private, max-age=30")
        self.assertEqual(client.get("/media/x").headers["cache-control"], "no-store")
        self.assertEqual(
            client.get(factory.static_prefix + "/static/css/automata.css").headers["cache-control"],
            "private, max-age=60",
        )
        self.assertEqual(client.get("/static/css/automata.css").status_code, 404)
        self.assertEqual(client.get("/static/css/automata.css").headers["cache-control"], "no-store")

    def test_apply_cache_headers_status_and_legacy_wrappers(self) -> None:
        from starlette.requests import Request as StarletteRequest

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/static/x.woff2",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("test", 80),
            "client": ("test", 1),
            "root_path": "",
            "app": FastAPI(),
        }
        request = StarletteRequest(scope)
        response = Response("x", status_code=304)
        apply_cache_headers(request, response, static_prefix="/ui/abc")
        self.assertEqual(response.headers["cache-control"], "private, no-cache")
        self.assertNotIn("content-type", response.headers)
        ok = Response("x", status_code=200)
        apply_cache_headers(request, ok, static_prefix="/ui/abc")
        self.assertEqual(ok.headers["content-type"], "font/woff2")
        cached = Response("x", status_code=200, headers={"Cache-Control": "private, max-age=86400"})
        media_request = StarletteRequest({**scope, "path": "/patcher/calendar/art"})
        apply_cache_headers(media_request, cached, static_prefix="/ui/abc")
        self.assertEqual(cached.headers["cache-control"], "private, max-age=86400")


class GuardTests(HTTPTestCase):
    def make_harness(
        self,
        *,
        live: bool = True,
        served: bool = False,
        safe: set[str] | None = None,
        closes: set[str] | None = None,
        close_error: str = "",
        pause_error: str = "",
        resume_error: str = "",
        logger: logging.Logger | None = None,
    ) -> tuple[AppFactory, TestClient, FakeControl, FakeText, dict[str, object], set[str]]:
        text = FakeText()
        control = FakeControl()
        control.live_flag = live
        control.close_error = close_error
        control.pause_error = pause_error
        control.resume_error = resume_error
        safe_paths = {"/api/safe"} if safe is None else safe
        closes_paths = {"/api/close"} if closes is None else closes
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=lambda: safe_paths,
            closes_paths=lambda: closes_paths,
            logger=logging.getLogger("test.bunker_http.guard") if logger is None else logger,
        )
        auth = _served_auth(("studio.tail1234.ts.net",)) if served else _local_auth()
        fixture = _app_fixture(
            self,
            auth=auth,
            text=text,
            catch_unhandled=True,
            guard=guard,
        )
        factory = fixture.factory
        app = factory.app
        mode: dict[str, object] = {"kind": "ok"}

        def read() -> JSONResponse:
            control.handler_calls.append("read")
            return JSONResponse({"ok": True})

        def safe_handler() -> JSONResponse:
            control.handler_calls.append("safe")
            return JSONResponse({"ok": True})

        def close_route(request: Request) -> JSONResponse:
            control.handler_calls.append("close")
            state = request_state(request)
            return JSONResponse(
                {
                    "next": guard.next_step(),
                    "state_next": state.next_step(),
                    "restart_state": state.restart_devices,
                    "legacy_restart": request.state.restart_devices,
                }
            )

        def action() -> Response:
            control.handler_calls.append("action")
            kind = mode["kind"]
            if kind == "raise":
                message = "boom"
                raise RuntimeError(message)
            if kind == "unchanged":
                return JSONResponse({"ok": True}, headers={"X-Bunker-Unchanged": "1"})
            if kind == "keep":
                return JSONResponse({"ok": True}, headers={"x-bunker-keep-playing": "1"})
            if kind == "error400":
                return JSONResponse({"ok": False}, status_code=400)
            if kind == "http400":
                raise HTTPException(400, "bad change")
            if kind == "redirect_error":
                return RedirectResponse("/x?error=nope", status_code=303)
            if kind == "redirect_message":
                return RedirectResponse("/x?message=done", status_code=303)
            return JSONResponse({"ok": True})

        def next_route() -> JSONResponse:
            return JSONResponse({"next": guard.next_step()})

        app.add_api_route("/api/read", read, methods=["GET", "HEAD"])
        app.add_api_route("/api/served", _state_route, methods=["GET"])
        app.add_api_route("/api/safe", safe_handler, methods=["POST"])
        app.add_api_route("/api/close", close_route, methods=["POST"])
        app.add_api_route("/api/action", action, methods=["POST"])
        app.add_api_route("/api/next", next_route, methods=["GET"])
        if served:
            client = _client(app, base_url=SERVED_ORIGIN)
        else:
            client = _client(app, base_url=LOCAL_ORIGIN, cookie=("lunar_tools", "test-session-token"))
        return factory, client, control, text, mode, safe_paths

    def origin(self, served: bool = False) -> dict[str, str]:
        return {"Origin": SERVED_ORIGIN if served else LOCAL_ORIGIN}

    def test_state_route_refreshes_safe_paths_and_bypasses(self) -> None:
        factory, client, control, text, _mode, safe_paths = self.make_harness(live=True)
        state = client.get("/bunker/state")
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json(), {"live": True, "safe": ["/api/safe"]})
        self.assert_security_headers(state)
        self.assertEqual(control.calls, [])
        safe_paths.add("/external-mods/import")
        self.assertEqual(client.get("/bunker/state").json(), {"live": True, "safe": ["/api/safe", "/external-mods/import"]})
        control.live_flag = False
        self.assertEqual(client.get("/bunker/state").json(), {"live": False, "safe": ["/api/safe", "/external-mods/import"]})
        control.live_flag = True
        self.assertEqual(client.get("/api/read").status_code, 200)
        self.assertEqual(client.head("/api/read").status_code, 200)
        self.assertEqual(client.post("/api/safe", headers=self.origin()).status_code, 200)
        self.assertEqual(control.calls, [])
        # Refreshed safe paths are honored immediately.
        safe_paths.add("/api/action")
        self.assertEqual(client.post("/api/action", headers=self.origin()).status_code, 200)
        self.assertEqual(control.calls, [])
        # Not live: every request passes unchanged.
        control.live_flag = False
        safe_paths.discard("/api/action")
        self.assertEqual(client.post("/api/action", headers=self.origin()).status_code, 200)
        self.assertEqual(client.post("/api/close", headers=self.origin()).status_code, 200)
        self.assertEqual(control.calls, [])
        self.assertEqual(text.requested.count("common.invalid_origin"), 0)
        self.assertTrue(factory.app.state.served is False)

    def test_register_safe_paths_after_creation_updates_guard_and_state(self) -> None:
        factory, client, control, _text, _mode, _safe = self.make_harness(live=True)
        self.assertEqual(client.get("/bunker/state").json(), {"live": True, "safe": ["/api/safe"]})
        first = client.post("/api/action", headers=self.origin())
        self.assertEqual(first.status_code, 200)
        self.assertEqual(control.calls, ["pause", "resume"])
        control.reset()
        factory.register_safe_paths("/external-mods/import", "/api/action")
        state = client.get("/bunker/state")
        self.assertEqual(state.json(), {"live": True, "safe": ["/api/action", "/api/safe", "/external-mods/import"]})
        self.assert_security_headers(state)
        response = client.post("/api/action", headers=self.origin())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(control.calls, [])
        self.assertEqual(control.handler_calls, ["action"])
        self.assert_security_headers(response)

    def test_app_state_served_is_dynamic_for_guard_and_request_state(self) -> None:
        factory, client, control, text, _mode, _safe = self.make_harness(live=True)
        self.assertFalse(factory.app.state.served)
        initial = client.get("/api/served")
        self.assertEqual(initial.status_code, 200)
        self.assertFalse(initial.json()["served"])
        self.assertFalse(initial.json()["legacy_served"])
        self.assertFalse(initial.json()["app_served"])
        factory.app.state.served = True
        toggled = client.get("/api/served")
        self.assertEqual(toggled.status_code, 200)
        self.assertTrue(toggled.json()["served"])
        self.assertTrue(toggled.json()["legacy_served"])
        self.assertTrue(toggled.json()["app_served"])
        self.assert_rejected(_client(factory.app).get("/api/served"), "private session required")
        control.reset()
        served_close = client.post("/api/close", headers=self.origin())
        self.assertEqual(served_close.status_code, 200)
        self.assertEqual(served_close.json()["next"], text.texts["pods.runtime.restart_devices"])
        self.assertTrue(served_close.json()["restart_state"])
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertNotIn("close", control.calls)
        self.assertEqual(control.handler_calls, ["close"])
        self.assert_security_headers(served_close)
        factory.app.state.served = False
        control.reset()
        local_state = client.get("/api/served")
        self.assertEqual(local_state.status_code, 200)
        self.assertFalse(local_state.json()["served"])
        self.assertFalse(local_state.json()["legacy_served"])
        self.assertFalse(local_state.json()["app_served"])
        local_close = client.post("/api/close", headers=self.origin())
        self.assertEqual(local_close.status_code, 200)
        self.assertEqual(local_close.json()["next"], text.texts["pods.runtime.title_screen"])
        self.assertFalse(local_close.json()["restart_state"])
        self.assertEqual(control.calls, ["close"])
        self.assertEqual(control.handler_calls, ["close"])
        self.assert_security_headers(local_close)

    def test_next_step_restart_context_skips_live_probe(self) -> None:
        live_calls: list[str] = []

        def raising_live() -> bool:
            live_calls.append("live")
            message = "live probe should not run in restart context"
            raise RuntimeError(message)

        guard = GameGuard(texts=GuardTexts(t=FakeText()), control=GameHooks(live_fn=raising_live))
        token = RESTART_DEVICES.set(True)
        try:
            self.assertEqual(guard.next_step(), "restart devices")
            self.assertEqual(live_calls, [])
        finally:
            RESTART_DEVICES.reset(token)
        with self.assertRaises(RuntimeError):
            guard.next_step()
        self.assertEqual(live_calls, ["live"])

    def test_served_closes_next_step_does_not_reprobe_live(self) -> None:
        text = FakeText()
        live_calls: list[str] = []

        def live_once() -> bool:
            live_calls.append("live")
            if len(live_calls) > 1:
                message = "live was probed more than once"
                raise RuntimeError(message)
            return True

        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=GameHooks(live_fn=live_once),
            closes_paths=lambda: {"/api/close"},
        )
        fixture = _app_fixture(
            self,
            auth=_served_auth(("studio.tail1234.ts.net",)),
            text=text,
            guard=guard,
            catch_unhandled=True,
        )

        def close_route(request: Request) -> JSONResponse:
            state = request_state(request)
            return JSONResponse({"next": state.next_step(), "guard_next": guard.next_step()})

        fixture.factory.app.add_api_route("/api/close", close_route, methods=["POST"])
        client = _client(fixture.factory.app, base_url=SERVED_ORIGIN)
        response = client.post("/api/close", headers=self.origin(served=True))
        self.assertEqual(response.status_code, 200)
        restart_text = text.texts["pods.runtime.restart_devices"]
        self.assertEqual(response.json(), {"next": restart_text, "guard_next": restart_text})
        self.assertEqual(live_calls, ["live"])
        self.assert_security_headers(response)

    def test_local_closes_calls_close_only(self) -> None:
        _factory, client, control, text, _mode, _safe = self.make_harness(live=True)
        response = client.post("/api/close", headers=self.origin())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["next"], text.texts["pods.runtime.title_screen"])
        self.assertEqual(response.json()["state_next"], text.texts["pods.runtime.title_screen"])
        self.assertFalse(response.json()["restart_state"])
        self.assertEqual(control.calls, ["close"])
        self.assertEqual(control.resume_titles, [])
        self.assertEqual(control.handler_calls, ["close"])
        self.assert_security_headers(response)

        _factory, client, control, _text, _mode, _safe = self.make_harness(live=True, close_error="closed failed")
        failed = client.post("/api/close", headers=self.origin())
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed.json(), {"ok": False, "error": "closed failed"})
        self.assertEqual(control.calls, ["close"])
        self.assertEqual(control.handler_calls, [])
        self.assert_security_headers(failed)

    def test_pause_error_resume_error_and_logging(self) -> None:
        _factory, client, control, _text, _mode, _safe = self.make_harness(live=True, pause_error="pause failed")
        failed = client.post("/api/action", headers=self.origin())
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed.json(), {"ok": False, "error": "pause failed"})
        self.assertEqual(control.calls, ["pause"])
        self.assertEqual(control.handler_calls, [])
        self.assert_security_headers(failed)

        _factory, client, control, _text, _mode, _safe = self.make_harness(live=True, resume_error="resume failed")
        with self.assertLogs("test.bunker_http.guard", level="WARNING") as logs:
            response = client.post("/api/action", headers=self.origin())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.resume_titles, [True])
        self.assertTrue(any("The server did not start again beside the game: resume failed" in line for line in logs.output))
        self.assert_security_headers(response)

    def test_ordinary_mutation_resume_title_decisions(self) -> None:
        cases: tuple[tuple[str, bool, int], ...] = (
            ("ok", True, 200),
            ("unchanged", False, 200),
            ("keep", False, 200),
            ("error400", False, 400),
            ("http400", False, 400),
            ("redirect_error", False, 303),
            ("redirect_message", True, 303),
        )
        for kind, title, status_code in cases:
            with self.subTest(kind=kind):
                _factory, client, control, _text, mode, _safe = self.make_harness(live=True)
                mode["kind"] = kind
                response = client.post("/api/action", headers=self.origin())
                self.assertEqual(response.status_code, status_code)
                self.assertEqual(control.calls, ["pause", "resume"])
                self.assertEqual(control.resume_titles, [title])
                self.assertEqual(control.handler_calls, ["action"])
                self.assert_security_headers(response)
                if kind == "http400":
                    self.assertEqual(response.json(), {"detail": "bad change"})

    def test_handler_exception_resumes_true_and_returns_pods_envelope(self) -> None:
        _factory, client, control, _text, mode, _safe = self.make_harness(live=True)
        mode["kind"] = "raise"
        response = client.post("/api/action", headers=self.origin())
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"ok": False, "error": "boom"})
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.resume_titles, [True])
        self.assertEqual(control.handler_calls, ["action"])
        # The Pods catch-all 500 envelope is returned outside response headers.
        self.assert_no_security_headers(response)

    def test_served_closes_restart_context_and_next_step_localization(self) -> None:
        _factory, client, control, text, _mode, _safe = self.make_harness(live=True, served=True)
        response = client.post("/api/close", headers=self.origin(served=True))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["next"], text.texts["pods.runtime.restart_devices"])
        self.assertEqual(response.json()["state_next"], text.texts["pods.runtime.restart_devices"])
        self.assertTrue(response.json()["restart_state"])
        self.assertTrue(response.json()["legacy_restart"])
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.resume_titles, [True])
        self.assertNotIn("close", control.calls)
        self.assertEqual(control.handler_calls, ["close"])
        self.assert_security_headers(response)
        # The ContextVar does not leak to the next request; live/non-live select localized text.
        self.assertEqual(client.get("/api/next").json()["next"], text.texts["pods.runtime.title_screen"])
        text.texts["pods.runtime.title_screen"] = "localized title"
        self.assertEqual(client.get("/api/next").json()["next"], "localized title")
        control.live_flag = False
        text.texts["pods.runtime.deploy"] = "localized deploy"
        self.assertEqual(client.get("/api/next").json()["next"], "localized deploy")
        self.assertIn("pods.runtime.restart_devices", text.requested)
        self.assertIn("pods.runtime.title_screen", text.requested)
        self.assertIn("pods.runtime.deploy", text.requested)

    def test_changed_game_and_hooks_helpers(self) -> None:
        self.assertTrue(changed_game(Response(status_code=200)))
        self.assertTrue(changed_game(Response(status_code=200, headers={"x-bunker-unchanged": ""})))
        self.assertFalse(changed_game(Response(status_code=200, headers={"X-Bunker-Unchanged": "1"})))
        self.assertFalse(changed_game(Response(status_code=200, headers={"x-bunker-keep-playing": "1"})))
        self.assertFalse(changed_game(Response(status_code=400)))
        self.assertFalse(changed_game(Response(status_code=500)))
        self.assertFalse(changed_game(RedirectResponse("/x?error=nope", status_code=303)))
        self.assertTrue(changed_game(RedirectResponse("/x?message=done", status_code=303)))
        self.assertTrue(changed_game(RedirectResponse("/x", status_code=302)))
        hooks = GameHooks()
        self.assertFalse(hooks.live())
        self.assertEqual((hooks.close(), hooks.pause(), hooks.resume(True)), ("", "", ""))
        guard = GameGuard(texts=GuardTexts(t=FakeText()))
        self.assertEqual(guard.next_step(), "deploy")

    def test_install_guard_helper_registers_state_and_middleware(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=lambda: {"/api/safe"},
            closes_paths=lambda: set(),
        )
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        app.add_api_route("/api/action", _ok_route, methods=["POST"])
        app.add_api_route("/api/safe", _ok_route, methods=["POST"])
        install_guard(app, guard)
        client = TestClient(app)
        self.assertEqual(client.get("/bunker/state").json(), {"live": True, "safe": ["/api/safe"]})
        response = client.post("/api/action")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(control.calls, ["pause", "resume"])
        control.reset()
        self.assertEqual(client.post("/api/safe").status_code, 200)
        self.assertEqual(control.calls, [])


class ErrorAndStateTests(HTTPTestCase):
    def build_app(self, *, catch_unhandled: bool, mirror_legacy: bool = True) -> AppFactory:
        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            catch_unhandled=catch_unhandled,
            visual=lambda request: request.cookies.get("lunar_design", "new") == "new",
            mirror_legacy=mirror_legacy,
        )
        factory = fixture.factory
        app = factory.app

        def boom() -> JSONResponse:
            message = "boom"
            raise RuntimeError(message)

        def teapot() -> JSONResponse:
            raise HTTPException(418, "teapot")

        def count_route(count: int) -> JSONResponse:
            return JSONResponse({"count": count})

        def state_view(request: Request) -> JSONResponse:
            state = request_state(request)
            return JSONResponse(
                {
                    "prefix": state.static_prefix,
                    "visual": state.visual,
                    "has_legacy": hasattr(request.state, "static_prefix"),
                }
            )

        app.add_api_route("/err/raise", boom, methods=["GET"])
        app.add_api_route("/err/http", teapot, methods=["GET"])
        app.add_api_route("/err/count/{count}", count_route, methods=["GET"])
        app.add_api_route("/state/view", state_view, methods=["GET"])
        return factory

    def test_catch_unhandled_true_envelope_and_headers(self) -> None:
        factory = self.build_app(catch_unhandled=True)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        response = client.get("/err/raise")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"ok": False, "error": "boom"})
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assert_no_security_headers(response)
        # Handled FastAPI errors still keep detail shapes and normal headers.
        self.assert_detail_response(client.get("/err/http"), 418, "teapot")
        invalid = client.get("/err/count/abc")
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("detail", invalid.json())
        self.assert_security_headers(invalid)
        self.assert_detail_response(client.get("/missing"), 404, "Not Found")
        method = client.get("/err/http", headers={})
        self.assertEqual(method.status_code, 418)
        self.assert_detail_response(client.post("/err/http"), 405, "Method Not Allowed")

    def test_catch_unhandled_false_lets_exceptions_propagate(self) -> None:
        factory = self.build_app(catch_unhandled=False)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        with self.assertRaises(RuntimeError):
            client.get("/err/raise")
        self.assert_detail_response(client.get("/err/http"), 418, "teapot")
        self.assert_detail_response(client.get("/missing"), 404, "Not Found")

    def test_typed_request_state_and_legacy_mirror_switch(self) -> None:
        factory = self.build_app(catch_unhandled=True)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        body = client.get("/state/view").json()
        self.assertEqual(body["prefix"], factory.static_prefix)
        self.assertTrue(body["visual"])
        self.assertTrue(body["has_legacy"])
        classic_client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        classic_client.cookies.set("lunar_design", "classic")
        classic = classic_client.get("/state/view").json()
        self.assertFalse(classic["visual"])
        no_mirror = self.build_app(catch_unhandled=True, mirror_legacy=False)
        no_mirror_client = _client(no_mirror.app, cookie=("lunar_tools", "test-session-token"))
        self.assertFalse(no_mirror_client.get("/state/view").json()["has_legacy"])
        with self.assertRaises(RuntimeError):
            RequestState().next_step()

    def test_mark_restart_devices_honors_mirror_legacy_disabled(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            closes_paths=lambda: {"/api/close"},
        )
        fixture = _app_fixture(
            self,
            auth=_served_auth(("studio.tail1234.ts.net",)),
            text=text,
            guard=guard,
            mirror_legacy=False,
        )

        def close_route(request: Request) -> JSONResponse:
            state = request_state(request)
            return JSONResponse(
                {
                    "restart_state": state.restart_devices,
                    "legacy_restart": hasattr(request.state, "restart_devices"),
                    "legacy_served": hasattr(request.state, "served"),
                }
            )

        fixture.factory.app.add_api_route("/api/close", close_route, methods=["POST"])
        client = _client(fixture.factory.app, base_url=SERVED_ORIGIN)
        response = client.post("/api/close", headers={"Origin": SERVED_ORIGIN})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"restart_state": True, "legacy_restart": False, "legacy_served": False})
        self.assert_security_headers(response)


class InnerMiddlewareTests(HTTPTestCase):
    def test_inner_middleware_auth_paths_static_and_configured_order(self) -> None:
        events: list[str] = []
        records: list[tuple[str, bool, str]] = []

        async def observe(request: Request, call_next: RequestResponseEndpoint) -> Response:
            events.append("inner1:before")
            state = request_state(request)
            records.append((request.url.path, is_static(request), state.static_prefix))
            response = await call_next(request)
            events.append("inner1:after")
            return response

        async def tail(request: Request, call_next: RequestResponseEndpoint) -> Response:
            events.append("inner2")
            return await call_next(request)

        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            inner_middleware=(middleware_from_dispatch(observe), middleware_from_dispatch(tail)),
        )
        app = fixture.factory.app

        def ok() -> JSONResponse:
            events.append("route")
            return JSONResponse({"ok": True})

        app.add_api_route("/api/ok", ok, methods=["GET"])
        anonymous = _client(app)
        self.assert_rejected(anonymous.get("/api/ok"), "private session required")
        self.assertEqual(events, [])
        self.assertEqual(records, [])
        client = _client(app, cookie=("lunar_tools", "test-session-token"))
        valid = client.get("/api/ok")
        self.assertEqual(valid.status_code, 200)
        self.assert_security_headers(valid)
        self.assertEqual(events, ["inner1:before", "inner2", "route", "inner1:after"])
        self.assertEqual(records, [("/api/ok", False, fixture.factory.static_prefix)])
        events.clear()
        records.clear()
        prefix = fixture.factory.static_prefix
        for path, static_expected in (
            ("/static/css/automata.css", True),
            (prefix + "/static/css/automata.css", True),
            ("/api/ok", False),
        ):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(records[-1][0], path)
                self.assertEqual(records[-1][1], static_expected)
                self.assertEqual(records[-1][2], prefix)
                self.assertEqual(events[:2], ["inner1:before", "inner2"])
        self.assertEqual(len(records), 3)

    def test_early_inner_response_gets_headers_and_bypasses_guard(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=lambda: set(),
            closes_paths=lambda: set(),
        )

        async def early(request: Request, call_next: RequestResponseEndpoint) -> Response:
            if request.url.path == "/api/action":
                return RedirectResponse("/early", status_code=303)
            return await call_next(request)

        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            text=text,
            guard=guard,
            catch_unhandled=True,
            inner_middleware=(middleware_from_dispatch(early),),
        )
        app = fixture.factory.app

        def action() -> JSONResponse:
            control.handler_calls.append("action")
            return JSONResponse({"ok": True})

        def passing() -> JSONResponse:
            control.handler_calls.append("pass")
            return JSONResponse({"ok": True})

        app.add_api_route("/api/action", action, methods=["POST"])
        app.add_api_route("/api/pass", passing, methods=["POST"])
        client = _client(app, cookie=("lunar_tools", "test-session-token"))
        early_response = client.post("/api/action", headers={"Origin": LOCAL_ORIGIN})
        self.assertEqual(early_response.status_code, 303)
        self.assertEqual(early_response.headers["location"], "/early")
        self.assert_security_headers(early_response)
        self.assertEqual(control.calls, [])
        self.assertEqual(control.handler_calls, [])
        passed = client.post("/api/pass", headers={"Origin": LOCAL_ORIGIN})
        self.assertEqual(passed.status_code, 200)
        self.assert_security_headers(passed)
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.handler_calls, ["pass"])

    def test_dispatch_replays_request_body_and_keeps_response_changes_and_streaming(self) -> None:
        async def hook(request: Request, call_next: RequestResponseEndpoint) -> Response:
            request.scope["seen_body"] = await request.body()
            response = await call_next(request)
            response.headers["x-mutated"] = "1"
            return response

        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            inner_middleware=(middleware_from_dispatch(hook),),
        )
        app = fixture.factory.app

        async def chunks() -> AsyncIterator[bytes]:
            yield b"one"
            yield b"two"

        @app.post("/api/echo")
        async def echo(request: Request) -> Response:
            seen = request.scope.get("seen_body", b"")
            return Response(seen + b"|" + await request.body(), media_type="text/plain")

        @app.get("/api/stream")
        def stream() -> Response:
            return StreamingResponse(chunks(), media_type="text/plain")

        client = _client(app, cookie=("lunar_tools", FIXED_SESSION))
        echoed = client.post("/api/echo", content=b"payload")
        self.assertEqual(echoed.status_code, 200)
        self.assertEqual(echoed.content, b"payload|payload")
        self.assertEqual(echoed.headers["x-mutated"], "1")
        self.assert_security_headers(echoed)
        streamed = client.get("/api/stream")
        self.assertEqual(streamed.status_code, 200)
        self.assertEqual(streamed.content, b"onetwo")
        self.assertEqual(streamed.headers["x-mutated"], "1")
        self.assert_security_headers(streamed)

    def test_inner_exception_matches_error_wrapper_configuration(self) -> None:
        handler_calls: list[str] = []

        async def boom(request: Request, call_next: RequestResponseEndpoint) -> Response:
            if request.url.path == "/api/boom":
                message = "inner boom"
                raise RuntimeError(message)
            return await call_next(request)

        def route() -> JSONResponse:
            handler_calls.append("boom")
            return JSONResponse({"ok": True})

        caught = _app_fixture(
            self,
            auth=_local_auth(),
            catch_unhandled=True,
            inner_middleware=(middleware_from_dispatch(boom),),
        )
        caught.factory.app.add_api_route("/api/boom", route, methods=["GET"])
        client = _client(caught.factory.app, cookie=("lunar_tools", "test-session-token"))
        response = client.get("/api/boom")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"ok": False, "error": "inner boom"})
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assert_no_security_headers(response)
        self.assertEqual(handler_calls, [])
        raised = _app_fixture(
            self,
            auth=_local_auth(),
            catch_unhandled=False,
            inner_middleware=(middleware_from_dispatch(boom),),
        )
        raised.factory.app.add_api_route("/api/boom", route, methods=["GET"])
        raised_client = _client(raised.factory.app, cookie=("lunar_tools", "test-session-token"))
        with self.assertRaises(RuntimeError):
            raised_client.get("/api/boom")
        self.assertEqual(handler_calls, [])


class ConditionalGetTests(HTTPTestCase):
    def setUp(self) -> None:
        def eligible(request: Request) -> bool:
            return request.url.path.startswith("/cache/")

        self.install_fixture(
            _app_fixture(
                self,
                auth=_local_auth(),
                inner_middleware=(conditional_get(eligible=eligible),),
            )
        )
        self.body = [b"<h1>first</h1>"]
        app = self.factory.app

        def page() -> Response:
            return Response(self.body[0], media_type="text/html")

        def json_page() -> JSONResponse:
            return JSONResponse({"n": len(self.body[0])})

        def explicit_no_store() -> Response:
            return Response("private", media_type="text/plain", headers={"Cache-Control": "no-store"})

        def media() -> Response:
            return Response("img", media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})

        def redirect() -> RedirectResponse:
            return RedirectResponse("/elsewhere", status_code=303)

        def missing() -> JSONResponse:
            return JSONResponse({"detail": "Not Found"}, status_code=404)

        def mutation() -> JSONResponse:
            return JSONResponse({"ok": True})

        def head_page() -> Response:
            return Response(b"head-body", media_type="text/plain")

        def vary_page() -> Response:
            return Response("vary", media_type="text/plain", headers={"Vary": "Accept-Encoding"})

        async def chunks() -> AsyncIterator[bytes]:
            for part in (b"<p>", b"one</p>", b"<p>two</p>"):
                yield part

        def stream_page() -> StreamingResponse:
            return StreamingResponse(chunks(), media_type="text/html")

        def disposition_page() -> Response:
            return Response(
                b"attachment",
                media_type="application/octet-stream",
                headers={"Content-Disposition": 'attachment; filename="pack.bin"'},
            )

        app.add_api_route("/cache/page", page, methods=["GET"])
        app.add_api_route("/cache/json", json_page, methods=["GET"])
        app.add_api_route("/cache/explicit", explicit_no_store, methods=["GET"])
        app.add_api_route("/cache/media", media, methods=["GET"])
        app.add_api_route("/cache/redirect", redirect, methods=["GET"])
        app.add_api_route("/cache/missing", missing, methods=["GET"])
        app.add_api_route("/cache/mutation", mutation, methods=["POST"])
        app.add_api_route("/cache/head", head_page, methods=["GET", "HEAD"])
        app.add_api_route("/cache/vary", vary_page, methods=["GET"])
        app.add_api_route("/cache/stream", stream_page, methods=["GET"])
        app.add_api_route("/cache/disposition", disposition_page, methods=["GET"])
        self.client = _client(app, cookie=("lunar_tools", "test-session-token"))

    def test_etag_conditional_304_preserves_headers_and_matches_weak_or_listed(self) -> None:
        response = self.client.get("/cache/page")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"<h1>first</h1>")
        self.assertEqual(response.headers["cache-control"], "private, no-cache")
        self.assertEqual(response.headers["vary"], "Cookie")
        self.assertRegex(response.headers["etag"], r'^"[0-9a-f]{64}"$')
        self.assertEqual(response.headers["content-security-policy"], PODS_CSP)
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        etag = response.headers["etag"]
        for header in (etag, "W/" + etag, '"other", ' + etag, "*"):
            with self.subTest(header=header):
                cached = self.client.get("/cache/page", headers={"If-None-Match": header})
                self.assertEqual(cached.status_code, 304)
                self.assertEqual(cached.content, b"")
                self.assertNotIn("content-length", cached.headers)
                self.assertEqual(cached.headers["etag"], etag)
                self.assertEqual(cached.headers["cache-control"], "private, no-cache")
                self.assertEqual(cached.headers["vary"], "Cookie")
                self.assertEqual(cached.headers["content-security-policy"], PODS_CSP)
                self.assertEqual(cached.headers["x-content-type-options"], "nosniff")
        stale = self.client.get("/cache/page", headers={"If-None-Match": '"stale"'})
        self.assertEqual(stale.status_code, 200)
        self.assertEqual(stale.content, b"<h1>first</h1>")
        json_response = self.client.get("/cache/json")
        self.assertEqual(json_response.headers["content-type"], "application/json")
        self.assertEqual(json_response.headers["cache-control"], "private, no-cache")
        self.assertRegex(json_response.headers["etag"], r'^"[0-9a-f]{64}"$')
        self.assertEqual(self.client.get("/cache/json", headers={"If-None-Match": json_response.headers["etag"]}).status_code, 304)
        vary = self.client.get("/cache/vary")
        self.assertEqual(vary.headers["vary"], "Accept-Encoding, Cookie")

    def test_changed_body_changes_etag_and_returns_200(self) -> None:
        first = self.client.get("/cache/page")
        old_etag = first.headers["etag"]
        self.body[0] = b"<h1>second</h1>"
        second = self.client.get("/cache/page", headers={"If-None-Match": old_etag})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.content, b"<h1>second</h1>")
        self.assertNotEqual(second.headers["etag"], old_etag)
        self.assertEqual(self.client.get("/cache/page", headers={"If-None-Match": second.headers["etag"]}).status_code, 304)

    def test_auth_errors_redirects_mutations_and_opt_outs_are_untouched(self) -> None:
        anonymous = _client(self.factory.app)
        rejected = anonymous.get("/cache/page")
        self.assert_rejected(rejected, "private session required")
        for path, status, cache in (
            ("/cache/explicit", 200, "no-store"),
            ("/cache/media", 200, "no-store"),
            ("/cache/redirect", 303, "no-store"),
            ("/cache/missing", 404, "no-store"),
        ):
            with self.subTest(path=path):
                response = self.client.get(path, headers={"If-None-Match": "*"})
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.headers["cache-control"], cache)
                self.assertNotIn("etag", response.headers)
        post = self.client.post("/cache/mutation", headers={"Origin": LOCAL_ORIGIN, "If-None-Match": "*"})
        self.assertEqual(post.status_code, 200)
        self.assertEqual(post.headers["cache-control"], "no-store")
        self.assertNotIn("etag", post.headers)
        self.assertNotIn("etag", self.client.get("/not-eligible").headers)
        self.assertEqual(self.client.get("/not-eligible").headers["cache-control"], "no-store")
        legacy = self.client.get("/static/css/automata.css")
        self.assertEqual(legacy.headers["cache-control"], "private, no-cache")
        self.assertEqual(
            self.client.get("/static/css/automata.css", headers={"If-None-Match": legacy.headers["etag"]}).status_code,
            304,
        )

    def test_head_conditional_and_large_or_htmx_bodies_are_safe(self) -> None:
        head = self.client.head("/cache/head")
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.content, b"")
        self.assertRegex(head.headers["etag"], r'^"[0-9a-f]{64}"$')
        self.assertEqual(head.headers["cache-control"], "private, no-cache")
        cached = self.client.head("/cache/head", headers={"If-None-Match": head.headers["etag"]})
        self.assertEqual(cached.status_code, 304)
        self.assertEqual(cached.content, b"")
        # GET-only routes do not "support" HEAD: Starlette answers 405 and the
        # conditional middleware passes it through without an ETag.
        unsupported = self.client.head("/cache/page", headers={"If-None-Match": "*"})
        self.assertEqual(unsupported.status_code, 405)
        self.assertEqual(unsupported.content, b"")
        self.assertEqual(unsupported.headers["cache-control"], "no-store")
        self.assertNotIn("etag", unsupported.headers)
        htmx = self.client.get("/cache/page", headers={"HX-Request": "true"})
        self.assertEqual(htmx.status_code, 200)
        self.assertEqual(
            self.client.get("/cache/page", headers={"HX-Request": "true", "If-None-Match": htmx.headers["etag"]}).status_code,
            304,
        )
        small = _app_fixture(
            self,
            auth=_local_auth(),
            inner_middleware=(conditional_get(eligible=lambda request: request.url.path.startswith("/cache/small"), max_body_bytes=64),),
        )
        small.factory.app.add_api_route("/cache/small", lambda: Response(b"x" * 65, media_type="text/plain"), methods=["GET"])

        async def large_chunks() -> AsyncIterator[bytes]:
            yield b"a" * 40
            yield b"b" * 40

        def large_stream() -> StreamingResponse:
            return StreamingResponse(large_chunks(), media_type="text/plain")

        small.factory.app.add_api_route("/cache/small-stream", large_stream, methods=["GET"])
        client = _client(small.factory.app, cookie=("lunar_tools", "test-session-token"))
        too_large = client.get("/cache/small")
        self.assertEqual(too_large.status_code, 200)
        self.assertEqual(too_large.content, b"x" * 65)
        self.assertEqual(too_large.headers["cache-control"], "no-store")
        self.assertNotIn("etag", too_large.headers)
        streamed = client.get("/cache/small-stream", headers={"If-None-Match": "*"})
        self.assertEqual(streamed.status_code, 200)
        self.assertEqual(streamed.content, b"a" * 40 + b"b" * 40)
        self.assertEqual(streamed.headers["cache-control"], "no-store")
        self.assertNotIn("etag", streamed.headers)
        with self.assertRaises(ValueError):
            conditional_get(eligible=lambda _request: True, max_body_bytes=0)

    def test_buffered_stream_consolidates_chunks_and_content_disposition_passes_through(self) -> None:
        streamed = self.client.get("/cache/stream")
        self.assertEqual(streamed.status_code, 200)
        self.assertEqual(streamed.content, b"<p>one</p><p>two</p>")
        self.assertEqual(streamed.headers["cache-control"], "private, no-cache")
        self.assertRegex(streamed.headers["etag"], r'^"[0-9a-f]{64}"$')
        cached = self.client.get("/cache/stream", headers={"If-None-Match": streamed.headers["etag"]})
        self.assertEqual(cached.status_code, 304)
        self.assertEqual(cached.content, b"")
        self.assertEqual(cached.headers["etag"], streamed.headers["etag"])
        download = self.client.get("/cache/disposition", headers={"If-None-Match": "*"})
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, b"attachment")
        self.assertEqual(download.headers["content-disposition"], 'attachment; filename="pack.bin"')
        self.assertEqual(download.headers["cache-control"], "no-store")
        self.assertNotIn("etag", download.headers)


class SerializerMiddlewareTests(HTTPTestCase):
    def test_serialize_requests_serializes_and_honors_bypass(self) -> None:
        fixture = _app_fixture(
            self,
            auth=_served_auth(("studio.tail1234.ts.net",)),
            inner_middleware=(serialize_requests(bypass=lambda request: request.url.path == "/api/bypass"),),
        )
        active = 0
        max_active = 0
        started = asyncio.Event()
        release = asyncio.Event()

        async def blocked() -> JSONResponse:
            nonlocal active, max_active
            active += 1
            max_active = max(max_active, active)
            started.set()
            await release.wait()
            active -= 1
            return JSONResponse({"ok": True})

        async def bypass_route() -> JSONResponse:
            return JSONResponse({"bypass": True})

        fixture.factory.app.add_api_route("/api/blocked", blocked, methods=["GET"])
        fixture.factory.app.add_api_route("/api/bypass", bypass_route, methods=["GET"])

        async def exercise() -> None:
            transport = httpx.ASGITransport(app=fixture.factory.app)
            async with httpx.AsyncClient(transport=transport, base_url=SERVED_ORIGIN) as client:
                first = asyncio.create_task(client.get("/api/blocked"))
                await asyncio.wait_for(started.wait(), timeout=1.0)
                second = asyncio.create_task(client.get("/api/blocked"))
                await asyncio.sleep(0.02)
                self.assertEqual(active, 1)
                bypass = await asyncio.wait_for(client.get("/api/bypass"), timeout=1.0)
                self.assertEqual(bypass.status_code, 200)
                self.assertEqual(bypass.json(), {"bypass": True})
                release.set()
                responses = await asyncio.gather(first, second)
                self.assertEqual([response.status_code for response in responses], [200, 200])
                self.assertEqual(max_active, 1)

        asyncio.run(exercise())

    def test_serialize_requests_supports_concurrent_bypass_slots(self) -> None:
        with self.assertRaises(ValueError):
            serialize_requests(bypass_slots=0)
        fixture = _app_fixture(
            self,
            auth=_served_auth(("studio.tail1234.ts.net",)),
            inner_middleware=(
                serialize_requests(
                    bypass=lambda request: request.url.path.startswith("/api/media"),
                    bypass_slots=3,
                ),
            ),
        )
        result = run_serializer_slot_probe(
            fixture.factory.app,
            base_url=SERVED_ORIGIN,
            serial_path="/api/serial",
            media_path="/api/media",
        )
        self.assertEqual(result.active_during, (1, 3))
        self.assertEqual((result.max_serial, result.max_media), (1, 3))


class ReloadMiddlewareTests(HTTPTestCase):
    def test_reload_middleware_skips_reloads_and_handles_errors(self) -> None:
        calls: list[str] = []
        errors: list[str] = []

        def reload_text() -> None:
            calls.append("reload")
            if len(calls) == 2:
                message = "reload failed"
                raise RuntimeError(message)

        def on_error(exc: Exception) -> None:
            errors.append(str(exc))

        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            inner_middleware=(
                reload_middleware(
                    skip=lambda request: request.url.path == "/api/skip",
                    reload=reload_text,
                    on_error=on_error,
                ),
            ),
        )
        app = fixture.factory.app
        app.add_api_route("/api/page", _ping_route, methods=["GET"])
        app.add_api_route("/api/skip", _ping_route, methods=["GET"])
        client = _client(app, cookie=("lunar_tools", "test-session-token"))
        self.assertEqual(client.get("/api/skip").status_code, 200)
        self.assertEqual(calls, [])
        self.assertEqual(client.get("/api/page").status_code, 200)
        self.assertEqual(calls, ["reload"])
        failed = client.get("/api/page")
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(calls, ["reload", "reload"])
        self.assertEqual(errors, ["reload failed"])

        quiet_calls: list[str] = []

        def failing_reload() -> None:
            quiet_calls.append("reload")
            message = "quiet failure"
            raise RuntimeError(message)

        quiet_fixture = _app_fixture(
            self,
            auth=_local_auth(),
            inner_middleware=(reload_middleware(skip=lambda _request: False, reload=failing_reload),),
        )
        quiet_fixture.factory.app.add_api_route("/api/page", _ping_route, methods=["GET"])
        quiet_client = _client(quiet_fixture.factory.app, cookie=("lunar_tools", "test-session-token"))
        self.assertEqual(quiet_client.get("/api/page").status_code, 200)
        self.assertEqual(quiet_calls, ["reload"])


class LegacyAdapterTests(HTTPTestCase):
    def test_legacy_router_is_surrounded_by_core_auth_headers_guard_and_errors(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        safe_paths = {"/legacy/safe"}
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=lambda: safe_paths,
            closes_paths=lambda: set(),
        )
        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            text=text,
            catch_unhandled=True,
            guard=guard,
        )
        factory = fixture.factory

        def install_callback(app: FastAPI) -> None:
            app.state.legacy_flag = "from-install"

        factory.install(install_callback)

        router = APIRouter()

        def legacy_state(request: Request) -> JSONResponse:
            state = request_state(request)
            return JSONResponse(
                {
                    "prefix": state.static_prefix,
                    "visual": state.visual,
                    "served": state.served,
                    "legacy_prefix": request.state.static_prefix,
                    "legacy_visual": request.state.visual,
                    "legacy_served": request.state.served,
                    "app_prefix": request.app.state.static_prefix,
                    "app_served": request.app.state.served,
                    "legacy_flag": request.app.state.legacy_flag,
                }
            )

        def legacy_action() -> JSONResponse:
            control.handler_calls.append("action")
            return JSONResponse({"ok": True})

        def legacy_safe() -> JSONResponse:
            control.handler_calls.append("safe")
            return JSONResponse({"ok": True})

        def legacy_raise() -> JSONResponse:
            control.handler_calls.append("raise")
            message = "legacy boom"
            raise RuntimeError(message)

        def legacy_bad() -> JSONResponse:
            control.handler_calls.append("bad")
            raise HTTPException(400, "bad legacy")

        router.add_api_route("/legacy/state", legacy_state, methods=["GET"])
        router.add_api_route("/legacy/action", legacy_action, methods=["POST"])
        router.add_api_route("/legacy/safe", legacy_safe, methods=["POST"])
        router.add_api_route("/legacy/raise", legacy_raise, methods=["POST"])
        router.add_api_route("/legacy/bad", legacy_bad, methods=["POST"])
        factory.include_router(router)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))

        # Auth surrounds legacy routes.
        self.assert_rejected(_client(factory.app).get("/legacy/state"), "private session required")
        self.assert_rejected(client.get("/legacy/state", headers={"host": "evil.example"}), "private session required")
        state = client.get("/legacy/state")
        self.assertEqual(state.status_code, 200)
        body = state.json()
        self.assertEqual(body["prefix"], factory.static_prefix)
        self.assertEqual(body["legacy_prefix"], factory.static_prefix)
        self.assertEqual(body["app_prefix"], factory.static_prefix)
        self.assertTrue(body["visual"] and body["legacy_visual"])
        self.assertFalse(body["served"] or body["legacy_served"] or body["app_served"])
        self.assertEqual(body["legacy_flag"], "from-install")
        self.assert_security_headers(state)
        # GET bypasses Origin; POST enforces it.
        self.assertEqual(client.get("/legacy/state", headers={"Origin": "http://evil.example"}).status_code, 200)
        self.assert_rejected(client.post("/legacy/action", headers={"Origin": "http://evil.example"}), "invalid origin")
        self.assertEqual(control.calls, [])

        action = client.post("/legacy/action", headers={"Origin": LOCAL_ORIGIN})
        self.assertEqual(action.status_code, 200)
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.resume_titles, [True])
        self.assertEqual(control.handler_calls, ["action"])
        self.assert_security_headers(action)
        control.reset()

        # Safe path bypasses the guard.
        safe = client.post("/legacy/safe", headers={"Origin": LOCAL_ORIGIN})
        self.assertEqual(safe.status_code, 200)
        self.assertEqual(control.calls, [])
        self.assertEqual(control.handler_calls, ["safe"])
        self.assert_security_headers(safe)
        control.reset()

        # Unhandled legacy exception: resume True, Pods envelope, no post headers.
        raised = client.post("/legacy/raise", headers={"Origin": LOCAL_ORIGIN})
        self.assertEqual(raised.status_code, 500)
        self.assertEqual(raised.json(), {"ok": False, "error": "legacy boom"})
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.resume_titles, [True])
        self.assert_no_security_headers(raised)
        control.reset()

        # Handled HTTPException keeps FastAPI detail shape and normal headers.
        bad = client.post("/legacy/bad", headers={"Origin": LOCAL_ORIGIN})
        self.assertEqual(control.calls, ["pause", "resume"])
        self.assertEqual(control.resume_titles, [False])
        self.assert_detail_response(bad, 400, "bad legacy")

    def test_adopt_legacy_app_routes_handlers_state_and_prepend(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth())
        factory = fixture.factory

        class LegacyProblemError(Exception):
            pass

        legacy = FastAPI()

        def handle_problem(_request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse({"handled": str(exc)}, status_code=418)

        legacy.add_exception_handler(LegacyProblemError, handle_problem)
        legacy.state.legacy_custom = "state-value"

        def legacy_custom() -> JSONResponse:
            message = "problem"
            raise LegacyProblemError(message)

        def legacy_state(request: Request) -> JSONResponse:
            custom: object = getattr(request.app.state, "legacy_custom", None)
            setter: object = getattr(request.app.state, "via_setter", None)
            return JSONResponse({"value": custom, "setter": setter})

        legacy.add_api_route("/adopted/custom", legacy_custom, methods=["GET"])
        legacy.add_api_route("/adopted/state", legacy_state, methods=["GET"])

        def plain() -> JSONResponse:
            return JSONResponse({"ok": True})

        legacy.add_api_route("/adopted/plain", plain, methods=["GET"])
        factory.adopt_legacy_app(legacy, state_fields=("legacy_custom",))
        factory.set_state("via_setter", "set-value")

        def direct() -> JSONResponse:
            return JSONResponse({"which": "direct"})

        def installed(app: FastAPI) -> None:
            app.state.installed_flag = "yes"
            app.add_api_route("/adopted/installed", _ping_route, methods=["GET"])

        factory.add_api_route("/adopted/direct", direct, methods=["GET"])
        factory.install(installed)

        override = APIRouter()

        def legacy_override() -> JSONResponse:
            return JSONResponse({"which": "legacy"})

        override.add_api_route("/adopted/direct", legacy_override, methods=["GET"])
        factory.prepend_router(override)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))

        self.assert_rejected(_client(factory.app).get("/adopted/plain"), "private session required")
        plain_response = client.get("/adopted/plain")
        self.assertEqual(plain_response.status_code, 200)
        self.assertEqual(plain_response.json(), {"ok": True})
        self.assert_security_headers(plain_response)
        handled = client.get("/adopted/custom")
        self.assertEqual(handled.status_code, 418)
        self.assertEqual(handled.json(), {"handled": "problem"})
        self.assert_security_headers(handled)
        adopted_state = client.get("/adopted/state")
        self.assertEqual(adopted_state.status_code, 200)
        self.assertEqual(adopted_state.json(), {"value": "state-value", "setter": "set-value"})
        self.assert_security_headers(adopted_state)
        direct_response = client.get("/adopted/direct")
        self.assertEqual(direct_response.status_code, 200)
        self.assertEqual(direct_response.json(), {"which": "legacy"})
        self.assert_security_headers(direct_response)
        installed_response = client.get("/adopted/installed")
        self.assertEqual(installed_response.status_code, 200)
        self.assert_security_headers(installed_response)
        # Adopting a legacy app skips its built-in docs routes; the core keeps docs disabled.
        for path in ("/docs", "/openapi.json"):
            with self.subTest(path=path):
                self.assert_detail_response(client.get(path), 404, "Not Found")

    def test_adopt_legacy_app_shares_mutable_state_with_closures(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth())
        factory = fixture.factory
        legacy = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        legacy.state.summon_list = "legacy-initial"

        def closure_state() -> JSONResponse:
            value: object = getattr(legacy.state, "summon_list", None)
            return JSONResponse({"summon": value})

        def core_state(request: Request) -> JSONResponse:
            value: object = getattr(request.app.state, "summon_list", None)
            return JSONResponse({"summon": value})

        legacy.add_api_route("/adopted/closure", closure_state, methods=["GET"])
        factory.add_api_route("/adopted/core-state", core_state, methods=["GET"])
        factory.adopt_legacy_app(legacy, state_fields=("summon_list",))
        self.assertIs(legacy.state, factory.app.state)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        initial = client.get("/adopted/closure")
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json(), {"summon": "legacy-initial"})
        self.assert_security_headers(initial)
        core_initial = client.get("/adopted/core-state")
        self.assertEqual(core_initial.json(), {"summon": "legacy-initial"})
        self.assert_security_headers(core_initial)
        factory.set_state("summon_list", "core-updated")
        updated_closure = client.get("/adopted/closure")
        self.assertEqual(updated_closure.status_code, 200)
        self.assertEqual(updated_closure.json(), {"summon": "core-updated"})
        self.assert_security_headers(updated_closure)
        updated_core = client.get("/adopted/core-state")
        self.assertEqual(updated_core.json(), {"summon": "core-updated"})
        self.assert_security_headers(updated_core)

    def test_adopt_legacy_app_skips_mounts_and_custom_docs_by_default(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth())
        factory = fixture.factory
        legacy_static = fixture.work / "legacy-static"
        _write(legacy_static / "css" / "automata.css", b"legacy-css")
        _write(legacy_static / "files" / "hello.txt", b"legacy-file")
        legacy = FastAPI(
            docs_url="/legacy/docs",
            redoc_url="/legacy/redoc",
            openapi_url="/legacy/openapi.json",
            swagger_ui_oauth2_redirect_url="/legacy/oauth2-redirect",
        )
        legacy.mount("/static", StaticFiles(directory=str(legacy_static)), name="legacy-static")
        legacy.mount("/legacy-files", StaticFiles(directory=str(legacy_static)), name="legacy-files")

        def plain() -> JSONResponse:
            return JSONResponse({"ok": True})

        legacy.add_api_route("/adopted/plain", plain, methods=["GET"])
        static_mounts_before = sum(1 for route in factory.app.routes if getattr(route, "path", None) == "/static")
        self.assertEqual(static_mounts_before, 1)
        factory.adopt_legacy_app(legacy)
        static_mounts_after = sum(1 for route in factory.app.routes if getattr(route, "path", None) == "/static")
        self.assertEqual(static_mounts_after, 1)
        self.assertFalse(any(getattr(route, "path", None) == "/legacy-files" for route in factory.app.routes))
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        plain_response = client.get("/adopted/plain")
        self.assertEqual(plain_response.status_code, 200)
        self.assertEqual(plain_response.json(), {"ok": True})
        self.assert_security_headers(plain_response)
        core_css = client.get("/static/css/automata.css")
        self.assertEqual(core_css.status_code, 200)
        self.assertEqual(core_css.content, b"body{color:red}")
        self.assert_detail_response(client.get("/legacy-files/files/hello.txt"), 404, "Not Found")
        for path in ("/legacy/docs", "/legacy/redoc", "/legacy/openapi.json", "/legacy/oauth2-redirect"):
            with self.subTest(path=path):
                self.assert_detail_response(client.get(path), 404, "Not Found")

    def test_adopt_legacy_app_excludes_explicit_paths(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth())
        legacy = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        def keep() -> JSONResponse:
            return JSONResponse({"path": "keep"})

        def drop() -> JSONResponse:
            return JSONResponse({"path": "drop"})

        legacy.add_api_route("/adopted/keep", keep, methods=["GET"])
        legacy.add_api_route("/adopted/drop", drop, methods=["GET"])
        fixture.factory.adopt_legacy_app(legacy, exclude_paths={"/adopted/drop"})
        client = _client(fixture.factory.app, cookie=("lunar_tools", "test-session-token"))
        kept = client.get("/adopted/keep")
        self.assertEqual(kept.status_code, 200)
        self.assertEqual(kept.json(), {"path": "keep"})
        self.assert_security_headers(kept)
        self.assert_detail_response(client.get("/adopted/drop"), 404, "Not Found")

    def test_adopt_legacy_app_include_mounts_and_prepend(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth())
        factory = fixture.factory
        legacy_static = fixture.work / "legacy-static"
        _write(legacy_static / "files" / "hello.txt", b"legacy-file")
        mounted = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        mounted.mount("/legacy-files", StaticFiles(directory=str(legacy_static)), name="legacy-files")
        factory.adopt_legacy_app(mounted, include_mounts=True)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        mounted_response = client.get("/legacy-files/files/hello.txt")
        self.assertEqual(mounted_response.status_code, 200)
        self.assertEqual(mounted_response.content, b"legacy-file")
        self.assert_security_headers(mounted_response)

        fixture2 = _app_fixture(self, auth=_local_auth())

        def direct() -> JSONResponse:
            return JSONResponse({"which": "core"})

        fixture2.factory.add_api_route("/adopted/order", direct, methods=["GET"])
        legacy = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        def legacy_override() -> JSONResponse:
            return JSONResponse({"which": "legacy"})

        legacy.add_api_route("/adopted/order", legacy_override, methods=["GET"])
        fixture2.factory.adopt_legacy_app(legacy, prepend=True)
        client2 = _client(fixture2.factory.app, cookie=("lunar_tools", "test-session-token"))
        ordered = client2.get("/adopted/order")
        self.assertEqual(ordered.status_code, 200)
        self.assertEqual(ordered.json(), {"which": "legacy"})
        self.assert_security_headers(ordered)


if __name__ == "__main__":
    unittest.main()
