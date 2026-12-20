"""Pods-style JSON error envelopes and unhandled-exception middleware."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

if TYPE_CHECKING:
    from fastapi import Request
    from fastapi.responses import Response
    from starlette.middleware.base import RequestResponseEndpoint
    from starlette.types import ASGIApp

__all__ = ["ErrorPayload", "error_response"]


class ErrorPayload(TypedDict):
    ok: bool
    error: str


def error_response(error: str, *, status_code: int = 500) -> JSONResponse:
    """The shared ``{"ok": false, "error": ...}`` JSON envelope."""
    payload: ErrorPayload = {"ok": False, "error": error}
    return JSONResponse(payload, status_code=status_code)


class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    """Convert unhandled route/middleware exceptions to the Pods 500 envelope.

    When disabled (Archive/second-screen baseline), exceptions propagate to
    FastAPI's normal server-error handling. The middleware sits inside auth
    and outside response headers, matching the legacy Pods quirk that this
    catch-all 500 has no CSP/cache headers.
    """

    def __init__(self, app: ASGIApp, *, catch_unhandled: bool) -> None:
        super().__init__(app)
        self.catch_unhandled = catch_unhandled

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:
            if not self.catch_unhandled:
                raise
            return error_response(str(exc), status_code=500)
