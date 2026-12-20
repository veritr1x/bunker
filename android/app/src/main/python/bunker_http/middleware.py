"""Typed inner-middleware seam for post-auth/pre-route request hooks.

Inner middleware runs inside the auth, error-envelope, and response-header
middleware, but outside the game guard and routes. Configure it through
``AppConfig.inner_middleware`` so the composition stays in ``AppFactory``
without mutating ``app.user_middleware`` after construction.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeAlias

from fastapi import Request
from fastapi.responses import Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp

__all__ = [
    "DispatchFunction",
    "InnerMiddlewareFactory",
    "middleware_from_dispatch",
    "reload_middleware",
    "serialize_requests",
]

InnerMiddlewareFactory: TypeAlias = Callable[[ASGIApp], ASGIApp]
DispatchFunction: TypeAlias = Callable[[Request, RequestResponseEndpoint], Awaitable[Response]]


class _DispatchMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, dispatch: DispatchFunction) -> None:
        super().__init__(app, dispatch=dispatch)


def middleware_from_dispatch(dispatch: DispatchFunction) -> InnerMiddlewareFactory:
    """Wrap a request/response dispatch hook in a Starlette middleware factory."""

    def factory(app: ASGIApp) -> ASGIApp:
        return _DispatchMiddleware(app, dispatch=dispatch)

    return factory


def reload_middleware(
    *,
    skip: Callable[[Request], bool],
    reload: Callable[[], None],
    on_error: Callable[[Exception], None] | None = None,
) -> InnerMiddlewareFactory:
    """Reload process-global text/pack state on requests not matched by ``skip``.

    Shared by Pod Programs, the second screen, and the Archive: static requests
    are skipped and a failed reload never prevents a page from being served. When
    ``on_error`` is given it receives the exception (typically to log a warning);
    without it reload errors are ignored deliberately.
    """

    async def dispatch(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not skip(request):
            try:
                reload()
            except Exception as exc:  # noqa: BLE001 - intentionally swallow reload failures per contract so pages still serve
                if on_error is not None:
                    on_error(exc)
        return await call_next(request)

    return middleware_from_dispatch(dispatch)


class _SerializingMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        bypass: Callable[[Request], bool] | None = None,
        bypass_slots: int | None = None,
    ) -> None:
        super().__init__(app)
        self._lock = asyncio.Lock()
        self._bypass = bypass
        self._slots: asyncio.Semaphore | None = None if bypass_slots is None else asyncio.Semaphore(bypass_slots)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if self._bypass is not None and self._bypass(request):
            if self._slots is None:
                return await call_next(request)
            async with self._slots:
                return await call_next(request)
        async with self._lock:
            return await call_next(request)


def serialize_requests(
    *,
    bypass: Callable[[Request], bool] | None = None,
    bypass_slots: int | None = None,
) -> InnerMiddlewareFactory:
    """Opt-in temporary request serializer for Phase 4 migration only.

    Legacy Pod Programs serializes requests because process-global mutable state
    (``android_runtime.cli()`` mutates ``sys.argv``/stdout/stderr and
    ``bunker_text`` reloads/uses module globals) is not concurrency safe. This
    factory exists so migrated apps can keep that serialization inside the
    core middleware order until Phase 5 replaces it with a per-save mutation
    queue. It is never installed by default and must not become a core-wide
    lock.

    Requests for which ``bypass(request)`` is true skip the exclusive lock. When
    ``bypass_slots`` is given, up to that many bypassed requests may run at
    once through a shared semaphore (baseline Pod Programs used three slots for
    media/static GET/HEAD requests); otherwise they are unbounded. To match
    baseline ordering, configure the serializer as the first/outermost inner
    middleware so it encloses language reload and editor shortcut hooks.
    """

    if bypass_slots is not None and bypass_slots < 1:
        message = "bypass_slots must be at least 1 when set"
        raise ValueError(message)

    def factory(app: ASGIApp) -> ASGIApp:
        return _SerializingMiddleware(app, bypass=bypass, bypass_slots=bypass_slots)

    return factory
