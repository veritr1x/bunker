"""The second screen's pages (SecondScreenActivity) on a two-screen handheld's lower display.

They are served in that screen's own process while the game runs on the main display.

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
    """Create the FastAPI app for the second screen's read-only pages."""
    # Second-screen pages use pod_template_cache.LazyTemplates, which installs Bunker's text on first
    # use; no generated lunar_base.web.routes templates are imported here.
    import second_battle  # noqa: PLC0415 - deferred until app creation to avoid loading route modules early
    import second_map  # noqa: PLC0415 - deferred until app creation to avoid loading route modules early
    import second_tabs  # noqa: PLC0415 - deferred until app creation to avoid loading route modules early
    from bunker_http import (  # noqa: PLC0415 - deferred until app creation; keeps server stack off module import
        PODS_CSP,
        AppConfig,
        AppFactory,
        ErrorConfig,
        LocalAuth,
        SecurityConfig,
        StaticConfig,
        is_static,
        reload_middleware,
    )
    from lunar_base.web import config  # noqa: PLC0415 - Lunar Base: deferred until app creation after runtime setup

    factory = AppFactory(
        AppConfig(
            name="SecondScreen",
            auth=LocalAuth.for_origin(origin=origin, cookie_name="lunar_second", token=token),
            security=SecurityConfig(csp=PODS_CSP),
            errors=ErrorConfig(t=t, catch_unhandled=False),
            static=StaticConfig(web_root=config.ROOT / "lunar_base" / "web" / "static", mount_legacy=True),
            # The pack Pod Programs > Language chose; cheap when unchanged.
            inner_middleware=(
                reload_middleware(
                    skip=is_static,
                    reload=bunker_text.reload,
                    on_error=lambda exc: log.warning("Bunker's text stays as it was: %s", exc),
                ),
            ),
        )
    )
    factory.include_router(second_tabs.router)
    factory.include_router(second_map.router)
    factory.include_router(second_battle.router)
    # The Battle tab's deck pictures are the Deck Builder's: its two picture routes, nothing else of it.
    import android_deckbuilder  # noqa: PLC0415 - deferred: only needed for the deck picture routes

    factory.add_api_route("/decks/portrait/{costume_id}.png", android_deckbuilder.portrait, methods=["GET"])
    factory.add_api_route("/decks/icon/{kind}/{piece_id}.png", android_deckbuilder.icon, methods=["GET"])
    return factory.build()


def start(data_root: str, asset_root: str, tools_root: str) -> str:
    """Starts the pages on a port of their own. JSON: url and the cookie's token."""
    global _server, _thread, _base_url, _token  # noqa: PLW0603 - module-level server state
    if _thread and _thread.is_alive():
        return json.dumps({"url": _base_url, "token": _token})
    import android_runtime  # noqa: PLC0415 - Android platform runtime configured at server start
    from java import jclass  # noqa: PLC0415 - Chaquopy Java bridge; only available on Android

    native = jclass("org.veritr1x.bunker.NativeBridge")
    android_runtime.TEXTURE = native.texture
    android_runtime.WORLD_MAP = native.worldMap
    # No editing shim: these pages change nothing.
    android_runtime.configure(data_root, asset_root, tools_root, None)
    android_runtime.prepare_data()
    import uvicorn  # noqa: PLC0415 - deferred until server start; server dependency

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
        time.sleep(0.02)
    sock.close()
    raise RuntimeError(t("pods.runtime.could_not_start"))
