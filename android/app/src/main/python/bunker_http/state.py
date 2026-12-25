"""Typed request state stored alongside Starlette's dynamic ``request.state``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeAlias

from fastapi import Request

if TYPE_CHECKING:
    from .guard import GameGuard

__all__ = ["RequestState", "RequestStateConfig", "find_request_state", "request_state"]

VisualStateHook: TypeAlias = Callable[[Request], bool]
STATE_KEY = "bunker_http.state"
_NO_GUARD_MESSAGE = "No game guard is configured for this request"
_STATE_MISSING_MESSAGE = "bunker_http request state is not installed"


def _always_visual(_request: Request) -> bool:
    return True


def app_served(app: object, *, default: bool = False) -> bool:
    """Read the current ``app.state.served`` flag, falling back to config.

    Legacy wrappers and tests toggle ``app.state.served`` after app creation;
    the guard and request state follow that value per request while auth mode
    remains fixed by ``AppConfig.auth``.
    """
    state: object = getattr(app, "state", None)
    value: object = getattr(state, "served", default)
    return bool(value)


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestStateConfig:
    """How per-request state is computed and mirrored onto legacy attributes."""

    visual: VisualStateHook = _always_visual
    mirror_legacy_attributes: bool = True


DEFAULT_REQUEST_STATE_CONFIG = RequestStateConfig()


@dataclass(slots=True)
class RequestState:
    """Core request fields the HTTP layer owns.

    Kept in ``request.scope`` under ``STATE_KEY`` so route adapters do not
    depend on untyped arbitrary attributes. When legacy compatibility is on,
    the same fields are mirrored onto ``request.state`` for old routes.
    """

    static_prefix: str = ""
    served: bool = False
    visual: bool = True
    restart_devices: bool = False
    guard: GameGuard | None = None
    mirror_legacy: bool = True

    def next_step(self) -> str:
        """Localized next-step text from the configured game guard."""
        if self.guard is None:
            raise RuntimeError(_NO_GUARD_MESSAGE)
        return self.guard.next_step()


def find_request_state(request: Request) -> RequestState | None:
    """Return the RequestState installed on this request, if any."""
    value = request.scope.get(STATE_KEY)
    return value if isinstance(value, RequestState) else None


def request_state(request: Request) -> RequestState:
    """Return this request's RequestState, or fail if it is missing."""
    state = find_request_state(request)
    if state is None:
        raise RuntimeError(_STATE_MISSING_MESSAGE)
    return state


def sync_legacy_state(request: Request, state: RequestState) -> None:
    """Mirror core fields onto legacy ``request.state`` attributes."""
    request.state.static_prefix = state.static_prefix
    request.state.served = state.served
    request.state.visual = state.visual
    request.state.restart_devices = state.restart_devices


def install_request_state(request: Request, state: RequestState, *, mirror_legacy: bool = True) -> None:
    state.mirror_legacy = mirror_legacy
    request.scope[STATE_KEY] = state
    if mirror_legacy:
        sync_legacy_state(request, state)


def mark_restart_devices(request: Request) -> None:
    state = find_request_state(request)
    if state is not None:
        state.restart_devices = True
        if not state.mirror_legacy:
            return
    request.state.restart_devices = True
