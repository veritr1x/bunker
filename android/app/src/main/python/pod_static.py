"""Version the packaged UI once per server, including relative font and module URLs."""
import hashlib
from pathlib import Path

from fastapi.staticfiles import StaticFiles

_STATIC = ("/static/", "/archive-static/")
_MEDIA = ("/media/", "/program-art/", "/decks/portrait/", "/decks/icon/")


def mount(app, web, archive=None):
    # Keep the original mounts for older callers. A new build at the same
    # loopback port must never reuse a previous build's scripts or styles.
    roots = {"/static": Path(web)}
    if archive is not None:
        roots["/archive-static"] = Path(archive)
    digest = hashlib.sha256()
    for route, root in roots.items():
        digest.update(route.encode())
        for path in sorted(root.rglob("*")):
            if path.is_file():
                digest.update(path.relative_to(root).as_posix().encode())
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    prefix = "/ui/" + digest.hexdigest()[:16]
    for route, root in roots.items():
        app.mount(prefix + route, StaticFiles(directory=str(root)))
    app.state.static_prefix = prefix
    return prefix


def is_static(request):
    return request.url.path.removeprefix(request.app.state.static_prefix).startswith(_STATIC)


def cache_headers(request, response):
    """Only packaged assets and successful, explicitly cacheable media are reusable."""
    path = request.url.path
    if request.method in ("GET", "HEAD") and response.status_code in (200, 206, 304):
        if is_static(request):
            versioned = path.startswith(request.app.state.static_prefix + "/")
            response.headers["Cache-Control"] = "private, max-age=31536000, immutable" if versioned else "private, no-cache"
            if path.endswith(".woff2") and response.status_code != 304:
                response.headers["Content-Type"] = "font/woff2"
            return
        if path.startswith(_MEDIA) or path == "/patcher/calendar/art":
            if response.headers.get("Cache-Control", "").startswith("private,"):
                return
    response.headers["Cache-Control"] = "no-store"
