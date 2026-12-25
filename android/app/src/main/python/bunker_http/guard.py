"""Typed game-live guard: pause/resume/close semantics and restart context."""

from __future__ import annotations

import contextvars
import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, TypeAlias, TypedDict

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from .errors import error_response
from .state import app_served, mark_restart_devices

if TYPE_CHECKING:
    from fastapi import FastAPI, Request
    from fastapi.responses import Response
    from starlette.middleware.base import RequestResponseEndpoint
    from starlette.types import ASGIApp

    from .types import Translator

__all__ = [
    "RESTART_DEVICES",
    "GameControl",
    "GameGuard",
    "GameHooks",
    "GuardStatePayload",
    "GuardTexts",
    "changed_game",
    "install_guard",
    "restart_devices_requested",
]

LOGGER = logging.getLogger("bunker.http")
PathProvider: TypeAlias = Callable[[], Collection[str]]
EMPTY_PATHS: frozenset[str] = frozenset()

# Served to other devices, a CLOSES change cannot close the game on them: it
# asks every device to restart. A ContextVar keeps that per-request without a
# global read lock.
RESTART_DEVICES: contextvars.ContextVar[bool] = contextvars.ContextVar("bunker_http_restart_devices", default=False)


def _never_live() -> bool:
    return False


def _no_error() -> str:
    return ""


def _no_error_for_title(_title: bool) -> str:
    return ""


def _no_paths() -> Collection[str]:
    return EMPTY_PATHS


def _empty_registered_paths() -> set[str]:
    return set()


def restart_devices_requested() -> bool:
    """Whether the running game's devices were asked to restart."""
    return RESTART_DEVICES.get()


class GameControl(Protocol):
    """The host callbacks around a live game/server."""

    def live(self) -> bool: ...

    def close(self) -> str: ...

    def pause(self) -> str: ...

    def resume(self, title: bool) -> str: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class GameHooks:
    """Callable adapter implementing :class:`GameControl`."""

    live_fn: Callable[[], bool] = _never_live
    close_fn: Callable[[], str] = _no_error
    pause_fn: Callable[[], str] = _no_error
    resume_fn: Callable[[bool], str] = _no_error_for_title

    def live(self) -> bool:
        return self.live_fn()

    def close(self) -> str:
        return self.close_fn()

    def pause(self) -> str:
        return self.pause_fn()

    def resume(self, title: bool) -> str:
        return self.resume_fn(title)


@dataclass(frozen=True, slots=True, kw_only=True)
class GuardTexts:
    """Localized messages used after a guarded change."""

    t: Translator
    restart_devices_key: str = "pods.runtime.restart_devices"
    title_screen_key: str = "pods.runtime.title_screen"
    deploy_key: str = "pods.runtime.deploy"

    def restart_text(self) -> str:
        return self.t(self.restart_devices_key)

    def next_step(self, *, live: bool) -> str:
        if restart_devices_requested():
            return self.restart_text()
        if live:
            return self.t(self.title_screen_key)
        return self.t(self.deploy_key)


@dataclass(frozen=True, slots=True, kw_only=True)
class GameGuard:
    """Typed game-live guard configuration and behavior.

    ``safe_paths`` and ``closes_paths`` are refreshed per request so legacy
    callers can keep refreshable providers. Additional safe paths can be
    registered after app creation with :meth:`register_safe_paths` (e.g. by
    External Mods) without mutating a legacy global set; registered paths are
    unioned with the provider.
    """

    texts: GuardTexts
    control: GameControl = field(default_factory=GameHooks)
    safe_paths: PathProvider = _no_paths
    closes_paths: PathProvider = _no_paths
    logger: logging.Logger = LOGGER
    _registered_safe_paths: set[str] = field(default_factory=_empty_registered_paths, init=False, repr=False, compare=False)

    def register_safe_paths(self, *paths: str) -> None:
        """Register extra live-safe paths for subsequent requests."""
        self._registered_safe_paths.update(paths)

    def current_safe_paths(self) -> frozenset[str]:
        return frozenset(self.safe_paths()) | self._registered_safe_paths

    def is_safe_path(self, path: str) -> bool:
        return path in self.safe_paths() or path in self._registered_safe_paths

    def next_step(self) -> str:
        # Restart context (served CLOSES) short-circuits before probing the
        # game: an expensive or failing live() probe must not affect the
        # already-successful restart instruction.
        if restart_devices_requested():
            return self.texts.restart_text()
        return self.texts.next_step(live=self.control.live())


class GuardStatePayload(TypedDict):
    live: bool
    safe: list[str]


def changed_game(response: Response) -> bool:
    """Whether a change's response may have changed what the game loads."""
    if response.headers.get("x-bunker-unchanged"):
        return False
    if response.headers.get("x-bunker-keep-playing"):
        return False
    if response.status_code >= 400:
        return False
    return not (300 <= response.status_code < 400 and "error=" in response.headers.get("location", ""))


def add_state_route(app: FastAPI, guard: GameGuard, path: str = "/bunker/state") -> None:
    """Register ``GET /bunker/state`` for this guard."""

    def state() -> GuardStatePayload:
        return {"live": bool(guard.control.live()), "safe": sorted(guard.current_safe_paths())}

    # Pydantic takes typing.TypedDict as a response model only from Python 3.12.
    app.add_api_route(path, state, methods=["GET"], response_model=None)


class GameGuardMiddleware(BaseHTTPMiddleware):
    """Pause the game around mutations, close it locally for CLOSES paths."""

    def __init__(self, app: ASGIApp, *, guard: GameGuard, served: bool) -> None:
        super().__init__(app)
        self.guard = guard
        self.served = served

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        guard = self.guard
        if request.method in ("GET", "HEAD") or guard.is_safe_path(path) or not guard.control.live():
            return await call_next(request)
        if path in guard.closes_paths():
            if app_served(request.app, default=self.served):
                RESTART_DEVICES.set(True)
                mark_restart_devices(request)
            else:
                error = await run_in_threadpool(guard.control.close)
                if error:
                    return error_response(error, status_code=500)
                return await call_next(request)
        error = await run_in_threadpool(guard.control.pause)
        if error:
            return error_response(error, status_code=500)
        title = True  # a handler that fails part-way: the game loads the save again
        try:
            response = await call_next(request)
            title = changed_game(response)
            return response
        finally:
            error = await run_in_threadpool(guard.control.resume, title)
            if error:
                guard.logger.warning("The server did not start again beside the game: %s", error)


def install_guard(app: FastAPI, guard: GameGuard, *, served: bool = False) -> None:
    """Install a guard's state route and request middleware on an app."""
    add_state_route(app, guard)
    app.add_middleware(GameGuardMiddleware, guard=guard, served=served)
