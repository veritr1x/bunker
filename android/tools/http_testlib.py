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


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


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
