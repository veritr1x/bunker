"""Pod Programs › Mission Editor: completes or resets a save's missions.

The page lists the game's missions by category (the game data's
MissionCategoryType) with what the save has done of each, read from the save
itself (read-only). A change is the editing shim's "set_missions"
(bunker_missions.go): complete as ready to claim (the game then pays the reward
when it is claimed), complete as claimed (nothing is paid), or reset. The save
is backed up before each change; a change that would alter nothing makes no
backup.

The server's own tracking (internal/missions) carries on from what is set
here. A mission it measures from the save (a level reached, deck power)
completes again by itself after a reset.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from functools import lru_cache

import bunker_text
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, RedirectResponse
from lunar_base.web import config
from pod_database import database_uri
from pod_template_cache import page_templates as templates

router = APIRouter()

# MissionCategoryType (game client) and each tab's name in the catalogue, in the game's order.
CATEGORIES = (
    (1, "pods.missions.tab.daily"),
    (2, "pods.missions.tab.normal"),
    (3, "pods.missions.tab.event"),
    (4, "pods.missions.tab.limited"),
    (5, "pods.missions.tab.costume"),
    (6, "pods.missions.tab.story"),
    (7, "pods.missions.tab.challenge"),
    (9, "pods.missions.tab.pass_daily"),
    (10, "pods.missions.tab.pass_special"),
)
# MissionProgressStatusType (game client).
IN_PROGRESS, CLEAR, RECEIVED = 1, 2, 9
STATUSES = {"clear": CLEAR, "received": RECEIVED, "reset": IN_PROGRESS}


class MissionError(Exception):
    """A change refused: the reason, for the player."""


def _shim(payload):
    from lunar_base.web.services import grant_service  # noqa: PLC0415 - Lunar Base web services require generated runtime config

    try:
        return grant_service._invoke_shim(payload)  # noqa: SLF001 - shared internal shim runner
    except grant_service.GrantError as exc:
        raise MissionError(str(exc)) from exc


def _backup():
    from lunar_base.web.services import backup_service  # noqa: PLC0415 - Lunar Base web services require generated runtime config

    return backup_service.create_backup(reason="mission editor").filename


def _now():
    import android_gift  # noqa: PLC0415 - deferred route module dependency until needed

    return android_gift.game_now()


# --- The missions (master data and the game's text) -----------------------------


def _version(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def _names():
    """Mission names by id from the game's text; extracted the first time, and again when the game data changes."""
    source = config.MASTERDATA_DIR / "EntityMMissionTable.json"
    path = config.NAMES_DIR / "missions.json"
    # The extractor exits when the game's text is not there: the names kept are used.
    with contextlib.suppress(Exception, SystemExit):
        if not path.is_file() or path.stat().st_mtime_ns < source.stat().st_mtime_ns:
            from archive.regions import game_text  # noqa: PLC0415 - deferred archive extraction helper until rebuild
            from tools import extract_names  # noqa: PLC0415 - optional extraction tools dependency

            config.NAMES_DIR.mkdir(parents=True, exist_ok=True)
            with contextlib.redirect_stdout(None):
                extract_names.extract_kind(
                    "missions", config.MASTERDATA_DIR, game_text(config.REVISIONS_DIR, extract_names), config.NAMES_DIR
                )
    try:
        return _read_names(path, _version(path))
    except (OSError, ValueError):  # no names is no reason not to list the missions: they show by number
        return {}


@lru_cache(maxsize=1)
def _read_names(path, version):
    data = json.loads(path.read_bytes())
    records = data.get("records", []) if isinstance(data, dict) else []
    return {
        r["id"]: r["name"]
        for r in records
        if isinstance(r, dict) and isinstance(r.get("id"), int) and r.get("name_found") and r.get("name")
    }


def catalog():
    """Every mission, in the game's order: {id, category, target, start, end}."""
    paths = tuple(config.MASTERDATA_DIR / f"EntityM{name}Table.json" for name in ("Mission", "MissionGroup", "MissionTerm"))
    try:
        return _catalog(paths, tuple(_version(path) for path in paths))
    except (OSError, ValueError, KeyError, TypeError):
        return ()


@lru_cache(maxsize=1)
def _catalog(paths, versions):
    missions, groups, terms = (json.loads(path.read_bytes()) or [] for path in paths)
    group = {g["MissionGroupId"]: g for g in groups}
    term = {t["MissionTermId"]: t for t in terms}
    known = {c for c, _ in CATEGORIES}
    rows = []
    for m in missions:
        g = group.get(m["MissionGroupId"])
        if not g or g["MissionCategoryType"] not in known:
            continue
        t = term.get(m["MissionTermId"], {})
        rows.append(
            {
                "id": m["MissionId"],
                "category": g["MissionCategoryType"],
                "target": max(1, int(m["ClearConditionValue"] or 0)),
                "start": t.get("StartDatetime", 0),
                "end": t.get("EndDatetime", 0),
                "order": (g.get("SortOrderInLabel", 0), m["MissionGroupId"], m["SortOrderInMissionGroup"], m["MissionId"]),
            }
        )
    rows.sort(key=lambda r: r["order"])
    return tuple(rows)


def _open(mission, now):
    return mission["start"] <= now and (not mission["end"] or now < mission["end"])


def progress(user_id):
    """What the save has of each mission: {id: (status, progress)}."""
    try:
        with contextlib.closing(sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)) as db:
            return {
                m: (status, value)
                for m, status, value in db.execute(
                    "select mission_id, mission_progress_status_type, progress_value from user_missions where user_id = ?", (user_id,)
                )
            }
    except sqlite3.Error:
        return {}


def view(user_id: int, category: int = 0) -> dict:
    """Each category's counts, and the missions of one category as rows.

    Rows are [id, name, target, open now, status, progress].
    """
    now, saved, names = _now(), progress(user_id), _names()
    counts = {c: {"total": 0, "done": 0, "open": 0, "open_done": 0} for c, _ in CATEGORIES}
    # Keep the original per-tab counts intact. Reset also affects incomplete
    # rows with progress, so the review needs more than the completion count.
    overview = {c: {"reset": 0, "open_reset": 0, "ready": 0, "claimed": 0, "examples": []} for c, _ in CATEGORIES}
    rows = []
    for m in catalog():
        status, value = saved.get(m["id"], (0, 0))
        done, is_open = status >= CLEAR, _open(m, now)
        n = counts[m["category"]]
        n["total"] += 1
        n["done"] += done
        n["open"] += is_open
        n["open_done"] += done and is_open
        extra = overview[m["category"]]
        if done or value > 0:
            extra["reset"] += 1
            extra["open_reset"] += int(is_open)
        extra["ready"] += int(status == CLEAR)
        extra["claimed"] += int(status == RECEIVED)
        if len(extra["examples"]) < 5:
            extra["examples"].append([m["id"], names.get(m["id"]) or bunker_text.t("pods.missions.unnamed", id=m["id"])])
        if m["category"] == category:
            rows.append(
                [
                    m["id"],
                    names.get(m["id"]) or bunker_text.t("pods.missions.unnamed", id=m["id"]),
                    m["target"],
                    is_open,
                    status,
                    min(value, m["target"]),
                ]
            )
    return {"counts": counts, "rows": rows, "overview": overview}


# --- Changes ------------------------------------------------------------------------


def set_missions(user_id: int, status: str, ids=None, open_only: bool = False) -> dict:
    """Complete ("clear", "received") or reset ("reset") the missions listed, or all with ids None.

    open_only limits the selection to missions open now. Missions the change would not alter are left
    out; with none left nothing is written.
    """
    if status not in STATUSES:
        raise MissionError(bunker_text.t("pods.missions.bad_request"))
    if ids is not None and not (isinstance(ids, list) and all(isinstance(i, int) and not isinstance(i, bool) for i in ids)):
        raise MissionError(bunker_text.t("pods.missions.bad_request"))
    wanted = None if ids is None else set(ids)
    now, saved = _now(), progress(user_id)
    chosen = []
    for m in catalog():
        if wanted is None:
            if open_only and not _open(m, now):
                continue
        elif m["id"] not in wanted:
            continue
        current, value = saved.get(m["id"], (0, 0))
        if status == "reset":
            if m["id"] not in saved or (current <= IN_PROGRESS and value == 0):
                continue
        elif current >= CLEAR:
            continue
        chosen.append({"id": m["id"], "target": m["target"]})
    if not chosen:
        return {"ok": True, "changed": 0, "message": bunker_text.t("pods.missions.nothing_to_change")}
    backup = _backup()
    result = (
        _shim(
            {
                "action": "set_missions",
                "db_path": str(config.GAME_DB_PATH),
                "user_id": int(user_id),
                "mission_edit": {"status": STATUSES[status], "missions": chosen},
            }
        )
        or {}
    )
    changed = int(result.get("applied") or 0)
    message = (
        bunker_text.t_count("pods.missions.reset_done", changed, backup=backup)
        if status == "reset"
        else bunker_text.t_count("pods.missions.completed_done", changed, backup=backup)
    )
    return {"ok": True, "changed": changed, "backup": backup, "message": message}


# --- Routes -------------------------------------------------------------------------


@router.get("/missions")
def open_player_in_use():
    """Programs › Mission Editor: the player the game plays as."""
    import android_players  # noqa: PLC0415 - deferred route module dependency until needed

    return RedirectResponse(f"/users/{android_players.device_player() or 1}/missions", status_code=303)


@router.get("/users/{user_id}/missions")
def page(request: Request, user_id: int):
    """Render the mission editor page for the categories present in the save."""
    counts = view(user_id)["counts"]
    tabs = [{"id": c, "name": bunker_text.t(key), **counts[c]} for c, key in CATEGORIES if counts[c]["total"]]
    return templates.TemplateResponse(request, "mission_editor.html", {"active": "missions", "user_id": user_id, "tabs": tabs})


@router.get("/users/{user_id}/missions/list")
def list_route(user_id: int, category: int = 0):
    """Return the mission view for the requested category."""
    return view(user_id, category)


@router.post("/users/{user_id}/missions/set")
def set_route(user_id: int, payload: dict = Body(...)):  # noqa: B008 - FastAPI body dependency marker
    """Apply mission changes from a JSON payload and report the result."""
    try:
        ids = None if payload.get("all") is True else payload.get("ids", [])
        out = set_missions(user_id, str(payload.get("status") or ""), ids, bool(payload.get("open_only")))
    except MissionError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    response = JSONResponse(out)
    if not out["changed"]:
        response.headers["X-Bunker-Unchanged"] = "1"  # nothing written: the game keeps playing
    return response
