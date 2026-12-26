"""Session/Host/Origin admission middleware for local and served modes."""

from __future__ import annotations

import ipaddress
import secrets
import socket
from enum import Enum
from typing import TYPE_CHECKING

from starlette.middleware.base import BaseHTTPMiddleware

from .config import LocalAuth, ServedAuth
from .errors import error_response
from .headers import apply_security_headers
from .state import RequestState, app_served, install_request_state
from .static import apply_cache_headers

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fastapi import Request, Response
    from starlette.middleware.base import RequestResponseEndpoint
    from starlette.types import ASGIApp

    from .config import AppConfig, AuthConfig, ErrorConfig

__all__ = ["AuthFailure", "admit_request", "known_host"]


class AuthFailure(Enum):
    SESSION_REQUIRED = "session_required"
    UNKNOWN_HOST = "unknown_host"
    INVALID_ORIGIN = "invalid_origin"


def known_host(host: str, names: Iterable[str] = ()) -> bool:
    """Whether a served page was asked for at this computer.

    Accepts IP literals (brackets/ports stripped), localhost, this machine's
    hostname/short name/``<short>.local``, and explicit ``--name`` values,
    case-insensitively and without a trailing dot. DNS-rebinding-looking
    names are not accepted.
    """
    name = (host[1:].split("]", maxsplit=1)[0] if host.startswith("[") else host.split(":", maxsplit=1)[0]).lower().rstrip(".")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        own = socket.gethostname().lower()
        short = own.split(".")[0]
        return name in {"localhost", own, short, short + ".local", *(n.lower() for n in names)}
    return True


def _token_matches(candidate: str, token: str) -> bool:
    """Constant-time compare that treats malformed/non-ASCII cookies as mismatch."""
    try:
        return secrets.compare_digest(candidate.encode("utf-8"), token.encode("utf-8"))
    except UnicodeError:
        return False


def admit_request(request: Request, auth: AuthConfig) -> AuthFailure | None:
    """Admission checks in load-bearing order: Host/cookie, then Origin."""
    host = request.headers.get("host", "")
    if isinstance(auth, LocalAuth):
        if host != auth.origin.removeprefix("http://") or not _token_matches(request.cookies.get(auth.cookie_name, ""), auth.token):
            return AuthFailure.SESSION_REQUIRED
        here = auth.origin
    else:
        if not known_host(host, auth.names):
            return AuthFailure.UNKNOWN_HOST
        here = "http://" + host
    if auth.check_origin and request.method not in ("GET", "HEAD") and request.headers.get("origin") not in (None, here):
        return AuthFailure.INVALID_ORIGIN
    return None


def _error_key(failure: AuthFailure, errors: ErrorConfig) -> str:
    if failure is AuthFailure.SESSION_REQUIRED:
        return errors.private_session_required_key
    if failure is AuthFailure.UNKNOWN_HOST:
        return errors.unknown_host_key
    return errors.invalid_origin_key


class SessionMiddleware(BaseHTTPMiddleware):
    """Admission, typed request-state installation, and rejection envelopes."""

    def __init__(self, app: ASGIApp, *, config: AppConfig, static_prefix: str) -> None:
        super().__init__(app)
        self.config = config
        self.static_prefix = static_prefix

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        config = self.config
        failure = admit_request(request, config.auth)
        if failure is not None:
            response = error_response(config.errors.t(_error_key(failure, config.errors)), status_code=403)
            if config.auth.headers_on_rejection:
                apply_cache_headers(request, response, static_prefix=self.static_prefix, cache=config.cache)
                apply_security_headers(response, config.security)
            return response
        state = RequestState(
            static_prefix=self.static_prefix,
            served=app_served(request.app, default=isinstance(config.auth, ServedAuth)),
            visual=config.request_state.visual(request),
            guard=config.guard,
        )
        install_request_state(request, state, mirror_legacy=config.request_state.mirror_legacy_attributes)
        return await call_next(request)
