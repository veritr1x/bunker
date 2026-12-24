"""Pod Programs › Texture packs: add packs of replacement textures and switch each on or off.

A pack is a zip of finished game files a player brings, from a link or a file (docs/TEXTURE-PACKS.md);
Bunker ships none. Everything here goes through one request to the server's own code
(android_runtime.PACKS, mobile.Packs in overlays/server/mobile/packs.go): the page lists what that
answers, and asks it to add, switch or remove.

The server reads the packs switched on as it starts. Switching and removing go through Pod Programs'
game guard like any change: the server stops, the change is made, the server starts again and the game
goes back to its title screen, where it downloads the files that changed. Adding does not touch what
the game loads (a new pack is off), so it runs beside the game (LIVE_SAFE).
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from urllib.parse import urlencode

from bunker_text import number, t
from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from lunar_base.web import config
from pod_template_cache import page_templates as templates

router = APIRouter()

UPLOAD_NAME = "texture-pack-upload.zip"
# A 2× pack needs about four times the memory for each texture it replaces: with this much memory
# or less in the device, and such a pack on, the page warns. It never refuses.
SMALL_MEMORY = 4 << 30


# An upload is sent in pieces by one view of the page. Another view opened meanwhile (the in-game Bunker beside
# Pod Programs, a second tab) must not take it for an abandoned one: it counts as abandoned once no piece has
# come for this long.
UPLOAD_IDLE = 60
clock = time.monotonic
_upload_state = {"last_piece": None}  # when the upload's last piece was written, by clock


def upload_path():
    """Path of the temporary upload of a texture pack."""
    return config.DATA_DIR / UPLOAD_NAME


def free_space(path) -> int:
    """The bytes free where the upload is kept."""
    return shutil.disk_usage(path).free


def write_piece(path, offset: int, body: bytes) -> None:
    """Append or start writing one piece of the uploaded pack file."""
    with Path(path).open("ab" if offset else "wb") as file:
        file.write(body)


def drop_upload() -> None:
    """Discard the uploaded pack file, kept only until the import has read it."""
    _upload_state["last_piece"] = None
    upload_path().unlink(missing_ok=True)


def upload_being_sent() -> bool:
    """Whether a piece of the upload came a moment ago: some view of the page is still sending it."""
    last_piece = _upload_state["last_piece"]
    return last_piece is not None and clock() - last_piece < UPLOAD_IDLE


def ask(request: dict) -> dict:
    """One request to the server's pack code; a refusal when there is no bridge or it fails."""
    import android_runtime  # noqa: PLC0415 - defer Android runtime bridge import until request

    if android_runtime.PACKS is None:
        return {"ok": False, "error": {"code": "server", "detail": ""}}
    try:
        answer = android_runtime.PACKS(request)
    except Exception as exc:
        return {"ok": False, "error": {"code": "server", "detail": str(exc)}}
    return answer if isinstance(answer, dict) else {"ok": False, "error": {"code": "server", "detail": ""}}


def size_text(size) -> str:
    """A size as the launcher writes one (BunkerText.size): 1000-based, one decimal under 100 ("1.9 GB", "350 MB")."""
    size = max(0, int(size or 0))
    unit = 1_000_000_000 if size >= 1_000_000_000 else 1_000_000 if size >= 1_000_000 else 1_000
    value = size / unit
    value = max(1, int(value * 10 + 0.5) / 10 if value < 100 else int(value + 0.5))
    written = number(int(value) if value == int(value) else value)
    if unit == 1_000_000_000:
        return t("launcher.size.gb", n=written)
    if unit == 1_000_000:
        return t("launcher.size.mb", n=written)
    return t("launcher.size.kb", n=written)


def error_text(fault) -> str:
    """A refusal's code in words; a code this page does not know keeps what the server said."""
    if not fault:
        return ""
    code, detail = str(fault.get("code") or ""), str(fault.get("detail") or "")
    if code == "no_space" and detail.isdigit():
        detail = size_text(int(detail))
    key = "pods.textures.error." + code  # the codes of mobile/packs.go and packs_import.go
    return t(key, default=t("pods.textures.error.other", detail=detail), detail=detail)


def describe(pack: dict, host: bool) -> dict:
    """A listed pack with its words: its details line, and a line for each build that is not as it should be."""
    builds = pack.get("builds") or []
    lines = []
    for build in builds:
        state = str(build.get("state") or "")
        state_key = "pods.textures.state." + state
        words = t(state_key, default="")
        if host:  # a computer that serves both kinds of phone: every build, by platform
            platform_key = "pods.textures.platform." + str(build.get("platform") or "")
            platform = t(platform_key, default="")
            lines.append(t("pods.textures.build_line", platform=platform, state=words))
        elif state != "ok":
            lines.append(words)
    size, scale = size_text(pack.get("size")), number(int(pack.get("scale") or 1))
    if pack.get("version"):
        details = t("pods.textures.details", version=pack["version"], size=size, scale=scale)
    else:
        details = t("pods.textures.details_no_version", size=size, scale=scale)
    fits = any(build.get("state") == "ok" for build in builds)
    return {
        "id": pack.get("id"),
        "name": pack.get("name") or pack.get("id"),
        "about": pack.get("about") or "",
        "on": bool(pack.get("on")),
        "details": details if fits or pack.get("size") else "",
        "lines": lines,
        "can_switch": bool(pack.get("on")) or fits,
        "fits": fits,
        "scale": scale,
        "bytes": max(0, int(pack.get("size") or 0)),
    }


def redirect(**kwargs):
    """Redirect back to the texture packs page with the given query parameters."""
    return RedirectResponse(f"/textures?{urlencode(kwargs)}", status_code=303)


def refused(answer: dict):
    """Redirect back to the texture packs page showing the server's refusal."""
    return redirect(error=error_text(answer.get("error") or {"code": "other"}))


@router.get("/textures")
def view(request: Request, message: str = "", error: str = ""):
    """Show texture packs, their active order, and upload or import progress."""
    import android_runtime  # noqa: PLC0415 - defer Android runtime bridge import until request

    answer = ask({"op": "list"}) if android_runtime.PACKS is not None else {}
    served = bool(getattr(request.app.state, "served", False))
    listed = answer.get("packs") or []
    adding = dict(answer.get("import") or {})
    if not adding.get("running") and not upload_being_sent():
        drop_upload()  # an upload that was abandoned (the page closed, the copy failed): nothing reads it now
    staged = answer.get("staged") or None
    if staged:
        staged = {"id": staged.get("id") or "", "size": size_text(staged.get("size"))}
    adding["error_text"] = error_text(adding.get("error"))
    # The server remembers how the last import ended until the next one: "added, switch it on" is said only
    # while that pack is here and off.
    adding["new"] = bool(adding.get("finished")) and any(pack.get("id") == adding.get("id") and not pack.get("on") for pack in listed)
    memory = int(answer.get("memory") or 0)
    warn = not served and 0 < memory <= SMALL_MEMORY and any(pack.get("on") and int(pack.get("scale") or 1) >= 2 for pack in listed)
    if answer and not answer.get("ok") and not error:
        error = error_text(answer.get("error"))
    packs = [describe(pack, served) for pack in listed]
    # The packs that are on are listed in the order they apply (the later of two that replace a file is used):
    # each can go one place earlier or later, but for the first and the last.
    on = [pack for pack in packs if pack["on"]]
    total = sum(pack["bytes"] for pack in packs)
    for place, pack in enumerate(on):
        pack["move_up"], pack["move_down"] = place > 0, place < len(on) - 1
    return templates.TemplateResponse(
        request,
        "textures.html",
        {
            "active": "textures",
            "available": android_runtime.PACKS is not None,
            "packs": packs,
            "ordered": len(on) > 1,
            "active_count": len(on),
            "total_size": size_text(total) if total else "",
            "adding": adding,
            "staged": staged,
            "warn": warn,
            "message": message,
            "error": error,
        },
    )


@router.get("/textures/progress")
def progress():
    """Report the current texture pack import progress."""
    answer = ask({"op": "progress"})
    return JSONResponse(
        {
            "running": bool(answer.get("running")),
            "name": answer.get("name") or "",
            "done": int(answer.get("done") or 0),
            "total": int(answer.get("total") or 0),
            "finished": bool(answer.get("finished")),
            "error_text": error_text(answer.get("error")),
        }
    )


@router.post("/textures/add-link")
def add_link(url: str = Form("")):
    """Start importing a texture pack from a link."""
    answer = ask({"op": "add_link", "url": url.strip()})
    if not answer.get("ok"):
        return refused(answer)
    return redirect(message=t("pods.textures.started"))


@router.post("/textures/upload")
async def upload(request: Request, offset: int = 0, total: int = 0):
    """One piece of a pack file the player picked, appended to the upload; offset 0 starts it again.

    total is the file's size, sent with the first piece: a file there is no room for is refused before it is copied.
    A piece that cannot be written takes the upload with it, so a full device is not left full.
    """
    path = upload_path()
    if not offset:
        drop_upload()
        missing = total - free_space(config.DATA_DIR)
        if missing > 0:
            return JSONResponse({"error_text": error_text({"code": "no_space", "detail": str(missing)})}, status_code=507)
    have = path.stat().st_size if path.exists() else 0
    if offset != have:
        return JSONResponse({"size": have}, status_code=409)
    body = await request.body()
    try:
        write_piece(path, offset, body)
    except OSError as exc:
        drop_upload()
        return JSONResponse({"error_text": error_text({"code": "failed", "detail": str(exc)})}, status_code=507)
    _upload_state["last_piece"] = clock()
    return JSONResponse({"size": offset + len(body)})


@router.post("/textures/upload/discard")
def upload_discard():
    """The page's copy of a file failed part-way: what was copied goes."""
    drop_upload()
    return JSONResponse({"size": 0})


@router.post("/textures/upload/finish")
def upload_finish():
    """Ask the server to import the completed uploaded pack file."""
    path = upload_path()
    if not path.exists():
        return redirect(error=t("pods.textures.no_upload"))
    answer = ask({"op": "add_file", "path": str(path), "delete": True})
    if not answer.get("ok"):
        drop_upload()  # the server did not take it: it would have to be sent again anyway
        return refused(answer)
    return redirect(message=t("pods.textures.started"))


@router.post("/textures/cancel")
def cancel():
    """Request cancellation of the running texture pack import."""
    ask({"op": "cancel"})
    return redirect(message=t("pods.textures.stopping"))


@router.post("/textures/discard")
def discard():
    """What an import that stopped kept to carry on from."""
    answer = ask({"op": "discard"})
    if not answer.get("ok"):
        return refused(answer)
    return redirect(message=t("pods.textures.discarded"))


@router.post("/textures/switch")
def switch(id: str = Form(""), on: str = Form("")):  # noqa: A002 - HTML form field name
    """Switch a texture pack on or off through the server."""
    turned_on = on == "1"
    answer = ask({"op": "enable", "id": id, "on": turned_on})
    if not answer.get("ok"):
        return refused(answer)
    if not answer.get("changed"):
        response = redirect(message=t("pods.textures.unchanged"))
        response.headers["X-Bunker-Unchanged"] = "1"
        return response
    import android_runtime  # noqa: PLC0415 - defer Android runtime bridge import until request

    if turned_on:
        return redirect(message=t("pods.textures.switched_on", next=android_runtime.next_step()))
    return redirect(message=t("pods.textures.switched_off", next=android_runtime.next_step()))


@router.post("/textures/move")
def move(id: str = Form(""), by: str = Form("")):  # noqa: A002 - HTML form field name
    """Move a pack one place earlier (-1) or later (1) among the packs that are on."""
    if by not in ("-1", "1"):
        return refused({"error": {"code": "bad_request"}})
    answer = ask({"op": "move", "id": id, "by": int(by)})
    if not answer.get("ok"):
        return refused(answer)
    if not answer.get("changed"):
        response = redirect(message=t("pods.textures.unchanged"))
        response.headers["X-Bunker-Unchanged"] = "1"
        return response
    import android_runtime  # noqa: PLC0415 - defer Android runtime bridge import until request

    return redirect(message=t("pods.textures.moved", next=android_runtime.next_step()))


@router.post("/textures/remove")
def remove(id: str = Form("")):  # noqa: A002 - HTML form field name
    """Remove a texture pack through the server."""
    answer = ask({"op": "remove", "id": id})
    if not answer.get("ok"):
        return refused(answer)
    if not answer.get("was_on"):
        # The server starts again around the removal (the game may still hold the pack's files), the game plays on.
        # A pack the game's list still names keeps its files until the game takes another list (packs.go).
        response = redirect(message=t("pods.textures.removed_off_kept") if answer.get("kept") else t("pods.textures.removed_off"))
        response.headers["X-Bunker-Keep-Playing"] = "1"
        return response
    import android_runtime  # noqa: PLC0415 - defer Android runtime bridge import until request

    return redirect(message=t("pods.textures.removed", next=android_runtime.next_step()))
