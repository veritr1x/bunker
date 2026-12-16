"""The second screen's pages (SecondScreenActivity, on the lower display of a two-screen handheld), served in
that screen's own process while the game runs on the main display.

They only read: the save (read-only connections), the game's tables Pod Programs prepares, the game's files, and
the small file the game writes during a fight. No route accepts a change, so nothing here can ask for the game to
be closed, and no page waits behind another (Pod Programs serves one request at a time; these poll).
"""
from __future__ import annotations

import json
import logging
import secrets
import socket
import threading
import time

import bunker_text
from bunker_text import t

log = logging.getLogger("bunker.second")
_server = None
_thread = None
_base_url = ""
_token = ""


def create_app(token: str, origin: str):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.staticfiles import StaticFiles
    from web import config
    import pod_static
    bunker_text.install_everywhere()  # before any page module makes its templates
    import second_battle
    import second_map
    import second_tabs
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=str(config.ROOT / "web" / "static")), name="static")
    static_prefix = pod_static.mount(app, config.ROOT / "web" / "static")
    app.include_router(second_tabs.router)
    app.include_router(second_map.router)
    app.include_router(second_battle.router)
    # The Battle tab's deck pictures are the Deck Builder's: its two picture routes, nothing else of it.
    import android_deckbuilder
    app.add_api_route("/decks/portrait/{costume_id}.png", android_deckbuilder.portrait, methods=["GET"])
    app.add_api_route("/decks/icon/{kind}/{piece_id}.png", android_deckbuilder.icon, methods=["GET"])

    @app.middleware("http")
    async def language(request, call_next):
        if pod_static.is_static(request):
            return await call_next(request)
        try:
            bunker_text.reload()  # the pack Pod Programs > Language chose; cheap when unchanged
        except Exception as exc:  # never a reason not to show a page: English it is
            log.warning("Bunker's text stays as it was: %s", exc)
        return await call_next(request)

    @app.middleware("http")
    async def private_session(request, call_next):
        # Same rule as Pod Programs and the Archive: only this screen's WebView holds the cookie.
        if request.headers.get("host") != origin.removeprefix("http://") or not secrets.compare_digest(request.cookies.get("lunar_second", ""), token):
            return JSONResponse({"ok": False, "error": t("common.private_session_required")}, status_code=403)
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") not in (None, origin):
            return JSONResponse({"ok": False, "error": t("common.invalid_origin")}, status_code=403)
        request.state.static_prefix = static_prefix
        response = await call_next(request)
        pod_static.cache_headers(request, response)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        return response
    return app


def start(data_root: str, asset_root: str, tools_root: str) -> str:
    """Starts the pages on a port of their own. JSON: url and the cookie's token."""
    global _server, _thread, _base_url, _token
    if _thread and _thread.is_alive():
        return json.dumps({"url": _base_url, "token": _token})
    import android_runtime
    from java import jclass
    native = jclass("org.veritr1x.bunker.NativeBridge")
    android_runtime.TEXTURE = lambda bundle, target, size: native.texture(bundle, target, size)
    android_runtime.WORLD_MAP = lambda bundle, target: native.worldMap(bundle, target)
    # No editing shim: these pages change nothing.
    android_runtime.configure(data_root, asset_root, tools_root, None)
    android_runtime.prepare_data()
    import uvicorn
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    _base_url = "http://127.0.0.1:" + str(sock.getsockname()[1])
    _token = secrets.token_urlsafe(32)
    app = create_app(_token, _base_url)
    _server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, loop="asyncio", http="h11", lifespan="off"))
    _thread = threading.Thread(target=lambda: _server.run(sockets=[sock]), name="lunar-second", daemon=True)
    _thread.start()
    for _ in range(500):
        if _server.started:
            return json.dumps({"url": _base_url, "token": _token})
        if not _thread.is_alive():
            break
        time.sleep(.02)
    sock.close()
    raise RuntimeError(t("pods.runtime.could_not_start"))
