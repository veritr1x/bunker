"""Shared, strictly typed Python HTTP core for Bunker's local/served apps."""

from __future__ import annotations

from .app import AppFactory, create_app
from .auth import AuthFailure, admit_request, known_host
from .caching import conditional_get
from .config import (
    ARCHIVE_CSP,
    DEFAULT_CACHE_CONFIG,
    DEFAULT_MEDIA_EXACT_PATHS,
    DEFAULT_MEDIA_PREFIXES,
    DEFAULT_STATIC_CONFIG,
    PODS_CSP,
    AppConfig,
    AppMode,
    AuthConfig,
    AuthOptions,
    CacheConfig,
    ErrorConfig,
    LocalAuth,
    SecurityConfig,
    ServedAuth,
    StaticConfig,
)
from .errors import ErrorPayload, error_response
from .guard import (
    RESTART_DEVICES,
    GameControl,
    GameGuard,
    GameHooks,
    GuardStatePayload,
    GuardTexts,
    changed_game,
    install_guard,
    restart_devices_requested,
)
from .headers import ResponseHeadersMiddleware, apply_security_headers
from .legacy import LegacyAdapter
from .middleware import (
    DispatchFunction,
    InnerMiddlewareFactory,
    middleware_from_dispatch,
    reload_middleware,
    serialize_requests,
)
from .state import RequestState, RequestStateConfig, find_request_state, request_state
from .static import (
    apply_cache_headers,
    compute_static_prefix,
    configure_static,
    is_static,
    mount_legacy,
    mount_versioned,
)
from .types import JsonObject, JsonValue, Translator

__all__ = [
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
]
