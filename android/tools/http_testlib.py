"""Shared typed helpers for HTTP contract and core concurrency tests."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx
from fastapi.responses import JSONResponse

if TYPE_CHECKING:
    from fastapi import FastAPI


@dataclass(frozen=True, slots=True)
class SerializerSlotResult:
    """Observed serialization and bypass-semaphore limits from one probe run."""

    max_serial: int
    max_media: int
    active_during: tuple[int, int]


_ETAG_HEX: frozenset[str] = frozenset("0123456789abcdef")
_ETAG_HEADERS: tuple[str, ...] = (
    "etag",
    "cache-control",
    "vary",
    "content-security-policy",
    "x-content-type-options",
)
_REJECTED_HEADERS: tuple[str, ...] = ("etag", "cache-control", "vary", "content-security-policy", "x-content-type-options")


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _is_strong_etag(value: str | None) -> bool:
    return (
        value is not None and len(value) == 66 and value[0] == '"' and value[-1] == '"' and all(char in _ETAG_HEX for char in value[1:-1])
    )


def _assert_cache_headers(response: httpx.Response, *, cache_control: str, vary: str, csp: str | None) -> None:
    _check(
        response.headers.get("cache-control") == cache_control,
        f"expected Cache-Control {cache_control!r}, got {response.headers.get('cache-control')!r}",
    )
    _check(response.headers.get("vary") == vary, f"expected Vary {vary!r}, got {response.headers.get('vary')!r}")
    _check(response.headers.get("x-content-type-options") == "nosniff", "expected X-Content-Type-Options: nosniff")
    if csp is not None:
        _check(response.headers.get("content-security-policy") == csp, "expected the configured CSP")


def assert_cacheable_etag(
    response: httpx.Response,
    *,
    status: int = 200,
    cache_control: str = "private, no-cache",
    vary: str = "Cookie",
    csp: str | None = None,
) -> str:
    """Assert a dynamic response has the contract ETag/cache/security headers; return the ETag."""
    _check(response.status_code == status, f"expected status {status}, got {response.status_code}")
    etag = response.headers.get("etag")
    if not isinstance(etag, str) or not _is_strong_etag(etag):
        message = f"expected a strong SHA-256 ETag, got {etag!r}"
        raise AssertionError(message)
    _assert_cache_headers(response, cache_control=cache_control, vary=vary, csp=csp)
    return etag


def assert_not_modified(
    response: httpx.Response,
    original: httpx.Response | None = None,
    *,
    etag: str | None = None,
    cache_control: str = "private, no-cache",
    vary: str = "Cookie",
    csp: str | None = None,
) -> None:
    """Assert a conditional GET returned 304 with validators/cache/security headers and no body."""
    _check(response.status_code == 304, f"expected 304, got {response.status_code}")
    _check(response.content == b"", "304 must not carry a body")
    _check("content-length" not in response.headers, "304 must not carry Content-Length")
    if original is not None:
        _check(original.status_code == 200, f"original response must be 200, got {original.status_code}")
        for header in _ETAG_HEADERS:
            _check(response.headers.get(header) == original.headers.get(header), f"304 header {header} differs from the 200 response")
        return
    actual = response.headers.get("etag")
    if etag is not None:
        _check(actual == etag, f"expected ETag {etag!r}, got {actual!r}")
    else:
        _check(_is_strong_etag(actual), f"expected a strong SHA-256 ETag, got {actual!r}")
    _assert_cache_headers(response, cache_control=cache_control, vary=vary, csp=csp)


def assert_not_cached(
    response: httpx.Response,
    status: int | None = None,
    *,
    cache_control: str = "no-store",
) -> None:
    """Assert a response stays out of the dynamic conditional/ETag policy."""
    if status is not None:
        _check(response.status_code == status, f"expected status {status}, got {response.status_code}")
    _check(
        response.headers.get("cache-control") == cache_control,
        f"expected Cache-Control {cache_control!r}, got {response.headers.get('cache-control')!r}",
    )
    _check("etag" not in response.headers, f"unexpected ETag {response.headers.get('etag')!r}")


def assert_rejected_headers(response: httpx.Response, status: int = 403) -> None:
    """Assert the baseline auth-short-circuit envelope carries no cache/security headers."""
    _check(response.status_code == status, f"expected status {status}, got {response.status_code}")
    for header in _REJECTED_HEADERS:
        _check(header not in response.headers, f"rejected response must not carry {header}")


def run_serializer_slot_probe(
    app: FastAPI,
    *,
    base_url: str,
    serial_path: str,
    media_path: str,
    media_slots: int = 3,
    cookies: dict[str, str] | None = None,
) -> SerializerSlotResult:
    """Exercise one serialized route and ``media_slots`` concurrent bypassed routes on ``app``.

    The app is expected to have the serializer installed as an inner middleware
    with bypass for ``media_path`` and ``media_slots`` semaphore slots. Adds the
    two probe routes to the app and checks that normal requests are exclusive
    while bypassed media requests overlap up to the configured limit.
    """
    serial_active = 0
    max_serial = 0
    media_active = 0
    max_media = 0
    serial_started = asyncio.Event()
    media_full = asyncio.Event()
    release = asyncio.Event()

    async def serial_handler() -> JSONResponse:
        nonlocal serial_active, max_serial
        serial_active += 1
        max_serial = max(max_serial, serial_active)
        serial_started.set()
        await release.wait()
        serial_active -= 1
        return JSONResponse({"ok": True})

    async def media_handler() -> JSONResponse:
        nonlocal media_active, max_media
        media_active += 1
        max_media = max(max_media, media_active)
        if media_active == media_slots:
            media_full.set()
        await release.wait()
        media_active -= 1
        return JSONResponse({"ok": True})

    app.add_api_route(serial_path, serial_handler, methods=["GET"])
    app.add_api_route(media_path, media_handler, methods=["GET"])

    async def exercise() -> SerializerSlotResult:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=base_url, cookies=cookies) as client:
            first = asyncio.create_task(client.get(serial_path))
            await asyncio.wait_for(serial_started.wait(), timeout=1.0)
            media = [asyncio.create_task(client.get(media_path)) for _ in range(media_slots)]
            await asyncio.wait_for(media_full.wait(), timeout=1.0)
            active_during = (serial_active, media_active)
            message = "serializer must admit the configured bypass slots alongside one serial request"
            _check(active_during == (1, media_slots), message)
            fourth = asyncio.create_task(client.get(media_path))
            second = asyncio.create_task(client.get(serial_path))
            await asyncio.sleep(0.02)
            message = "excess media and serial requests must wait while slots are full"
            _check((serial_active, media_active) == (1, media_slots), message)
            release.set()
            responses = await asyncio.gather(first, second, *media, fourth)
            message = "every probe request should answer 200"
            _check(all(response.status_code == 200 for response in responses), message)
            message = "serialized requests must stay exclusive and bypass slots must stay bounded"
            _check((max_serial, max_media) == (1, media_slots), message)
            return SerializerSlotResult(max_serial=max_serial, max_media=max_media, active_during=active_during)

    return asyncio.run(exercise())
