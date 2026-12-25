"""Version the packaged UI once per server, including relative font and module URLs."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from bunker_http import static as static_core

if TYPE_CHECKING:
    from fastapi import FastAPI, Request, Response


def mount(app: FastAPI, web: Path | str, archive: Path | str | None = None) -> str:
    """Mount the versioned UI assets on the app and return their prefix."""
    return static_core.mount_versioned(app, Path(web), None if archive is None else Path(archive))


def is_static(request: Request) -> bool:
    """Whether the request targets the packaged static UI."""
    return static_core.is_static(request)


def cache_headers(request: Request, response: Response) -> None:
    """Only packaged assets and successful, explicitly cacheable media are reusable."""
    static_core.apply_cache_headers(request, response)
