"""Security headers and response post-processing middleware."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.middleware.base import BaseHTTPMiddleware

from .static import apply_cache_headers

if TYPE_CHECKING:
    from fastapi import Request, Response
    from starlette.middleware.base import RequestResponseEndpoint
    from starlette.types import ASGIApp

    from .config import CacheConfig, SecurityConfig

__all__ = ["ResponseHeadersMiddleware", "apply_security_headers"]


def apply_security_headers(response: Response, config: SecurityConfig) -> None:
    """Apply the configured security headers to a response."""
    response.headers["X-Content-Type-Options"] = config.content_type_options
    response.headers["Content-Security-Policy"] = config.csp


class ResponseHeadersMiddleware(BaseHTTPMiddleware):
    """Apply cache policy and security headers to handled responses."""

    def __init__(self, app: ASGIApp, *, static_prefix: str, cache: CacheConfig, security: SecurityConfig) -> None:
        super().__init__(app)
        self.static_prefix = static_prefix
        self.cache = cache
        self.security = security

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        apply_cache_headers(request, response, static_prefix=self.static_prefix, cache=self.cache)
        apply_security_headers(response, self.security)
        return response
