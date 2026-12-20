"""Typed configuration for the shared HTTP core."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, TypeAlias

from .state import DEFAULT_REQUEST_STATE_CONFIG, RequestStateConfig

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from fastapi import FastAPI

    from .guard import GameGuard
    from .middleware import InnerMiddlewareFactory
    from .types import Translator

PODS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
)
ARCHIVE_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self' blob:; media-src 'self'; frame-ancestors 'none'; "
    "form-action 'self'; base-uri 'none'"
)

DEFAULT_MEDIA_PREFIXES: tuple[str, ...] = ("/media/", "/program-art/", "/decks/portrait/", "/decks/icon/")
DEFAULT_MEDIA_EXACT_PATHS: tuple[str, ...] = ("/patcher/calendar/art",)

__all__ = [
    "ARCHIVE_CSP",
    "DEFAULT_CACHE_CONFIG",
    "DEFAULT_MEDIA_EXACT_PATHS",
    "DEFAULT_MEDIA_PREFIXES",
    "DEFAULT_STATIC_CONFIG",
    "PODS_CSP",
    "AppConfig",
    "AppMode",
    "AuthConfig",
    "AuthOptions",
    "CacheConfig",
    "ErrorConfig",
    "LocalAuth",
    "SecurityConfig",
    "ServedAuth",
    "StaticConfig",
]


class AppMode(StrEnum):
    LOCAL = "local"
    SERVED = "served"


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthOptions:
    check_origin: bool = True
    # Baseline auth short-circuits have no CSP/nosniff/cache headers. Keep
    # that default; hardening can opt in explicitly.
    headers_on_rejection: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalAuth(AuthOptions):
    """Exact Host authority and constant-time private cookie compare."""

    origin: str
    cookie_name: str
    token: str

    @property
    def mode(self) -> AppMode:
        return AppMode.LOCAL

    @classmethod
    def for_origin(
        cls,
        *,
        origin: str,
        cookie_name: str,
        token: str,
        check_origin: bool = True,
        headers_on_rejection: bool = False,
    ) -> LocalAuth:
        return cls(
            origin=origin,
            cookie_name=cookie_name,
            token=token,
            check_origin=check_origin,
            headers_on_rejection=headers_on_rejection,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ServedAuth(AuthOptions):
    """Trusted-host admission without a cookie (desktop --listen mode)."""

    names: tuple[str, ...] = ()

    @property
    def mode(self) -> AppMode:
        return AppMode.SERVED

    @classmethod
    def for_names(
        cls,
        *,
        names: Iterable[str] = (),
        check_origin: bool = True,
        headers_on_rejection: bool = False,
    ) -> ServedAuth:
        return cls(
            names=tuple(names),
            check_origin=check_origin,
            headers_on_rejection=headers_on_rejection,
        )


AuthConfig: TypeAlias = LocalAuth | ServedAuth


@dataclass(frozen=True, slots=True, kw_only=True)
class SecurityConfig:
    csp: str
    content_type_options: str = "nosniff"


@dataclass(frozen=True, slots=True, kw_only=True)
class CacheConfig:
    """Cache-control policy for static mounts, media, and dynamic responses."""

    media_prefixes: tuple[str, ...] = DEFAULT_MEDIA_PREFIXES
    media_exact_paths: tuple[str, ...] = DEFAULT_MEDIA_EXACT_PATHS
    versioned_cache_control: str = "private, max-age=31536000, immutable"
    legacy_cache_control: str = "private, no-cache"
    no_store: str = "no-store"
    woff2_content_type: str = "font/woff2"


DEFAULT_CACHE_CONFIG = CacheConfig()


@dataclass(frozen=True, slots=True, kw_only=True)
class StaticConfig:
    """Static trees to mount; versioned prefix is computed from their contents."""

    web_root: Path | None = None
    archive_root: Path | None = None
    mount_legacy: bool = True


DEFAULT_STATIC_CONFIG = StaticConfig()


@dataclass(frozen=True, slots=True, kw_only=True)
class ErrorConfig:
    """Error text provider, translation keys, and unhandled-error behavior."""

    t: Translator
    catch_unhandled: bool = False
    private_session_required_key: str = "common.private_session_required"
    unknown_host_key: str = "common.unknown_host"
    invalid_origin_key: str = "common.invalid_origin"


@dataclass(frozen=True, slots=True, kw_only=True)
class AppConfig:
    """Everything the shared app factory needs to compose an app."""

    name: str
    auth: AuthConfig
    security: SecurityConfig
    errors: ErrorConfig
    cache: CacheConfig = DEFAULT_CACHE_CONFIG
    static: StaticConfig = DEFAULT_STATIC_CONFIG
    request_state: RequestStateConfig = DEFAULT_REQUEST_STATE_CONFIG
    guard: GameGuard | None = None
    # Optional factory-time hook replacing the default guard installation (used
    # by the Android runtime so desktop guard wrappers still compose around it).
    guard_installer: Callable[[FastAPI], None] | None = None
    # Post-auth/pre-route middleware in request order (outermost first). They
    # run after Session/ErrorHandling/ResponseHeaders and before GameGuard and
    # routes; see bunker_http.middleware for factories.
    inner_middleware: tuple[InnerMiddlewareFactory, ...] = ()

    @property
    def served(self) -> bool:
        return self.auth.mode is AppMode.SERVED
