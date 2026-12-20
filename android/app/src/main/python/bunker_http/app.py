"""App factory and explicit middleware composition for the shared HTTP core."""

from __future__ import annotations

from typing import TYPE_CHECKING, ParamSpec, TypeVar

from fastapi import FastAPI

from .auth import SessionMiddleware
from .errors import ErrorHandlingMiddleware
from .guard import install_guard
from .headers import ResponseHeadersMiddleware
from .legacy import LegacyAdapter
from .static import configure_static

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from fastapi import APIRouter

    from .config import AppConfig
    from .legacy import ASGIEndpoint

__all__ = ["AppFactory", "create_app"]

P = ParamSpec("P")
R = TypeVar("R")
_NO_GUARD_MESSAGE = "No game guard is configured for this app"


class AppFactory:
    """Build a FastAPI app with the shared core surrounding legacy/new routes.

    Request order, outermost to innermost::

        SessionMiddleware (Host/cookie/Origin + typed request state)
        ErrorHandlingMiddleware (optional unhandled-exception 500 envelope)
        ResponseHeadersMiddleware (cache policy + CSP/nosniff)
        Inner middleware (``config.inner_middleware``, in configured order)
        GameGuardMiddleware (optional live-game pause/close guard)
        route handlers / static mounts

    Inner middleware is the typed post-auth/pre-route seam: auth rejections
    never run it, early responses still pass through ResponseHeaders, and an
    early response bypasses GameGuard just like a baseline editor shortcut.
    Rejections from SessionMiddleware and unhandled 500 envelopes from
    ErrorHandlingMiddleware bypass ResponseHeadersMiddleware, matching the
    baseline quirks. Handled HTTPException/validation/guard responses pass
    through it.
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        app = FastAPI(title=config.name, docs_url=None, redoc_url=None, openapi_url=None)
        self.app = app
        self.legacy = LegacyAdapter(app)
        self.static_prefix = configure_static(app, config.static)
        app.state.served = config.served
        # Added inner-to-outer: Starlette prepends each middleware, so the
        # order above is the request order. Inner middleware sits between
        # ResponseHeaders and GameGuard while staying inside auth/errors.
        if config.guard is not None:
            if config.guard_installer is not None:
                app.state.game_guard = config.guard
                config.guard_installer(app)
            else:
                install_guard(app, config.guard, served=config.served)
        for factory in reversed(config.inner_middleware):
            app.add_middleware(factory)
        app.add_middleware(
            ResponseHeadersMiddleware,
            static_prefix=self.static_prefix,
            cache=config.cache,
            security=config.security,
        )
        app.add_middleware(ErrorHandlingMiddleware, catch_unhandled=config.errors.catch_unhandled)
        app.add_middleware(SessionMiddleware, config=config, static_prefix=self.static_prefix)

    def include_router(self, router: APIRouter, *, prefix: str = "") -> None:
        self.legacy.include_router(router, prefix=prefix)

    def prepend_router(self, router: APIRouter) -> None:
        self.legacy.prepend_router(router)

    def add_api_route(
        self,
        path: str,
        endpoint: Callable[P, R],
        *,
        methods: Iterable[str] | None = None,
    ) -> None:
        self.legacy.add_api_route(path, endpoint, methods=methods)

    def add_route(
        self,
        path: str,
        endpoint: ASGIEndpoint,
        *,
        methods: Iterable[str] | None = None,
    ) -> None:
        self.legacy.add_route(path, endpoint, methods=methods)

    def install(self, callback: Callable[[FastAPI], None]) -> None:
        """Run a legacy ``install(app)`` callback against the core app."""
        self.legacy.install(callback)

    def set_state(self, name: str, value: object) -> None:
        """Set a legacy-compatible ``app.state`` field on the composed app."""
        self.legacy.set_state(name, value)

    def register_safe_paths(self, *paths: str) -> None:
        """Register additional live-safe paths on the configured game guard."""
        if self.config.guard is None:
            raise RuntimeError(_NO_GUARD_MESSAGE)
        self.config.guard.register_safe_paths(*paths)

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
        self.legacy.adopt_legacy_app(
            source,
            state_fields=state_fields,
            include_routes=include_routes,
            include_exception_handlers=include_exception_handlers,
            include_mounts=include_mounts,
            prepend=prepend,
            exclude_paths=exclude_paths,
        )

    def build(self) -> FastAPI:
        return self.app


def create_app(config: AppConfig) -> FastAPI:
    """Convenience wrapper returning the composed FastAPI app."""
    return AppFactory(config).build()
