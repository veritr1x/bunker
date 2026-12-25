"""Unit tests for the strictly typed shared HTTP core (bunker_http).

Covers auth/Host/Origin admission modes and precedence, CSP/nosniff/cache and
static mounting, the game-live guard matrix, error envelopes, typed request
state, and the legacy-route adapter seam. Uses temporary workspaces only.
"""

from __future__ import annotations

import asyncio
import logging
import re
import socket
import tempfile
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import bunker_http
import bunker_http.app as bunker_app
import bunker_http.auth as bunker_auth
import bunker_http.config as bunker_config
import bunker_http.errors as bunker_errors
import bunker_http.guard as bunker_guard
import bunker_http.headers as bunker_headers
import bunker_http.legacy as bunker_legacy
import bunker_http.middleware as bunker_middleware
import bunker_http.serve as bunker_serve
import bunker_http.state as bunker_state
import bunker_http.static as bunker_static
import bunker_http.types as bunker_types
import httpx
import pod_static
import pytest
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
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from http_testlib import run_serializer_slot_probe
from starlette.requests import Request as StarletteRequest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from bunker_http.config import AuthConfig
    from bunker_http.middleware import InnerMiddlewareFactory
    from httpx import Response as HTTPXResponse
    from starlette.middleware.base import RequestResponseEndpoint

LOCAL_ORIGIN = "http://127.0.0.1:7331"
SERVED_ORIGIN = "http://192.168.1.5:8090"
FIXED_SESSION = "test-session-token"


def _origin(served: bool = False) -> dict[str, str]:
    return {"Origin": SERVED_ORIGIN if served else LOCAL_ORIGIN}


class CleanupHost(Protocol):
    _cleanups: ExitStack


def _workspace(case: CleanupHost) -> Path:
    temp: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory()
    case._cleanups.callback(temp.cleanup)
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
    case: CleanupHost,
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


class HTTPTestBase:
    work: Path
    web: Path
    archive: Path
    text: FakeText
    factory: AppFactory
    _cleanups: ExitStack

    @pytest.fixture(autouse=True)
    def _cleanup_stack(self) -> Iterator[None]:
        self._cleanups = ExitStack()
        yield
        self._cleanups.close()

    def check_rejected(
        self,
        response: HTTPXResponse,
        message: str,
        *,
        headers_present: bool = False,
        csp: str = PODS_CSP,
    ) -> None:
        assert response.status_code == 403
        assert response.json() == {"ok": False, "error": message}
        assert response.headers["content-type"] == "application/json"
        if headers_present:
            assert response.headers["content-security-policy"] == csp
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["cache-control"] == "no-store"
        else:
            self.check_no_security_headers(response)

    def check_security_headers(self, response: HTTPXResponse, csp: str = PODS_CSP, cache: str = "no-store") -> None:
        assert response.headers["content-security-policy"] == csp
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == cache

    def check_no_security_headers(self, response: HTTPXResponse) -> None:
        assert "cache-control" not in response.headers
        assert "content-security-policy" not in response.headers
        assert "x-content-type-options" not in response.headers

    def check_detail_response(
        self,
        response: HTTPXResponse,
        status_code: int,
        detail: str,
        *,
        csp: str = PODS_CSP,
    ) -> None:
        assert response.status_code == status_code
        assert response.json() == {"detail": detail}
        assert response.headers["content-type"] == "application/json"
        self.check_security_headers(response, csp=csp)


class TestPackageExports(HTTPTestBase):
    def test_package_all_is_unique_resolvable_and_expected(self) -> None:
        names = list(bunker_http.__all__)
        assert len(names) == len(set(names))
        for name in names:
            assert hasattr(bunker_http, name)
        combined: list[str] = []
        for module in (
            bunker_app,
            bunker_auth,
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
            module_all = list(module.__all__)
            assert len(module_all) == len(set(module_all))
            for name in module_all:
                assert hasattr(module, name)
            combined.extend(module_all)
        assert len(combined) == len(set(combined))
        assert set(names) == set(combined)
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
        assert set(names) == expected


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


class TestLocalAuth(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _local_auth_fixture(self, _cleanup_stack: None) -> None:
        fixture = _app_fixture(
            self,
            auth=_local_auth(),
            visual=lambda request: request.cookies.get("lunar_design", "new") == "new",
        )
        self.work = fixture.work
        self.web = fixture.web
        self.archive = fixture.archive
        self.text = fixture.text
        self.factory = fixture.factory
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
        assert response.status_code == 200
        body = response.json()
        assert body["ok"]
        assert body["static_prefix"] == self.factory.static_prefix
        assert body["legacy_static_prefix"] == self.factory.static_prefix
        assert body["app_static_prefix"] == self.factory.static_prefix
        assert not (body["served"])
        assert not (body["legacy_served"])
        assert not (body["app_served"])
        assert body["visual"]
        assert body["legacy_visual"]
        assert response.headers["content-type"] == "application/json"
        self.check_security_headers(response)

        classic = _client(self.factory.app, cookie=("lunar_tools", "test-session-token"))
        classic.cookies.set("lunar_design", "classic")
        classic_response = classic.get("/api/state")
        assert classic_response.status_code == 200
        assert not (classic_response.json()["visual"])
        assert not (classic_response.json()["legacy_visual"])

    def test_local_missing_wrong_cookie_and_host_are_indistinguishable(self) -> None:
        no_cookie = _client(self.factory.app)
        self.check_rejected(no_cookie.get("/api/state"), "private session required")
        assert self.text.requested[-1] == "common.private_session_required"

        wrong = _client(self.factory.app, cookie=("lunar_tools", "wrong"))
        self.check_rejected(wrong.get("/api/state"), "private session required")
        self.check_rejected(wrong.post("/api/mutate"), "private session required")

        other_cookie = _client(self.factory.app, cookie=("lunar_archive", "test-session-token"))
        self.check_rejected(other_cookie.get("/api/state"), "private session required")

        bad_host = self.client.get("/api/state", headers={"host": "evil.example"})
        self.check_rejected(bad_host, "private session required")

        # The text provider is consulted per request, so language reloads apply.
        self.text.texts["common.private_session_required"] = "translated session"
        self.check_rejected(no_cookie.get("/api/state"), "translated session")
        assert self.text.requested[-1] == "common.private_session_required"

    def test_local_origin_policy_and_precedence(self) -> None:
        bad_origin = {"Origin": "http://evil.example"}
        good_origin = {"Origin": LOCAL_ORIGIN}
        # GET/HEAD bypass Origin validation.
        assert self.client.get("/api/state", headers=bad_origin).status_code == 200
        assert self.client.get("/api/state", headers={"Origin": "null"}).status_code == 200
        assert self.client.head("/api/ping", headers=bad_origin).status_code == 200

        # Non-GET requires absent or exact Origin.
        for headers in (bad_origin, {"Origin": "null"}, {"Origin": "http://127.0.0.1:9999"}):
            response = self.client.post("/api/mutate", headers=headers)
            self.check_rejected(response, "invalid origin")
            assert self.text.requested[-1] == "common.invalid_origin"
        assert self.client.post("/api/mutate").status_code == 200
        assert self.client.post("/api/mutate", headers=good_origin).status_code == 200

        # Unmatched routes still go through auth/Origin before routing.
        assert self.client.post("/no-such-route").status_code == 404
        assert self.client.post("/no-such-route", headers=good_origin).status_code == 404
        self.check_rejected(self.client.post("/no-such-route", headers=bad_origin), "invalid origin")

        # Host/cookie admission precedes Origin validation.
        wrong_cookie = _client(self.factory.app, cookie=("lunar_tools", "wrong"))
        self.check_rejected(wrong_cookie.post("/api/mutate", headers=bad_origin), "private session required")
        bad_both = self.client.post("/api/mutate", headers={"host": "evil.example", "Origin": "http://evil.example"})
        self.check_rejected(bad_both, "private session required")

    def test_local_docs_disabled_and_default_error_shapes(self) -> None:
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.check_detail_response(self.client.get(path), 404, "Not Found")
        self.check_detail_response(self.client.get("/api/missing"), 404, "Not Found")
        self.check_detail_response(self.client.get("/api/mutate"), 405, "Method Not Allowed")
        invalid = self.client.get("/api/count/not-an-int")
        assert invalid.status_code == 422
        assert "detail" in invalid.json()
        assert invalid.headers["content-type"] == "application/json"
        self.check_security_headers(invalid)

    @pytest.mark.parametrize(
        "cookie_header",
        [
            b"lunar_tools=\xff",
            b"lunar_tools=t\xe9st",
            b'lunar_tools="unterminated\xff',
            b"lunar_tools=abc; malformed",
        ],
        ids=["invalid-byte", "latin1", "unterminated-quote", "malformed"],
    )
    def test_malformed_or_non_ascii_cookie_is_rejected_without_500(self, cookie_header: bytes) -> None:
        anonymous = _client(self.factory.app)
        response = anonymous.get("/api/state", headers=[(b"cookie", cookie_header)])
        self.check_rejected(response, "private session required")

    def test_local_static_cache_rules_and_auth_order(self) -> None:
        prefix = self.factory.static_prefix
        assert re.search(r"^/ui/[0-9a-f]{16}$", prefix)
        versioned = prefix + "/static/css/automata.css"
        for method in ("get", "head"):
            response = getattr(self.client, method)(versioned)
            assert response.status_code == 200
            self.check_security_headers(response, cache="private, max-age=31536000, immutable")
            if method == "get":
                assert response.headers["content-type"] == "text/css; charset=utf-8"
        font = self.client.get(prefix + "/static/fonts/test.woff2")
        assert font.status_code == 200
        assert font.headers["content-type"] == "font/woff2"
        assert font.headers["cache-control"] == "private, max-age=31536000, immutable"
        legacy = self.client.get("/static/css/automata.css")
        assert legacy.status_code == 200
        assert legacy.headers["cache-control"] == "private, no-cache"
        etag = legacy.headers["etag"]
        cached = self.client.get("/static/css/automata.css", headers={"If-None-Match": etag})
        assert cached.status_code == 304
        assert cached.headers["cache-control"] == "private, no-cache"
        missing = self.client.get("/static/missing.css")
        assert missing.status_code == 404
        self.check_security_headers(missing)
        missing_versioned = self.client.get(prefix + "/static/missing.css")
        assert missing_versioned.status_code == 404
        assert missing_versioned.headers["cache-control"] == "no-store"
        # Web-only Pods config does not mount archive-static.
        assert self.client.get(prefix + "/archive-static/viewer.js").status_code == 404
        # Origin is bypassed on GET/HEAD, including static.
        assert self.client.head(versioned, headers={"Origin": "http://evil.example"}).status_code == 200

        # Local auth runs before static files (both versioned and legacy URLs).
        anonymous = _client(self.factory.app)
        self.check_rejected(anonymous.get(versioned), "private session required")
        head_rejected = anonymous.head(versioned)
        assert head_rejected.status_code == 403
        self.check_no_security_headers(head_rejected)
        self.check_rejected(anonymous.get("/static/css/automata.css"), "private session required")
        self.check_rejected(anonymous.get(prefix + "/static/missing.css"), "private session required")

    def test_headers_on_rejection_is_opt_in_for_future_hardening(self) -> None:
        fixture = _app_fixture(self, auth=_local_auth(headers_on_rejection=True), csp=ARCHIVE_CSP)
        client = _client(fixture.factory.app, cookie=("lunar_tools", "wrong"))
        response = client.get("/no-such-route")
        self.check_rejected(response, "private session required", headers_present=True, csp=ARCHIVE_CSP)


class TestServedAuth(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _served_auth_fixture(self, _cleanup_stack: None) -> None:
        self.names = ("studio.tail1234.ts.net",)
        fixture = _app_fixture(
            self,
            auth=_served_auth(self.names),
            catch_unhandled=True,
        )
        self.work = fixture.work
        self.web = fixture.web
        self.archive = fixture.archive
        self.text = fixture.text
        self.factory = fixture.factory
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
            response = self.client.get("/api/read", headers={"host": host})
            assert response.status_code == 200
            assert response.json()["served"]
            assert response.json()["app_served"]
            self.check_security_headers(response)
        # Cookies are ignored in served mode.
        ignored_cookie = _client(self.factory.app, base_url=SERVED_ORIGIN, cookie=("lunar_tools", "wrong"))
        assert ignored_cookie.get("/api/read").status_code == 200
        for host in ("evil.example:8090", "192.168.1.5.evil.example:8090", "studio.tail1234.ts.net.evil.example:8090", ""):
            response = self.client.get("/api/read", headers={"host": host})
            self.check_rejected(response, "unknown host")
        assert self.text.requested[-1] == "common.unknown_host"

    def test_known_host_edge_cases(self) -> None:
        own = socket.gethostname().lower()
        short = own.split(".")[0]
        assert known_host("192.168.1.5:8090")
        assert known_host("[fd7a::1]:8090")
        assert known_host("LOCALHOST.:8090")
        assert known_host(short.upper() + ".local.:8090")
        assert known_host("Studio.Example:1234", ["studio.example"])
        for host in ("", "evil.example:8090", "192.168.1.5.evil.example:8090", "fd7a::1", "[not-ip]:8090"):
            assert not (known_host(host, ["studio.example"]))

    def test_served_origin_depends_on_host_and_precedence(self) -> None:
        origin = {"Origin": SERVED_ORIGIN}
        bad_origins = (
            {"Origin": "http://evil.example"},
            {"Origin": "null"},
            {"Origin": "http://192.168.1.5:9999"},
        )
        assert self.client.post("/api/mutate").status_code == 200
        assert self.client.post("/api/mutate", headers=origin).status_code == 200
        assert self.client.get("/api/read", headers={"Origin": "http://evil.example"}).status_code == 200
        assert self.client.head("/api/ping", headers={"Origin": "http://evil.example"}).status_code == 200
        for bad in bad_origins:
            self.check_rejected(self.client.post("/api/mutate", headers=bad), "invalid origin")
        # Origin must match the actual request Host, not the loopback origin.
        studio_host = "studio.tail1234.ts.net:8090"
        wrong = self.client.post("/api/mutate", headers={"host": studio_host, "Origin": SERVED_ORIGIN})
        self.check_rejected(wrong, "invalid origin")
        right = self.client.post("/api/mutate", headers={"host": studio_host, "Origin": "http://" + studio_host})
        assert right.status_code == 200
        dotted = "STUDIO.TAIL1234.TS.NET.:8090"
        assert self.client.post("/api/mutate", headers={"host": dotted, "Origin": "http://" + dotted}).status_code == 200
        # Host check precedes Origin check.
        bad_both = self.client.post("/api/mutate", headers={"host": "evil.example:8090", "Origin": "http://evil.example:8090"})
        self.check_rejected(bad_both, "unknown host")
        self.check_rejected(self.client.post("/api/mutate", headers={"host": "evil.example:8090"}), "unknown host")

    def test_served_static_and_auth_order(self) -> None:
        prefix = self.factory.static_prefix
        versioned = prefix + "/static/css/automata.css"
        assert self.client.get(versioned).status_code == 200
        assert self.client.get(versioned).headers["cache-control"] == "private, max-age=31536000, immutable"
        assert self.client.get("/static/css/automata.css").headers["cache-control"] == "private, no-cache"
        assert self.client.head(versioned, headers={"Origin": "http://evil.example"}).status_code == 200
        self.check_rejected(self.client.get(versioned, headers={"host": "evil.example:8090"}), "unknown host")
        self.check_rejected(
            self.client.post("/static/css/automata.css", headers={"Origin": "http://evil.example"}),
            "invalid origin",
        )
        allowed_post = self.client.post("/static/css/automata.css", headers={"host": "192.168.1.5:8090", "Origin": SERVED_ORIGIN})
        self.check_detail_response(allowed_post, 405, "Method Not Allowed")

    def test_headers_on_rejection_for_served_unknown_host_and_origin(self) -> None:
        fixture = _app_fixture(
            self,
            auth=_served_auth(self.names, headers_on_rejection=True),
            csp=ARCHIVE_CSP,
        )
        client = _client(fixture.factory.app, base_url=SERVED_ORIGIN)
        self.check_rejected(
            client.get("/no-such-route", headers={"host": "evil.example:8090"}),
            "unknown host",
            headers_present=True,
            csp=ARCHIVE_CSP,
        )
        self.check_rejected(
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
        assert factory.static_prefix != compute_static_prefix(self.web)
        client = _client(factory.app, base_url=SERVED_ORIGIN)
        response = client.get("/archive/read", headers={"host": "studio.tail1234.ts.net:8090"})
        assert response.status_code == 200
        self.check_security_headers(response, csp=ARCHIVE_CSP)
        self.check_rejected(client.get("/archive/read", headers={"host": "evil.example:8090"}), "unknown host")
        self.check_rejected(
            client.post("/archive/read", headers={"host": "evil.example:8090", "Origin": "http://evil.example:8090"}),
            "unknown host",
        )
        self.check_rejected(
            client.post("/archive/read", headers={"Origin": "null"}),
            "invalid origin",
        )
        prefix = factory.static_prefix
        versioned_archive = client.get(prefix + "/archive-static/viewer.js")
        assert versioned_archive.status_code == 200
        self.check_security_headers(versioned_archive, csp=ARCHIVE_CSP, cache="private, max-age=31536000, immutable")
        legacy_archive = client.get("/archive-static/viewer.js")
        assert legacy_archive.status_code == 200
        self.check_security_headers(legacy_archive, csp=ARCHIVE_CSP, cache="private, no-cache")
        missing = client.get("/archive/missing")
        self.check_detail_response(missing, 404, "Not Found", csp=ARCHIVE_CSP)
        with pytest.raises(RuntimeError):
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
        assert archive.get("/archive/page").status_code == 200
        self.check_security_headers(archive.get("/archive/page"), csp=ARCHIVE_CSP)
        assert (
            archive.get(archive_factory.static_prefix + "/archive-static/viewer.js").headers["cache-control"]
            == "private, max-age=31536000, immutable"
        )
        assert archive.get("/archive-static/viewer.js").headers["cache-control"] == "private, no-cache"
        assert archive.post("/archive/mutate").status_code == 200
        assert archive.post("/archive/mutate", headers={"Origin": LOCAL_ORIGIN}).status_code == 200
        self.check_rejected(archive.post("/archive/mutate", headers={"Origin": "http://evil.example"}), "invalid origin")
        self.check_rejected(archive.post("/archive/mutate", headers={"Origin": "null"}), "invalid origin")
        self.check_rejected(archive.get("/archive/page", headers={"host": "evil.example"}), "private session required")
        self.check_rejected(
            archive.post("/archive/mutate", headers={"host": "evil.example", "Origin": "http://evil.example"}),
            "private session required",
        )
        anonymous_archive = _client(archive_factory.app)
        self.check_rejected(
            anonymous_archive.get(archive_factory.static_prefix + "/static/css/automata.css"),
            "private session required",
        )
        self.check_rejected(anonymous_archive.get("/archive/page"), "private session required")
        wrong_archive_cookie = _client(archive_factory.app, cookie=("lunar_tools", "test-session-token"))
        self.check_rejected(wrong_archive_cookie.get("/archive/page"), "private session required")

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
        assert state.status_code == 200
        self.check_security_headers(state, csp=PODS_CSP)
        # Read-only second screen: mutations pass auth then hit FastAPI 405 with headers.
        assert second.post("/second/state").status_code == 405
        self.check_security_headers(second.post("/second/state"))
        self.check_rejected(second.post("/second/state", headers={"Origin": "http://evil.example"}), "invalid origin")
        assert second.get("/second/state", headers={"Origin": "http://evil.example"}).status_code == 200
        self.check_rejected(second.get("/second/state", headers={"host": "evil.example"}), "private session required")
        self.check_rejected(
            second.post("/second/state", headers={"host": "evil.example", "Origin": "http://evil.example"}),
            "private session required",
        )
        anonymous_second = _client(second_factory.app)
        self.check_rejected(anonymous_second.get("/second/state"), "private session required")
        wrong_second = _client(second_factory.app, cookie=("lunar_second", "wrong"))
        self.check_rejected(wrong_second.get("/second/state"), "private session required")
        self.check_rejected(
            anonymous_second.get(second_factory.static_prefix + "/static/css/automata.css"),
            "private session required",
        )
        assert second.get("/archive-static/viewer.js").status_code == 404


class TestStaticAndCache(HTTPTestBase):
    @pytest.fixture(autouse=True)
    def _static_and_cache_fixture(self, _cleanup_stack: None) -> None:
        fixture = _app_fixture(self, auth=_local_auth(), include_archive=True)
        self.work = fixture.work
        self.web = fixture.web
        self.archive = fixture.archive
        self.text = fixture.text
        self.factory = fixture.factory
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
        assert prefix == self.factory.static_prefix
        legacy_app = FastAPI()
        assert pod_static.mount(legacy_app, self.web, self.archive) == prefix
        assert legacy_app.state.static_prefix == prefix
        assert mount_versioned(FastAPI(), self.web, self.archive) == prefix
        bare = FastAPI()
        mount_legacy(bare, self.web, self.archive)
        assert any(getattr(route, "path", None) == "/static" for route in bare.routes)
        assert any(getattr(route, "path", None) == "/archive-static" for route in bare.routes)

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
        assert compute_static_prefix(web, archive) == expected
        assert pod_static.mount(FastAPI(), web, archive) == expected
        assert mount_versioned(FastAPI(), web, archive) == expected

    def test_prefix_changes_with_contents_even_same_size_and_paths(self) -> None:
        original = compute_static_prefix(self.web, self.archive)
        (self.web / "css" / "automata.css").write_bytes(b"body{color:tan}")
        assert (self.web / "css" / "automata.css").stat().st_size == len(b"body{color:red}")
        changed = compute_static_prefix(self.web, self.archive)
        assert changed != original
        _write(self.web / "css" / "extra.css", b"x")
        assert compute_static_prefix(self.web, self.archive) != changed
        archive_changed = compute_static_prefix(self.web, self.archive)
        (self.archive / "viewer.js").write_bytes(b"console.log('changed');")
        assert compute_static_prefix(self.web, self.archive) != archive_changed

    def test_media_preservation_dynamic_no_store_and_static_rules(self) -> None:
        for path in ("/media/image/x", "/program-art/a/b", "/decks/portrait/1.png", "/decks/icon/kind/1.png", "/patcher/calendar/art"):
            response = self.client.get(path)
            assert response.status_code == 200
            self.check_security_headers(response, cache="private, max-age=86400")
        # Media response with no private route header falls through to no-store.
        assert self.client.get("/media/movie/x").headers["cache-control"] == "no-store"
        # POST to a media path is never cached.
        assert self.client.post("/media/image/x").headers["cache-control"] == "no-store"
        for path in ("/page", "/redirect", "/missing", "/media/movie/missing"):
            response = self.client.get(path)
            self.check_security_headers(response)
        prefix = self.factory.static_prefix
        versioned = prefix + "/static/css/automata.css"
        assert self.client.get(versioned).headers["cache-control"] == "private, max-age=31536000, immutable"
        assert self.client.get(versioned).headers["content-security-policy"] == PODS_CSP
        assert self.client.get(versioned + "missing").headers["cache-control"] == "no-store"
        legacy = self.client.get("/static/css/automata.css")
        assert legacy.headers["cache-control"] == "private, no-cache"
        assert legacy.headers["content-security-policy"] == PODS_CSP
        woff2 = self.client.get(prefix + "/static/fonts/test.woff2")
        assert woff2.headers["content-type"] == "font/woff2"
        assert woff2.headers["cache-control"] == "private, max-age=31536000, immutable"
        archive_js = self.client.get(prefix + "/archive-static/viewer.js")
        assert archive_js.headers["cache-control"] == "private, max-age=31536000, immutable"
        assert archive_js.headers["content-type"] == "text/javascript; charset=utf-8"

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
        assert client.get("/custom-media/x").headers["cache-control"] == "private, max-age=30"
        assert client.get("/media/x").headers["cache-control"] == "no-store"
        assert client.get(factory.static_prefix + "/static/css/automata.css").headers["cache-control"] == "private, max-age=60"
        assert client.get("/static/css/automata.css").status_code == 404
        assert client.get("/static/css/automata.css").headers["cache-control"] == "no-store"

    def test_apply_cache_headers_status_and_legacy_wrappers(self) -> None:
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
        assert response.headers["cache-control"] == "private, no-cache"
        assert "content-type" not in response.headers
        ok = Response("x", status_code=200)
        apply_cache_headers(request, ok, static_prefix="/ui/abc")
        assert ok.headers["content-type"] == "font/woff2"
        cached = Response("x", status_code=200, headers={"Cache-Control": "private, max-age=86400"})
        media_request = StarletteRequest({**scope, "path": "/patcher/calendar/art"})
        apply_cache_headers(media_request, cached, static_prefix="/ui/abc")
        assert cached.headers["cache-control"] == "private, max-age=86400"


class TestGuard(HTTPTestBase):
    @pytest.fixture
    def make_harness_factory(self, _cleanup_stack: None):
        def make_harness(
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

        return make_harness

    def test_state_route_refreshes_safe_paths_and_bypasses(self, make_harness_factory) -> None:
        factory, client, control, text, _mode, safe_paths = make_harness_factory(live=True)
        state = client.get("/bunker/state")
        assert state.status_code == 200
        assert state.json() == {"live": True, "safe": ["/api/safe"]}
        self.check_security_headers(state)
        assert control.calls == []
        safe_paths.add("/external-mods/import")
        assert client.get("/bunker/state").json() == {"live": True, "safe": ["/api/safe", "/external-mods/import"]}
        control.live_flag = False
        assert client.get("/bunker/state").json() == {"live": False, "safe": ["/api/safe", "/external-mods/import"]}
        control.live_flag = True
        assert client.get("/api/read").status_code == 200
        assert client.head("/api/read").status_code == 200
        assert client.post("/api/safe", headers=_origin()).status_code == 200
        assert control.calls == []
        # Refreshed safe paths are honored immediately.
        safe_paths.add("/api/action")
        assert client.post("/api/action", headers=_origin()).status_code == 200
        assert control.calls == []
        # Not live: every request passes unchanged.
        control.live_flag = False
        safe_paths.discard("/api/action")
        assert client.post("/api/action", headers=_origin()).status_code == 200
        assert client.post("/api/close", headers=_origin()).status_code == 200
        assert control.calls == []
        assert text.requested.count("common.invalid_origin") == 0
        assert factory.app.state.served is False

    def test_register_safe_paths_after_creation_updates_guard_and_state(self, make_harness_factory) -> None:
        factory, client, control, _text, _mode, _safe = make_harness_factory(live=True)
        assert client.get("/bunker/state").json() == {"live": True, "safe": ["/api/safe"]}
        first = client.post("/api/action", headers=_origin())
        assert first.status_code == 200
        assert control.calls == ["pause", "resume"]
        control.reset()
        factory.register_safe_paths("/external-mods/import", "/api/action")
        state = client.get("/bunker/state")
        assert state.json() == {"live": True, "safe": ["/api/action", "/api/safe", "/external-mods/import"]}
        self.check_security_headers(state)
        response = client.post("/api/action", headers=_origin())
        assert response.status_code == 200
        assert control.calls == []
        assert control.handler_calls == ["action"]
        self.check_security_headers(response)

    def test_app_state_served_is_dynamic_for_guard_and_request_state(self, make_harness_factory) -> None:
        factory, client, control, text, _mode, _safe = make_harness_factory(live=True)
        assert not (factory.app.state.served)
        initial = client.get("/api/served")
        assert initial.status_code == 200
        assert not (initial.json()["served"])
        assert not (initial.json()["legacy_served"])
        assert not (initial.json()["app_served"])
        factory.app.state.served = True
        toggled = client.get("/api/served")
        assert toggled.status_code == 200
        assert toggled.json()["served"]
        assert toggled.json()["legacy_served"]
        assert toggled.json()["app_served"]
        self.check_rejected(_client(factory.app).get("/api/served"), "private session required")
        control.reset()
        served_close = client.post("/api/close", headers=_origin())
        assert served_close.status_code == 200
        assert served_close.json()["next"] == text.texts["pods.runtime.restart_devices"]
        assert served_close.json()["restart_state"]
        assert control.calls == ["pause", "resume"]
        assert "close" not in control.calls
        assert control.handler_calls == ["close"]
        self.check_security_headers(served_close)
        factory.app.state.served = False
        control.reset()
        local_state = client.get("/api/served")
        assert local_state.status_code == 200
        assert not (local_state.json()["served"])
        assert not (local_state.json()["legacy_served"])
        assert not (local_state.json()["app_served"])
        local_close = client.post("/api/close", headers=_origin())
        assert local_close.status_code == 200
        assert local_close.json()["next"] == text.texts["pods.runtime.title_screen"]
        assert not (local_close.json()["restart_state"])
        assert control.calls == ["close"]
        assert control.handler_calls == ["close"]
        self.check_security_headers(local_close)

    def test_next_step_restart_context_skips_live_probe(self) -> None:
        live_calls: list[str] = []

        def raising_live() -> bool:
            live_calls.append("live")
            message = "live probe should not run in restart context"
            raise RuntimeError(message)

        guard = GameGuard(texts=GuardTexts(t=FakeText()), control=GameHooks(live_fn=raising_live))
        token = RESTART_DEVICES.set(True)
        try:
            assert guard.next_step() == "restart devices"
            assert live_calls == []
        finally:
            RESTART_DEVICES.reset(token)
        with pytest.raises(RuntimeError):
            guard.next_step()
        assert live_calls == ["live"]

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
        response = client.post("/api/close", headers=_origin(served=True))
        assert response.status_code == 200
        restart_text = text.texts["pods.runtime.restart_devices"]
        assert response.json() == {"next": restart_text, "guard_next": restart_text}
        assert live_calls == ["live"]
        self.check_security_headers(response)

    def test_local_closes_calls_close_only(self, make_harness_factory) -> None:
        _factory, client, control, text, _mode, _safe = make_harness_factory(live=True)
        response = client.post("/api/close", headers=_origin())
        assert response.status_code == 200
        assert response.json()["next"] == text.texts["pods.runtime.title_screen"]
        assert response.json()["state_next"] == text.texts["pods.runtime.title_screen"]
        assert not (response.json()["restart_state"])
        assert control.calls == ["close"]
        assert control.resume_titles == []
        assert control.handler_calls == ["close"]
        self.check_security_headers(response)

        _factory, client, control, _text, _mode, _safe = make_harness_factory(live=True, close_error="closed failed")
        failed = client.post("/api/close", headers=_origin())
        assert failed.status_code == 500
        assert failed.json() == {"ok": False, "error": "closed failed"}
        assert control.calls == ["close"]
        assert control.handler_calls == []
        self.check_security_headers(failed)

    def test_pause_error_resume_error_and_logging(self, caplog: pytest.LogCaptureFixture, make_harness_factory) -> None:
        _factory, client, control, _text, _mode, _safe = make_harness_factory(live=True, pause_error="pause failed")
        failed = client.post("/api/action", headers=_origin())
        assert failed.status_code == 500
        assert failed.json() == {"ok": False, "error": "pause failed"}
        assert control.calls == ["pause"]
        assert control.handler_calls == []
        self.check_security_headers(failed)

        _factory, client, control, _text, _mode, _safe = make_harness_factory(live=True, resume_error="resume failed")
        with caplog.at_level(logging.WARNING, logger="test.bunker_http.guard"):
            response = client.post("/api/action", headers=_origin())
        assert response.status_code == 200
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [True]
        assert any(
            record.name == "test.bunker_http.guard"
            and record.levelno >= logging.WARNING
            and "The server did not start again beside the game: resume failed" in record.getMessage()
            for record in caplog.records
        )
        self.check_security_headers(response)

    @pytest.mark.parametrize(
        ("kind", "title", "status_code"),
        [
            ("ok", True, 200),
            ("unchanged", False, 200),
            ("keep", False, 200),
            ("error400", False, 400),
            ("http400", False, 400),
            ("redirect_error", False, 303),
            ("redirect_message", True, 303),
        ],
        ids=["ok", "unchanged", "keep", "error400", "http400", "redirect_error", "redirect_message"],
    )
    def test_ordinary_mutation_resume_title_decisions(self, make_harness_factory, kind: str, title: bool, status_code: int) -> None:
        _factory, client, control, _text, mode, _safe = make_harness_factory(live=True)
        mode["kind"] = kind
        response = client.post("/api/action", headers=_origin())
        assert response.status_code == status_code
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [title]
        assert control.handler_calls == ["action"]
        self.check_security_headers(response)
        if kind == "http400":
            assert response.json() == {"detail": "bad change"}

    def test_handler_exception_resumes_true_and_returns_pods_envelope(self, make_harness_factory) -> None:
        _factory, client, control, _text, mode, _safe = make_harness_factory(live=True)
        mode["kind"] = "raise"
        response = client.post("/api/action", headers=_origin())
        assert response.status_code == 500
        assert response.json() == {"ok": False, "error": "boom"}
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [True]
        assert control.handler_calls == ["action"]
        # The Pods catch-all 500 envelope is returned outside response headers.
        self.check_no_security_headers(response)

    def test_served_closes_restart_context_and_next_step_localization(self, make_harness_factory) -> None:
        _factory, client, control, text, _mode, _safe = make_harness_factory(live=True, served=True)
        response = client.post("/api/close", headers=_origin(served=True))
        assert response.status_code == 200
        assert response.json()["next"] == text.texts["pods.runtime.restart_devices"]
        assert response.json()["state_next"] == text.texts["pods.runtime.restart_devices"]
        assert response.json()["restart_state"]
        assert response.json()["legacy_restart"]
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [True]
        assert "close" not in control.calls
        assert control.handler_calls == ["close"]
        self.check_security_headers(response)
        # The ContextVar does not leak to the next request; live/non-live select localized text.
        assert client.get("/api/next").json()["next"] == text.texts["pods.runtime.title_screen"]
        text.texts["pods.runtime.title_screen"] = "localized title"
        assert client.get("/api/next").json()["next"] == "localized title"
        control.live_flag = False
        text.texts["pods.runtime.deploy"] = "localized deploy"
        assert client.get("/api/next").json()["next"] == "localized deploy"
        assert "pods.runtime.restart_devices" in text.requested
        assert "pods.runtime.title_screen" in text.requested
        assert "pods.runtime.deploy" in text.requested

    def test_changed_game_and_hooks_helpers(self) -> None:
        assert changed_game(Response(status_code=200))
        assert changed_game(Response(status_code=200, headers={"x-bunker-unchanged": ""}))
        assert not (changed_game(Response(status_code=200, headers={"X-Bunker-Unchanged": "1"})))
        assert not (changed_game(Response(status_code=200, headers={"x-bunker-keep-playing": "1"})))
        assert not (changed_game(Response(status_code=400)))
        assert not (changed_game(Response(status_code=500)))
        assert not (changed_game(RedirectResponse("/x?error=nope", status_code=303)))
        assert changed_game(RedirectResponse("/x?message=done", status_code=303))
        assert changed_game(RedirectResponse("/x", status_code=302))
        hooks = GameHooks()
        assert not (hooks.live())
        assert (hooks.close(), hooks.pause(), hooks.resume(True)) == ("", "", "")
        guard = GameGuard(texts=GuardTexts(t=FakeText()))
        assert guard.next_step() == "deploy"

    def test_install_guard_helper_registers_state_and_middleware(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=lambda: {"/api/safe"},
            closes_paths=set,
        )
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        app.add_api_route("/api/action", _ok_route, methods=["POST"])
        app.add_api_route("/api/safe", _ok_route, methods=["POST"])
        install_guard(app, guard)
        client = TestClient(app)
        assert client.get("/bunker/state").json() == {"live": True, "safe": ["/api/safe"]}
        response = client.post("/api/action")
        assert response.status_code == 200
        assert control.calls == ["pause", "resume"]
        control.reset()
        assert client.post("/api/safe").status_code == 200
        assert control.calls == []


class TestErrorAndState(HTTPTestBase):
    @pytest.fixture
    def build_app_factory(self, _cleanup_stack: None):
        def build_app(*, catch_unhandled: bool, mirror_legacy: bool = True) -> AppFactory:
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

        return build_app

    def test_catch_unhandled_true_envelope_and_headers(self, build_app_factory) -> None:
        factory = build_app_factory(catch_unhandled=True)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        response = client.get("/err/raise")
        assert response.status_code == 500
        assert response.json() == {"ok": False, "error": "boom"}
        assert response.headers["content-type"] == "application/json"
        self.check_no_security_headers(response)
        # Handled FastAPI errors still keep detail shapes and normal headers.
        self.check_detail_response(client.get("/err/http"), 418, "teapot")
        invalid = client.get("/err/count/abc")
        assert invalid.status_code == 422
        assert "detail" in invalid.json()
        self.check_security_headers(invalid)
        self.check_detail_response(client.get("/missing"), 404, "Not Found")
        method = client.get("/err/http", headers={})
        assert method.status_code == 418
        self.check_detail_response(client.post("/err/http"), 405, "Method Not Allowed")

    def test_catch_unhandled_false_lets_exceptions_propagate(self, build_app_factory) -> None:
        factory = build_app_factory(catch_unhandled=False)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        with pytest.raises(RuntimeError):
            client.get("/err/raise")
        self.check_detail_response(client.get("/err/http"), 418, "teapot")
        self.check_detail_response(client.get("/missing"), 404, "Not Found")

    def test_typed_request_state_and_legacy_mirror_switch(self, build_app_factory) -> None:
        factory = build_app_factory(catch_unhandled=True)
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        body = client.get("/state/view").json()
        assert body["prefix"] == factory.static_prefix
        assert body["visual"]
        assert body["has_legacy"]
        classic_client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        classic_client.cookies.set("lunar_design", "classic")
        classic = classic_client.get("/state/view").json()
        assert not (classic["visual"])
        no_mirror = build_app_factory(catch_unhandled=True, mirror_legacy=False)
        no_mirror_client = _client(no_mirror.app, cookie=("lunar_tools", "test-session-token"))
        assert not (no_mirror_client.get("/state/view").json()["has_legacy"])
        with pytest.raises(RuntimeError):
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
        assert response.status_code == 200
        assert response.json() == {"restart_state": True, "legacy_restart": False, "legacy_served": False}
        self.check_security_headers(response)


class TestInnerMiddleware(HTTPTestBase):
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
        self.check_rejected(anonymous.get("/api/ok"), "private session required")
        assert events == []
        assert records == []
        client = _client(app, cookie=("lunar_tools", "test-session-token"))
        valid = client.get("/api/ok")
        assert valid.status_code == 200
        self.check_security_headers(valid)
        assert events == ["inner1:before", "inner2", "route", "inner1:after"]
        assert records == [("/api/ok", False, fixture.factory.static_prefix)]
        events.clear()
        records.clear()
        prefix = fixture.factory.static_prefix
        for path, static_expected in (
            ("/static/css/automata.css", True),
            (prefix + "/static/css/automata.css", True),
            ("/api/ok", False),
        ):
            response = client.get(path)
            assert response.status_code == 200
            assert records[-1][0] == path
            assert records[-1][1] == static_expected
            assert records[-1][2] == prefix
            assert events[:2] == ["inner1:before", "inner2"]
        assert len(records) == 3

    def test_early_inner_response_gets_headers_and_bypasses_guard(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=set,
            closes_paths=set,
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
        assert early_response.status_code == 303
        assert early_response.headers["location"] == "/early"
        self.check_security_headers(early_response)
        assert control.calls == []
        assert control.handler_calls == []
        passed = client.post("/api/pass", headers={"Origin": LOCAL_ORIGIN})
        assert passed.status_code == 200
        self.check_security_headers(passed)
        assert control.calls == ["pause", "resume"]
        assert control.handler_calls == ["pass"]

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
        assert response.status_code == 500
        assert response.json() == {"ok": False, "error": "inner boom"}
        assert response.headers["content-type"] == "application/json"
        self.check_no_security_headers(response)
        assert handler_calls == []
        raised = _app_fixture(
            self,
            auth=_local_auth(),
            catch_unhandled=False,
            inner_middleware=(middleware_from_dispatch(boom),),
        )
        raised.factory.app.add_api_route("/api/boom", route, methods=["GET"])
        raised_client = _client(raised.factory.app, cookie=("lunar_tools", "test-session-token"))
        with pytest.raises(RuntimeError):
            raised_client.get("/api/boom")
        assert handler_calls == []


class TestSerializerMiddleware(HTTPTestBase):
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
                assert active == 1
                bypass = await asyncio.wait_for(client.get("/api/bypass"), timeout=1.0)
                assert bypass.status_code == 200
                assert bypass.json() == {"bypass": True}
                release.set()
                responses = await asyncio.gather(first, second)
                assert [response.status_code for response in responses] == [200, 200]
                assert max_active == 1

        asyncio.run(exercise())

    def test_serialize_requests_supports_concurrent_bypass_slots(self) -> None:
        with pytest.raises(ValueError, match="bypass_slots must be at least 1"):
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
        assert result.active_during == (1, 3)
        assert (result.max_serial, result.max_media) == (1, 3)


class TestReloadMiddleware(HTTPTestBase):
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
        assert client.get("/api/skip").status_code == 200
        assert calls == []
        assert client.get("/api/page").status_code == 200
        assert calls == ["reload"]
        failed = client.get("/api/page")
        assert failed.status_code == 200
        assert calls == ["reload", "reload"]
        assert errors == ["reload failed"]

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
        assert quiet_client.get("/api/page").status_code == 200
        assert quiet_calls == ["reload"]


class TestServeInThread:
    def test_serves_on_a_bound_socket_and_returns_server_and_thread(self) -> None:
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"ok"})

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        server, thread = bunker_serve.serve_in_thread(app, sock, name="test-serve")
        try:
            with socket.create_connection(("127.0.0.1", sock.getsockname()[1]), timeout=5) as conn:
                conn.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
                answer = b""
                while chunk := conn.recv(4096):
                    answer += chunk
            assert answer.startswith(b"HTTP/1.1 200 OK")
            assert answer.endswith(b"2\r\nok\r\n0\r\n\r\n")
            assert thread.name == "test-serve"
            assert thread.daemon
        finally:
            server.should_exit = True
            thread.join(5)
            assert not thread.is_alive()

    def test_closes_socket_and_raises_when_the_server_does_not_start(self, monkeypatch: pytest.MonkeyPatch) -> None:
        class FakeServer:
            started = False

            def __init__(self, config) -> None:
                self.config = config

            def run(self, sockets=None) -> None:
                return None

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setattr(bunker_serve, "Config", lambda *args, **kwargs: object())
        monkeypatch.setattr(bunker_serve, "Server", FakeServer)
        with pytest.raises(RuntimeError, match="test-serve did not start"):
            bunker_serve.serve_in_thread(FastAPI(), sock, name="test-serve")
        assert sock.fileno() == -1


class TestLegacyAdapter(HTTPTestBase):
    def test_legacy_router_is_surrounded_by_core_auth_headers_guard_and_errors(self) -> None:
        text = FakeText()
        control = FakeControl()
        control.live_flag = True
        safe_paths = {"/legacy/safe"}
        guard = GameGuard(
            texts=GuardTexts(t=text),
            control=control,
            safe_paths=lambda: safe_paths,
            closes_paths=set,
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
        self.check_rejected(_client(factory.app).get("/legacy/state"), "private session required")
        self.check_rejected(client.get("/legacy/state", headers={"host": "evil.example"}), "private session required")
        state = client.get("/legacy/state")
        assert state.status_code == 200
        body = state.json()
        assert body["prefix"] == factory.static_prefix
        assert body["legacy_prefix"] == factory.static_prefix
        assert body["app_prefix"] == factory.static_prefix
        assert body["visual"] and body["legacy_visual"]
        assert not (body["served"] or body["legacy_served"] or body["app_served"])
        assert body["legacy_flag"] == "from-install"
        self.check_security_headers(state)
        # GET bypasses Origin; POST enforces it.
        assert client.get("/legacy/state", headers={"Origin": "http://evil.example"}).status_code == 200
        self.check_rejected(client.post("/legacy/action", headers={"Origin": "http://evil.example"}), "invalid origin")
        assert control.calls == []

        action = client.post("/legacy/action", headers={"Origin": LOCAL_ORIGIN})
        assert action.status_code == 200
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [True]
        assert control.handler_calls == ["action"]
        self.check_security_headers(action)
        control.reset()

        # Safe path bypasses the guard.
        safe = client.post("/legacy/safe", headers={"Origin": LOCAL_ORIGIN})
        assert safe.status_code == 200
        assert control.calls == []
        assert control.handler_calls == ["safe"]
        self.check_security_headers(safe)
        control.reset()

        # Unhandled legacy exception: resume True, Pods envelope, no post headers.
        raised = client.post("/legacy/raise", headers={"Origin": LOCAL_ORIGIN})
        assert raised.status_code == 500
        assert raised.json() == {"ok": False, "error": "legacy boom"}
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [True]
        self.check_no_security_headers(raised)
        control.reset()

        # Handled HTTPException keeps FastAPI detail shape and normal headers.
        bad = client.post("/legacy/bad", headers={"Origin": LOCAL_ORIGIN})
        assert control.calls == ["pause", "resume"]
        assert control.resume_titles == [False]
        self.check_detail_response(bad, 400, "bad legacy")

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

        self.check_rejected(_client(factory.app).get("/adopted/plain"), "private session required")
        plain_response = client.get("/adopted/plain")
        assert plain_response.status_code == 200
        assert plain_response.json() == {"ok": True}
        self.check_security_headers(plain_response)
        handled = client.get("/adopted/custom")
        assert handled.status_code == 418
        assert handled.json() == {"handled": "problem"}
        self.check_security_headers(handled)
        adopted_state = client.get("/adopted/state")
        assert adopted_state.status_code == 200
        assert adopted_state.json() == {"value": "state-value", "setter": "set-value"}
        self.check_security_headers(adopted_state)
        direct_response = client.get("/adopted/direct")
        assert direct_response.status_code == 200
        assert direct_response.json() == {"which": "legacy"}
        self.check_security_headers(direct_response)
        installed_response = client.get("/adopted/installed")
        assert installed_response.status_code == 200
        self.check_security_headers(installed_response)
        # Adopting a legacy app skips its built-in docs routes; the core keeps docs disabled.
        for path in ("/docs", "/openapi.json"):
            self.check_detail_response(client.get(path), 404, "Not Found")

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
        assert legacy.state is factory.app.state
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        initial = client.get("/adopted/closure")
        assert initial.status_code == 200
        assert initial.json() == {"summon": "legacy-initial"}
        self.check_security_headers(initial)
        core_initial = client.get("/adopted/core-state")
        assert core_initial.json() == {"summon": "legacy-initial"}
        self.check_security_headers(core_initial)
        factory.set_state("summon_list", "core-updated")
        updated_closure = client.get("/adopted/closure")
        assert updated_closure.status_code == 200
        assert updated_closure.json() == {"summon": "core-updated"}
        self.check_security_headers(updated_closure)
        updated_core = client.get("/adopted/core-state")
        assert updated_core.json() == {"summon": "core-updated"}
        self.check_security_headers(updated_core)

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
        assert static_mounts_before == 1
        factory.adopt_legacy_app(legacy)
        static_mounts_after = sum(1 for route in factory.app.routes if getattr(route, "path", None) == "/static")
        assert static_mounts_after == 1
        assert not (any(getattr(route, "path", None) == "/legacy-files" for route in factory.app.routes))
        client = _client(factory.app, cookie=("lunar_tools", "test-session-token"))
        plain_response = client.get("/adopted/plain")
        assert plain_response.status_code == 200
        assert plain_response.json() == {"ok": True}
        self.check_security_headers(plain_response)
        core_css = client.get("/static/css/automata.css")
        assert core_css.status_code == 200
        assert core_css.content == b"body{color:red}"
        self.check_detail_response(client.get("/legacy-files/files/hello.txt"), 404, "Not Found")
        for path in ("/legacy/docs", "/legacy/redoc", "/legacy/openapi.json", "/legacy/oauth2-redirect"):
            self.check_detail_response(client.get(path), 404, "Not Found")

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
        assert kept.status_code == 200
        assert kept.json() == {"path": "keep"}
        self.check_security_headers(kept)
        self.check_detail_response(client.get("/adopted/drop"), 404, "Not Found")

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
        assert mounted_response.status_code == 200
        assert mounted_response.content == b"legacy-file"
        self.check_security_headers(mounted_response)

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
        assert ordered.status_code == 200
        assert ordered.json() == {"which": "legacy"}
        self.check_security_headers(ordered)
