"""Opt-in conditional GET/HEAD support for safe dynamic read-only responses."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, cast

from fastapi import Request

if TYPE_CHECKING:
    from collections.abc import Callable

    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from .middleware import InnerMiddlewareFactory

__all__ = ["conditional_get"]

_IF_NONE_MATCH = "if-none-match"


def _has_header(headers: list[tuple[bytes, bytes]], name: bytes) -> bool:
    return any(key.lower() == name for key, _ in headers)


def _set_header(headers: list[tuple[bytes, bytes]], name: str, value: str) -> list[tuple[bytes, bytes]]:
    key = name.lower().encode("latin-1")
    kept = [(header, existing) for header, existing in headers if header.lower() != key]
    kept.append((key, value.encode("latin-1")))
    return kept


def _append_vary(headers: list[tuple[bytes, bytes]], vary: str) -> list[tuple[bytes, bytes]]:
    wanted = [part.strip() for part in vary.split(",") if part.strip()]
    existing: list[str] = []
    rest: list[tuple[bytes, bytes]] = []
    for key, value in headers:
        if key.lower() == b"vary":
            existing.extend(part.strip() for part in value.decode("latin-1").split(",") if part.strip())
        else:
            rest.append((key, value))
    tokens = list(dict.fromkeys([*existing, *wanted]))
    if tokens:
        rest.append((b"vary", ", ".join(tokens).encode("latin-1")))
    return rest


def _etag_for(body: bytes) -> str:
    return '"' + hashlib.sha256(body).hexdigest() + '"'


def _normalized(tag: str) -> str:
    tag = tag.strip()
    return tag[2:].strip() if tag.startswith("W/") else tag


def _if_none_match(request: Request, etag: str) -> bool:
    values = request.headers.getlist(_IF_NONE_MATCH)
    if not values:
        return False
    current = _normalized(etag)
    for value in values:
        for candidate in value.split(","):
            candidate = candidate.strip()
            if candidate == "*" or _normalized(candidate) == current:
                return True
    return False


class _ConditionalGetMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        eligible: Callable[[Request], bool],
        cache_control: str,
        vary: str,
        max_body_bytes: int,
    ) -> None:
        self.app = app
        self.eligible = eligible
        self.cache_control = cache_control
        self.vary = vary
        self.max_body_bytes = max_body_bytes

    async def _send_final(
        self,
        request: Request,
        headers: list[tuple[bytes, bytes]],
        body: bytes,
        send: Send,
    ) -> None:
        etag = _etag_for(body)
        encoded = _set_header(headers, "ETag", etag)
        encoded = _set_header(encoded, "Cache-Control", self.cache_control)
        encoded = _append_vary(encoded, self.vary)
        if _if_none_match(request, etag):
            not_modified = [(key, value) for key, value in encoded if key.lower() not in (b"content-length", b"transfer-encoding")]
            await send({"type": "http.response.start", "status": 304, "headers": not_modified})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            return
        await send({"type": "http.response.start", "status": 200, "headers": encoded})
        payload = b"" if request.method == "HEAD" else body
        await send({"type": "http.response.body", "body": payload, "more_body": False})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        if request.method not in ("GET", "HEAD") or not self.eligible(request):
            await self.app(scope, receive, send)
            return

        start: Message | None = None
        headers: list[tuple[bytes, bytes]] = []
        chunks: list[bytes] = []
        size = 0
        passthrough = False

        async def buffered_send(message: Message) -> None:
            nonlocal start, headers, passthrough, size
            message_type = message.get("type")
            if message_type == "http.response.start":
                if passthrough:
                    await send(message)
                    return
                status = cast("int", message.get("status", 0))
                raw_headers = cast("list[tuple[bytes, bytes]]", message.get("headers", []))
                if (
                    status != 200
                    or _has_header(raw_headers, b"etag")
                    or _has_header(raw_headers, b"cache-control")
                    or _has_header(raw_headers, b"content-disposition")
                ):
                    passthrough = True
                    await send(message)
                    return
                start = message
                headers = list(raw_headers)
                return
            if message_type == "http.response.body":
                if passthrough:
                    await send(message)
                    return
                if start is None:
                    await send(message)
                    return
                body = cast("bytes", message.get("body", b""))
                more = bool(message.get("more_body", False))
                if size + len(body) > self.max_body_bytes:
                    passthrough = True
                    await send(start)
                    for chunk in chunks:
                        await send({"type": "http.response.body", "body": chunk, "more_body": True})
                    chunks.clear()
                    await send(message)
                    return
                chunks.append(body)
                size += len(body)
                if more:
                    return
                await self._send_final(request, headers, b"".join(chunks), send)
                start = None
                return
            await send(message)

        await self.app(scope, receive, buffered_send)


def conditional_get(
    *,
    eligible: Callable[[Request], bool],
    cache_control: str = "private, no-cache",
    vary: str = "Cookie",
    max_body_bytes: int = 8 * 1024 * 1024,
) -> InnerMiddlewareFactory:
    """Add deterministic body ETags and conditional 304s to selected safe GET/HEAD routes.

    Runs inside the auth/error/response-header band. Only successful ``200``
    GET/HEAD responses whose paths ``eligible`` accepts are buffered; responses
    that already carry ``Cache-Control``/``ETag``/``Content-Disposition`` (static,
    media, files, explicit no-store) and non-200 (redirects, errors, mutations)
    pass through unchanged. A matched ``If-None-Match`` returns an empty 304
    keeping the ETag, cache policy, ``Vary`` and outer security headers.
    """
    if max_body_bytes < 1:
        message = "max_body_bytes must be at least 1"
        raise ValueError(message)

    def factory(app: ASGIApp) -> ASGIApp:
        return _ConditionalGetMiddleware(
            app,
            eligible=eligible,
            cache_control=cache_control,
            vary=vary,
            max_body_bytes=max_body_bytes,
        )

    return factory
