"""Serve a composed ASGI app on an existing socket in a background thread."""

from __future__ import annotations

import socket
import threading
import time
from typing import TYPE_CHECKING, cast

from starlette.types import ASGIApp
from uvicorn import Config, Server

if TYPE_CHECKING:
    from uvicorn._types import ASGIApplication

__all__ = ["serve_in_thread"]

_START_ATTEMPTS = 500
_START_INTERVAL = 0.02


def serve_in_thread(app: ASGIApp, sock: socket.socket, *, name: str) -> tuple[Server, threading.Thread]:
    """Serve app on sock in a daemon thread; return once it answers.

    Closes sock and raises RuntimeError when the server does not start.
    """
    server = Server(Config(cast("ASGIApplication", app), log_config=None, access_log=False, loop="asyncio", http="h11", lifespan="off"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), name=name, daemon=True)
    thread.start()
    for _ in range(_START_ATTEMPTS):
        if server.started:
            return server, thread
        if not thread.is_alive():
            break
        time.sleep(_START_INTERVAL)
    sock.close()
    raise RuntimeError(f"{name} did not start.")
