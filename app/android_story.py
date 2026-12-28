"""Pod Programs › Story Jump: move ahead or rewind the main story.

Brings a save forward to the start of a main-story chapter, or a quest in one, as if everything before
it had been played. Rewinding is a separate, explicit edit which preserves
first-clear receipts and never grants or reclaims possessions.

The page reads where the save is from the save itself (read-only); the jump
is the editing shim's "story_jump" (bunker_story.go), which clears each quest
before the target the way the server clears a quest the story moves past.
A preview is the same action with dry_run, which the running server answers
without stopping. Every jump is backed up first, and
on the Original calendar's first loop the game data is rebuilt so the chapter
jumped to is open (android_calendar.reopen_reached_chapters).
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from functools import lru_cache

import android_calendar as cal
import android_gift
import android_players
import bunker_text
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, RedirectResponse
from lunar_base.web import config
from pod_database import database_uri
from pod_template_cache import page_templates as templates

router = APIRouter()

SEASON2 = 2
# A grant's kind by possession type: catalogue keys, translated when a preview lists them.
KINDS = {
    1: "pods.story.kind.character",
    7: "pods.story.kind.character",
    2: "pods.story.kind.weapon",
    8: "pods.story.kind.weapon",
    3: "pods.story.kind.companion",
    9: "pods.story.kind.companion",
    4: "pods.story.kind.part",
    10: "pods.story.kind.part",
    13: "pods.story.kind.key_item",
    5: "pods.story.kind.material",
    6: "pods.story.kind.item",
    14: "pods.story.kind.debris",
}


class StoryError(Exception):
    """A jump refused: the shim's reason, for the player."""


def _shim(payload):
    from lunar_base.web.services import grant_service  # noqa: PLC0415 - Lunar Base service deferred: only needed for the editing shim

    try:
        return grant_service._invoke_shim(payload)  # noqa: SLF001 - shared internal shim runner
    except grant_service.GrantError as exc:
        raise StoryError(str(exc)) from exc


def _backup(reason="story jump"):
    from lunar_base.web.services import backup_service  # noqa: PLC0415 - Lunar Base service deferred: only needed when backing up before a jump

    return backup_service.create_backup(reason=reason).filename


def _name(possession_type, possession_id):
    if possession_type == 13:
        from lunar_base.web.services import names_service  # noqa: PLC0415 - Lunar Base service deferred: only needed for important item names

        return names_service.get_names("important_items").get(possession_id, f"#{possession_id}")
    base = {7: 1, 8: 2, 9: 3, 10: 4}.get(possession_type, possession_type)
    return android_gift._name(base, possession_id)  # noqa: SLF001 - shared possession name lookup


# --- The story's shape (master data) ------------------------------------------


def _version(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def _story():
    tables = ("MainQuestRoute", "MainQuestSequenceGroup", "MainQuestSequence", "MainQuestChapter")
    paths = tuple(config.MASTERDATA_DIR / f"EntityM{name}Table.json" for name in tables)
    try:
        return _catalog_story(paths, tuple(_version(path) for path in paths))
    except (OSError, ValueError):
        return _build_story(*(cal.table(name) for name in tables))


@lru_cache(maxsize=1)
def _catalog_story(paths, versions):
    return _build_story(*(json.loads(path.read_bytes()) or [] for path in paths))


def _build_story(routes, groups, sequences, chapter_rows):
    """Seasons → routes → chapters → quests (difficulty 1), in play order."""
    routes = sorted(routes, key=lambda r: r["SortOrder"])
    season_of = {r["MainQuestRouteId"]: r["MainQuestSeasonId"] for r in routes}
    seasons: dict[int, list[int]] = {}
    for r in routes:
        seasons.setdefault(r["MainQuestSeasonId"], []).append(r["MainQuestRouteId"])
    main = {g["MainQuestSequenceGroupId"]: g["MainQuestSequenceId"] for g in groups if g["DifficultyType"] == 1}
    seqs: dict[int, list[dict]] = {}
    for s in sequences:
        seqs.setdefault(s["MainQuestSequenceId"], []).append(s)
    chapters: dict[int, list[dict]] = {}
    for c in sorted(chapter_rows, key=lambda c: c["SortOrder"]):
        if c["MainQuestSequenceGroupId"] not in main:
            continue
        quests = [s["QuestId"] for s in sorted(seqs.get(main[c["MainQuestSequenceGroupId"]], []), key=lambda s: s["SortOrder"])]
        chapters.setdefault(c["MainQuestRouteId"], []).append(
            {"id": c["MainQuestChapterId"], "route": c["MainQuestRouteId"], "quests": quests}
        )
    return seasons, season_of, chapters


def _titles():
    path = config.NAMES_DIR / "main_quests.json"
    try:
        return _chapter_titles(path, _version(path))
    except (OSError, ValueError, AttributeError):
        return {}


@lru_cache(maxsize=1)
def _chapter_titles(path, version):
    """Chapter titles, season titles and route characters from the game's text (names/main_quests.json)."""
    data = json.loads(path.read_bytes())
    records = data.get("records", []) if isinstance(data, dict) else data
    return {r["id"]: r for r in records if isinstance(r, dict) and isinstance(r.get("id"), int)}


@lru_cache(maxsize=1)
def _scene_quests(path, version):
    """Map scenes to quests for this edition of the installed catalog."""
    return {row["QuestSceneId"]: row["QuestId"] for row in json.loads(path.read_bytes())}


def _position(user_id):
    """The quest the save's story is at (0 if none) and the quests it has cleared."""
    try:
        with contextlib.closing(sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)) as db:
            db.execute("BEGIN")
            cleared = {q for (q,) in db.execute("select quest_id from user_quests where user_id = ? and clear_count > 0", (user_id,))}
            row = db.execute("select head_quest_scene_id from user_main_quest where user_id = ?", (user_id,)).fetchone()
    except sqlite3.Error:
        return 0, set()
    if not row or not row[0]:
        return 0, cleared
    path = config.MASTERDATA_DIR / "EntityMQuestSceneTable.json"
    try:
        scene_quests = _scene_quests(path, _version(path))
    except (OSError, ValueError):
        return 0, cleared
    return scene_quests.get(row[0], 0), cleared


def _taken_route(seasons, chapters, route_of, head, cleared):
    """The season-2 route the save has taken, or 0: the one it is on, else finished, else began."""
    if route_of.get(head) in seasons.get(SEASON2, []):
        return route_of[head]
    for r in seasons.get(SEASON2, []):
        if any(c["quests"] and c["quests"][-1] in cleared for c in chapters.get(r, [])[-1:]):
            return r
    for r in seasons.get(SEASON2, []):
        if any(q in cleared for c in chapters.get(r, []) for q in c["quests"]):
            return r
    return 0


def chapters(user_id: int, season2_route: int | None = None) -> dict:
    """The page's list: each season's chapters on the chosen season-2 route, each chapter and quest "cleared", "here", "ahead" (can be jumped to) or "passed" (behind the save, not cleared).

    A save past season 2 keeps its route for forward jumps. Rewinding to
    season 2 can select either route, including the unplayed one.
    """
    seasons, season_of, chapter_rows = _story()
    route_of = {q: c["route"] for cs in chapter_rows.values() for c in cs for q in c["quests"]}
    head, cleared = _position(user_id)
    taken = _taken_route(seasons, chapter_rows, route_of, head, cleared)
    route = season2_route if season2_route in seasons.get(SEASON2, []) else (taken or (seasons.get(SEASON2) or [0])[0])
    path = [
        q
        for s in sorted(seasons)
        for r in seasons[s]
        if len(seasons[s]) == 1 or r == route
        for c in chapter_rows.get(r, [])
        for q in c["quests"]
    ]
    # On the other route everything before season 2 is behind the save.
    season = season_of.get(route_of.get(head), 0)
    at = path.index(head) if head in path else sum(season_of[route_of[q]] < season for q in path) - 1
    titles = _titles()

    def state(q):
        if q in cleared:
            return "cleared"
        if q == head:
            return "here"
        return "ahead" if path.index(q) > at else "passed"

    out = []
    for s in sorted(seasons):
        rows = []
        for r in seasons[s]:
            if len(seasons[s]) > 1 and r != route:
                continue
            for c in chapter_rows.get(r, []):
                t = titles.get(c["id"], {})
                quests = []
                for i, q in enumerate(c["quests"], 1):
                    status = state(q)
                    earlier = s < season or (s == season and (r != route_of[head] or path.index(q) <= at))
                    quests.append(
                        {
                            "id": q,
                            "name": bunker_text.t("pods.story.quest_n", n=i),
                            "state": status,
                            "rewind": earlier and status in ("passed", "cleared"),
                        }
                    )
                states = {q["state"] for q in quests}
                cstate = "cleared" if states == {"cleared"} else "here" if "here" in states else quests[0]["state"] if quests else "passed"
                rows.append(
                    {
                        "id": c["id"],
                        "title": t.get("name") or bunker_text.t("pods.story.chapter_n", n=c["id"]),
                        "state": cstate,
                        "quests": quests,
                        "start": quests[0]["id"] if quests and quests[0]["state"] == "ahead" else 0,
                    }
                )
        first = next((titles[c["id"]] for c in chapter_rows.get(seasons[s][0], []) if c["id"] in titles), {})
        out.append(
            {
                "season": s,
                "title": first.get("season_title") or bunker_text.t("pods.story.season_n", n=s),
                "chapters": rows,
                "routes": [
                    {
                        "id": r,
                        "first": chapter_rows[r][0]["id"],
                        "last": chapter_rows[r][-1]["id"],
                        "character": next((titles[c["id"]].get("character_name") for c in chapter_rows[r] if c["id"] in titles), ""),
                    }
                    for r in seasons[s]
                    if len(seasons[s]) > 1 and chapter_rows.get(r)
                ],
            }
        )
    return {"route": route, "taken": taken, "settled": season > SEASON2, "head": head, "seasons": out}


# --- Preview and jump -------------------------------------------------------------


def _request(user_id, quest_id, season2_route, dry_run, *, rewind_from=None):
    target = {"quest_id": int(quest_id), "season2_route": int(season2_route), "dry_run": bool(dry_run)}
    if rewind_from is not None:
        target.update(rewind=True, from_quest_id=int(rewind_from))
    return {
        "action": "story_jump",
        "db_path": str(config.GAME_DB_PATH),
        "master_data_path": str(config.find_master_data_bin()),
        "user_id": int(user_id),
        "story": target,
    }


def _summary(data):
    _, _, chapter_rows = _story()
    chapter_of = {q: c["id"] for cs in chapter_rows.values() for c in cs for q in c["quests"]}
    seen = []
    for q in data.get("cleared", []):
        c = chapter_of.get(q)
        if c is not None and c not in seen:
            seen.append(c)
    span = "" if not seen else str(seen[0]) if len(seen) == 1 else f"{seen[0]}–{seen[-1]}"
    grants = [
        {
            "kind": bunker_text.t(KINDS.get(g["possession_type"], "pods.story.kind.item")),
            "name": _name(g["possession_type"], g["possession_id"]),
            "count": g["count"],
        }
        for g in data.get("grants", [])
    ]
    # Keep the translated summary and the matching possession IDs in the same
    # order. Only these exact IDs can identify a grant in the Archive.
    refs = [[{7: 1, 8: 2, 9: 3, 10: 4}.get(g["possession_type"], g["possession_type"]), g["possession_id"]] for g in data.get("grants", [])]
    return {"cleared_count": len(data.get("cleared", [])), "chapters": span, "grants": grants, "refs": refs, "gems": data.get("gems", 0)}


def preview(user_id: int, quest_id: int, season2_route: int, *, rewind_from=None) -> dict:
    """What a jump would clear and give, without writing."""
    result = _shim(_request(user_id, quest_id, season2_route, True, rewind_from=rewind_from)) or {}
    if rewind_from is not None:
        return _rewind_summary(result)
    return dict({"ok": True}, **_summary(result.get("data") or {}))


def _rewind_summary(result):
    data = result.get("data") or {}
    if data.get("rewind") is not True:
        raise StoryError(bunker_text.t("pods.story.rewind_unsupported"))
    return {"ok": True, "rewind": True, "reset_count": data["reset_count"], "carried_count": data["carried_count"]}


def jump(user_id: int, quest_id: int, season2_route: int, *, rewind_from=None) -> dict:
    """Back up the save, jump, then open the chapter under the Original calendar.

    A trial run comes first, so a refused jump leaves no backup behind.
    """
    trial = _shim(_request(user_id, quest_id, season2_route, True, rewind_from=rewind_from)) or {}
    if rewind_from is not None:
        _rewind_summary(trial)  # An older server must never interpret a rewind as a forward jump.
        backup = _backup("story rewind")
    else:
        backup = _backup()
    result = _shim(_request(user_id, quest_id, season2_route, False, rewind_from=rewind_from)) or {}
    try:
        calendar = "rebuilt" if cal.reopen_reached_chapters() else "not needed"
    except Exception as exc:  # the jump stands; the next calendar rebuild opens the chapter
        calendar = f"failed: {exc}"
    if rewind_from is not None:
        return dict(_rewind_summary(result), backup=backup, calendar=calendar)
    out = dict({"ok": True, "backup": backup, "calendar": calendar}, **_summary(result.get("data") or {}))
    out["message"] = bunker_text.t_count("pods.story.cleared_message", out["cleared_count"], backup=backup)
    return out


# --- Routes -----------------------------------------------------------------------


def _body(payload):
    return int(payload.get("quest_id") or 0), int(payload.get("season2_route") or 0)


def _rewind_from(payload):
    head = payload.get("from_quest_id")
    if type(head) is not int or head <= 0:
        raise StoryError(bunker_text.t("pods.story.rewind_refresh"))
    return head


@router.get("/story")
def open_player_in_use():
    """Programs › Story Jump: the player the game plays as."""
    return RedirectResponse(f"/users/{android_players.device_player() or 1}/story", status_code=303)


@router.get("/users/{user_id}/story")
def page(request: Request, user_id: int, route: int = 0):
    """Render the story jump page for the player."""
    view = chapters(user_id, route or None)
    return templates.TemplateResponse(request, "story_jump.html", {"active": "story", "user_id": user_id, "view": view})


@router.post("/users/{user_id}/story/preview")
def preview_route(user_id: int, payload: dict = Body(...)):  # noqa: B008 - FastAPI body dependency marker
    """Preview a story jump and report what it would change."""
    try:
        rewind_from = _rewind_from(payload) if payload.get("rewind") is True else None
        out = JSONResponse(preview(user_id, *_body(payload), rewind_from=rewind_from))
    except StoryError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    out.headers["X-Bunker-Unchanged"] = "1"  # a preview writes nothing: the game keeps playing
    return out


@router.post("/story/preview")
def live_preview_route(payload: dict = Body(...)):  # noqa: B008 - FastAPI body dependency marker
    """The page's preview, at a path of its own: android_runtime.LIVE_SAFE names it, so the game and its server play on.

    The server answers a dry run from the tables it is serving (bunker_story.go), where a jump needs it stopped.
    """
    return preview_route(int(payload.get("user") or 0) or android_players.device_player() or 1, payload)


@router.post("/users/{user_id}/story/jump")
def jump_route(user_id: int, payload: dict = Body(...)):  # noqa: B008 - FastAPI body dependency marker
    """Jump the save forward to the requested story point."""
    try:
        return jump(user_id, *_body(payload))
    except StoryError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@router.post("/users/{user_id}/story/rewind")
def rewind_route(user_id: int, payload: dict = Body(...)):  # noqa: B008 - FastAPI body dependency marker
    """Rewind to an earlier main quest, after a fresh validation and backup."""
    try:
        return jump(user_id, *_body(payload), rewind_from=_rewind_from(payload))
    except StoryError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
