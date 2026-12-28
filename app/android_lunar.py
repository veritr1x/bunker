"""Pod Programs on a Lunar Tear server.

A device that plays on a plain Lunar Tear server keeps no save: the save is on that server, and only the
game's own calls change it. The launcher's forwarder makes those calls as the game's player and keeps a
copy of the save on this device in Bunker's own format (overlays/server/mobile/lunartear_*.go). On a device
without the game files the forwarder also serves a small page of its own in Pod Programs' place.

With the game files here, Pod Programs itself opens, in this mode:

- its pages read the copy of the save (android_runtime.start gets the copy's folder), so Players, Items,
  Costumes, Weapons and the rest show what the server has, and nothing in them can be changed: a change
  would only reach the copy (read_only);
- Display and Controller work as always: they are this device's own files;
- the Lunar Tear programs (the save copy, gems, paid packs, level up, story jump, mission rewards) are
  pages here that pass each request on to the forwarder (/lunar/api/...), and take the copy again after
  a change, so the other pages show it.
"""

from __future__ import annotations

import json
import re
import string
import urllib.error
import urllib.parse
import urllib.request

import bunker_text
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pod_template_cache import page_templates as templates

router = APIRouter()

# The forwarder's Pod Programs address on this device (http://127.0.0.1:<port>), "" outside this mode.
_OPS = ""
# The Lunar Tear programs, in the list's order: each is a page at /lunar/<name>.
VIEWS = ("copy", "gems", "packs", "levelup", "story", "missions")
# The requests that change the save on the server: the copy is taken again after one.
CHANGES = frozenset(("gems", "packs", "levelup", "story/jump", "story/rewind", "missions"))
# What may still be changed here: this device's own settings, and the Lunar Tear programs.
# The Deck Builder's preparation only reads the save; writing a deck into it is refused like any change.
OWN = ("/display", "/controller", "/lunar", "/bunker", "/decks/prepare")
# A launcher card or an old link to a program that has a Lunar Tear one in its place.
MOVED = {"/story": "/lunar/story", "/backups": "/lunar/copy"}
# The texts the page's script puts together (lunar.html), by the end of their key.
SCRIPT_WORDS = (
    "adopt_confirm",
    "adopt_confirm_replace",
    "adopt_done",
    "adopt_warn",
    "claim_done",
    "claim_left",
    "claim_none",
    "failed",
    "gems_done",
    "jump_done",
    "levelup_done",
    "levelup_none",
    "levelup_stopped",
    "loading_chapters",
    "mirror_done",
    "open_game",
    "packs_done",
    "packs_none",
    "packs_working",
    "preview_done",
    "rewind_counts",
    "rewind_done",
    "rewind_info",
    "story_working",
    "title_next",
    "working",
)
# A story jump plays through every quest on the way.
LONG = 30 * 60


def active() -> bool:
    """Whether Pod Programs runs for a Lunar Tear server."""
    return bool(_OPS)


def call(path: str, query: str = "", *, post: bool = False, timeout: float = LONG) -> dict:
    """One request to the forwarder's programs; its JSON answer, or an error in the same shape."""
    if not re.fullmatch(r"[a-z]+(/[a-z]+)?", path):  # a program's name, never a way out of /bunker/lunar
        return {"ok": False, "error": bunker_text.t("pods.lunar.unreachable")}
    url = f"{_OPS}/bunker/lunar/{path}" + (f"?{query}" if query else "")
    request = urllib.request.Request(url, method="POST" if post else "GET", headers={"X-Bunker-Pod": "1"} if post else {})  # noqa: S310 - loopback address given by the launcher
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - loopback address given by the launcher
            answer = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return {"ok": False, "error": bunker_text.t("pods.lunar.unreachable")}
    return answer if isinstance(answer, dict) else {"ok": False, "error": bunker_text.t("pods.lunar.unreachable")}


def refresh() -> bool:
    """Take the copy of the save again. False when the game has not signed in yet or the server is away."""
    return bool(call("mirror", post=True, timeout=120).get("ok"))


def _raw(key: str) -> str:
    """A text for the page's script, its {fields} left in place for the script to fill."""
    fields = {name: "{" + name + "}" for _, name, _, _ in string.Formatter().parse(bunker_text.t(key)) if name}
    return bunker_text.t(key, **fields)


def _words() -> dict:
    return {key: _raw("pods.lunar." + key) for key in SCRIPT_WORDS}


@router.get("/lunar")
def home():
    """The programs are in Pod Programs' own list."""
    return RedirectResponse("/", status_code=303)


@router.get("/lunar/api/{path:path}")
def read(path: str, request: Request):
    """A question to the forwarder: the status, the chapters, a preview."""
    return JSONResponse(call(path, request.url.query), headers={"Cache-Control": "no-store"})


@router.post("/lunar/api/{path:path}")
def change(path: str, request: Request):
    """An action on the server. After one that changed the save, the copy the other pages show is taken again."""
    answer = call(path, request.url.query, post=True)
    if answer.get("ok") and path in CHANGES:
        refresh()
    return JSONResponse(answer, headers={"Cache-Control": "no-store"})


@router.get("/lunar/{view}")
def page(request: Request, view: str):
    """One Lunar Tear program."""
    if view not in VIEWS:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "lunar.html", {"active": "lunar/" + view, "view": view, "words": _words()})


def read_only(app):
    """Keep the copy as the server has it: refuse every change but this device's own and the Lunar Tear programs'."""

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if request.method in ("GET", "HEAD", "OPTIONS"):
            if request.method == "GET" and path in MOVED:
                return RedirectResponse(MOVED[path], status_code=303)
            return await call_next(request)
        if any(path == own or path.startswith(own + "/") for own in OWN):
            return await call_next(request)
        refused = bunker_text.t("pods.lunar.refused")
        if "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"ok": False, "error": refused, "detail": refused}, status_code=409)
        back = urllib.parse.urlsplit(request.headers.get("referer", "")).path or "/"
        return RedirectResponse(back if back.startswith("/") and not back.startswith("//") else "/", status_code=303)


def install(app, address: str):
    """Put Pod Programs in this mode: address is the forwarder's Pod Programs address on this device."""
    global _OPS  # noqa: PLW0603 - set once as the programs start
    import android_players  # noqa: PLC0415 - only this mode changes how the player is found

    _OPS = address.rstrip("/")
    # The copy holds one player and no sign-in: that player is the one shown.
    android_players.LONE_PLAYER = True
    app.state.lunar_tear = str(call("status", timeout=5).get("host") or "Lunar Tear")
    app.include_router(router)
    read_only(app)


def leave():
    """Pod Programs has stopped: the next start may be for this device's own server."""
    global _OPS  # noqa: PLW0603 - cleared as the programs stop
    import android_players  # noqa: PLC0415 - as install

    _OPS = ""
    android_players.LONE_PLAYER = False
