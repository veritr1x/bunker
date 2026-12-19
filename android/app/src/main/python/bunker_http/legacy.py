"""Explicit seam for mounting legacy FastAPI routes/apps under the new core.

This intentionally copies routes/handlers/state only; legacy middleware is
not adopted because auth/headers/cache/guard ordering belongs to the core
factory. Old callbacks receive the real FastAPI app so existing installers
(``bunker_ui.install(app)``, ``pages.install(app, ...)``) keep working.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, ParamSpec, TypeAlias, TypeVar

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.routing import Mount

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fastapi import APIRouter
    from starlette.routing import BaseRoute

__all__ = ["LegacyAdapter"]

P = ParamSpec("P")
R = TypeVar("R")
ASGIEndpoint: TypeAlias = Callable[[Request], Response | Awaitable[Response]]

_DOCS_NAMES = frozenset({"openapi", "swagger_ui_html", "swagger_ui_redirect", "redoc_html"})


def _docs_paths(source: FastAPI) -> frozenset[str]:
    """Built-in docs/OpenAPI paths derived from the legacy app's own URLs."""
    openapi_url: object = getattr(source, "openapi_url", None)
    docs_url: object = getattr(source, "docs_url", None)
    redoc_url: object = getattr(source, "redoc_url", None)
    oauth_redirect: object = getattr(source, "swagger_ui_oauth2_redirect_url", None)
    paths: set[str] = set()
    if isinstance(openapi_url, str) and openapi_url:
        paths.add(openapi_url)
        if isinstance(docs_url, str) and docs_url:
            paths.add(docs_url)
            # FastAPI exposes swagger_ui_oauth2_redirect_url, and also accepts
            # a docs-prefix-derived redirect path; include both candidates.
            paths.add(docs_url.rstrip("/") + "/oauth2-redirect")
            if isinstance(oauth_redirect, str) and oauth_redirect:
                paths.add(oauth_redirect)
        if isinstance(redoc_url, str) and redoc_url:
            paths.add(redoc_url)
    return frozenset(paths)


def _is_builtin_docs_route(route: BaseRoute, docs_paths: frozenset[str]) -> bool:
    path = getattr(route, "path", None)
    name = getattr(route, "name", None)
    return isinstance(path, str) and path in docs_paths and isinstance(name, str) and name in _DOCS_NAMES


class LegacyAdapter:
    """Composition helpers that mount old routes/callbacks into the new app."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app

    def include_router(self, router: APIRouter, *, prefix: str = "") -> None:
        self.app.include_router(router, prefix=prefix)

    def prepend_router(self, router: APIRouter) -> None:
        """Insert routes before existing ones (used by platform overrides)."""
        self.app.router.routes[0:0] = list(router.routes)

    def add_api_route(
        self,
        path: str,
        endpoint: Callable[P, R],
        *,
        methods: Iterable[str] | None = None,
    ) -> None:
        self.app.add_api_route(path, endpoint, methods=None if methods is None else list(methods))

    def add_route(
        self,
        path: str,
        endpoint: ASGIEndpoint,
        *,
        methods: Iterable[str] | None = None,
    ) -> None:
        self.app.router.add_route(path, endpoint, methods=None if methods is None else list(methods))

    def install(self, callback: Callable[[FastAPI], None]) -> None:
        """Run a legacy ``install(app)`` callback against the core app."""
        callback(self.app)

    def set_state(self, name: str, value: object) -> None:
        setattr(self.app.state, name, value)

    def adopt_state(self, source: FastAPI, fields: Iterable[str]) -> None:
        """Copy explicitly named ``app.state`` fields from a legacy app."""
        for name in fields:
            if hasattr(source.state, name):
                setattr(self.app.state, name, getattr(source.state, name))

    def share_state(self, source: FastAPI) -> None:
        """Alias the legacy app's ``state`` to the core app's state object.

        Legacy route factories often close over their original ``app.state``
        (for example Archive's ``summon_list``). After adoption both the core
        app and those closures observe the same mutable state object.
        """
        source.state = self.app.state

    def adopt_exception_handlers(self, source: FastAPI) -> None:
        for key, handler in source.exception_handlers.items():
            self.app.add_exception_handler(key, handler)

    def adopt_routes(
        self,
        source: FastAPI | APIRouter,
        *,
        prepend: bool = False,
        include_mounts: bool = False,
        exclude_paths: Iterable[str] = (),
    ) -> None:
        """Move routes from a legacy app/router into the core app.

        Built-in docs/OpenAPI routes of a legacy FastAPI app are dropped using
        that app's configured URLs. Static/custom mounts are skipped by default
        so core-owned static mounting is not duplicated; pass
        ``include_mounts=True`` to adopt them explicitly. ``exclude_paths``
        drops routes by exact path (e.g. a second-screen router's home
        redirect when mounted inside Pod Programs).
        """
        router = source.router if isinstance(source, FastAPI) else source
        routes: list[BaseRoute] = list(router.routes)
        if isinstance(source, FastAPI):
            docs_paths = _docs_paths(source)
            routes = [route for route in routes if not _is_builtin_docs_route(route, docs_paths)]
        if not include_mounts:
            routes = [route for route in routes if not isinstance(route, Mount)]
        excluded = frozenset(exclude_paths)
        if excluded:
            routes = [route for route in routes if getattr(route, "path", None) not in excluded]
        if prepend:
            self.app.router.routes[0:0] = routes
        else:
            self.app.router.routes.extend(routes)

    def adopt_legacy_app(
        self,
        source: FastAPI,
        *,
        state_fields: Iterable[str] = (),
        include_routes: bool = True,
        include_exception_handlers: bool = True,
        include_mounts: bool = False,
        prepend: bool = False,
        exclude_paths: Iterable[str] = (),
    ) -> None:
        """Adopt explicit state fields, routes/handlers, and share app state.

        ``state_fields`` copies the named initial values from the legacy app
        before the legacy app's ``state`` attribute is aliased to the core
        app's state object, so closures in adopted legacy routes see later
        core updates. Include every legacy state field those closures read.
        """
        self.adopt_state(source, state_fields)
        self.share_state(source)
        if include_routes:
            self.adopt_routes(source, prepend=prepend, include_mounts=include_mounts, exclude_paths=exclude_paths)
        if include_exception_handlers:
            self.adopt_exception_handlers(source)
