"""Content-addressed static mounts and cache policy shared by all apps."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi.staticfiles import StaticFiles

from .config import DEFAULT_CACHE_CONFIG
from .state import find_request_state

if TYPE_CHECKING:
    from fastapi import FastAPI, Request, Response

    from .config import CacheConfig, StaticConfig

__all__ = [
    "apply_cache_headers",
    "compute_static_prefix",
    "configure_static",
    "is_static",
    "mount_legacy",
    "mount_versioned",
]

STATIC_PATHS: tuple[str, ...] = ("/static/", "/archive-static/")


def _roots(web: Path, archive: Path | None) -> dict[str, Path]:
    roots = {"/static": Path(web)}
    if archive is not None:
        roots["/archive-static"] = Path(archive)
    return roots


_digests: dict[Path, tuple[tuple[int, int], bytes]] = {}
# How old a file must be before its time stamp is trusted to show a later change (file clocks tick coarsely).
_SETTLED_NS = 2_000_000_000


def _file_digest(path: Path) -> bytes:
    """Return the SHA-256 of a packaged file, read once while its size and time stay as they are.

    The phone builds its app again at every opening of Pod Programs, and reading every file of the pages
    was a third of that.
    """
    stat = path.stat()
    stamp = stat.st_size, stat.st_mtime_ns
    kept = _digests.get(path)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    digest = hashlib.sha256(path.read_bytes()).digest()
    # A file written a moment ago can be written again with the same size inside one tick of the file
    # clock, and would then look unchanged. Such a file is read again next time rather than remembered.
    if time.time_ns() - stat.st_mtime_ns > _SETTLED_NS:
        _digests[path] = stamp, digest
    else:
        _digests.pop(path, None)
    return digest


def compute_static_prefix(web: Path | str, archive: Path | str | None = None) -> str:
    """Digest the packaged UI trees into the shared ``/ui/<prefix>`` URL."""
    roots = _roots(Path(web), None if archive is None else Path(archive))
    digest = hashlib.sha256()
    for route, root in roots.items():
        digest.update(route.encode())
        for path in sorted(root.rglob("*")):
            if path.is_file():
                digest.update(path.relative_to(root).as_posix().encode())
                digest.update(_file_digest(path))
    return "/ui/" + digest.hexdigest()[:16]


def mount_versioned(app: FastAPI, web: Path | str, archive: Path | str | None = None) -> str:
    """Mount versioned copies of the web (and archive) static trees."""
    web_root = Path(web)
    archive_root = None if archive is None else Path(archive)
    roots = _roots(web_root, archive_root)
    prefix = compute_static_prefix(web_root, archive_root)
    for route, root in roots.items():
        app.mount(prefix + route, StaticFiles(directory=str(root)))
    app.state.static_prefix = prefix
    return prefix


def mount_legacy(app: FastAPI, web: Path | str, archive: Path | str | None = None) -> None:
    """Mount the legacy unversioned ``/static`` (and ``/archive-static``) routes."""
    web_root = Path(web)
    archive_root = None if archive is None else Path(archive)
    app.mount("/static", StaticFiles(directory=str(web_root)), name="static")
    if archive_root is not None:
        app.mount("/archive-static", StaticFiles(directory=str(archive_root)), name="archive-static")


def configure_static(app: FastAPI, config: StaticConfig) -> str:
    """Mount all configured static trees and return the versioned prefix."""
    if config.web_root is None:
        app.state.static_prefix = ""
        return ""
    prefix = mount_versioned(app, config.web_root, config.archive_root)
    if config.mount_legacy:
        mount_legacy(app, config.web_root, config.archive_root)
    return prefix


def resolve_static_prefix(request: Request) -> str:
    state = find_request_state(request)
    if state is not None and state.static_prefix:
        return state.static_prefix
    prefix: object = getattr(request.app.state, "static_prefix", "")
    return prefix if isinstance(prefix, str) else ""


def is_static_path(path: str, prefix: str) -> bool:
    return path.removeprefix(prefix).startswith(STATIC_PATHS)


def is_static(request: Request, prefix: str | None = None) -> bool:
    """Whether the request path is under the packaged static prefix."""
    resolved = resolve_static_prefix(request) if prefix is None else prefix
    return is_static_path(request.url.path, resolved)


def apply_cache_headers(
    request: Request,
    response: Response,
    *,
    static_prefix: str | None = None,
    cache: CacheConfig | None = None,
) -> None:
    """Only packaged assets and successful explicitly cacheable media are reusable."""
    policy = DEFAULT_CACHE_CONFIG if cache is None else cache
    path = request.url.path
    if request.method in ("GET", "HEAD") and response.status_code in (200, 206, 304):
        prefix = resolve_static_prefix(request) if static_prefix is None else static_prefix
        if is_static_path(path, prefix):
            versioned = bool(prefix) and path.startswith(prefix + "/")
            response.headers["Cache-Control"] = policy.versioned_cache_control if versioned else policy.legacy_cache_control
            if path.endswith(".woff2") and response.status_code != 304:
                response.headers["Content-Type"] = policy.woff2_content_type
            elif path.endswith((".js", ".mjs")) and response.status_code != 304:
                # Windows can supply a different MIME type through its registry.
                response.headers["Content-Type"] = "text/javascript; charset=utf-8"
            return
        if (path.startswith(policy.media_prefixes) or path in policy.media_exact_paths) and response.headers.get(
            "Cache-Control", ""
        ).startswith("private,"):
            return
    response.headers["Cache-Control"] = policy.no_store
