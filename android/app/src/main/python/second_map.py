"""The second screen's map: a chapter's map picture with its start points, obelisks and pickups, and what the
save has reached or found. Everything here reads: the game's files (through the native library, once per bundle),
the game's tables and the save.

The game keeps a chapter's map as a picture taken from above (ui/world_map/map/wm_map_NNN and the picture its
image shows), and places every icon on it from the thing's place in the level (WorldMapMapInfo.Setup and
CalcGimmickUiPosition). `project` is that calculation.
"""
from __future__ import annotations

import contextlib
from collections import OrderedDict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from bunker_text import t
import pod_file_cache
from pod_database import database_uri

router = APIRouter()

# Mama's Room (the Portal Cage) is chapter 0 in the game's files: a map of its own, in no story route.
CAGE = 0
# A pickup's kind by the game's gimmick type (server/internal/model/gimmick.go): the icon's name, and the words.
KINDS = {1: "birds", 2: "items", 7: "hidden_birds", 8: "items", 9: "stories", 10: "archives", 11: "scarecrow"}
NAMES = {"birds": "pods.second.map.kind.birds", "items": "pods.second.map.kind.items",
         "hidden_birds": "pods.second.map.kind.hidden_birds", "stories": "pods.second.map.kind.stories",
         "archives": "pods.second.map.kind.archives", "scarecrow": "pods.second.map.kind.scarecrow",
         "other": "pods.second.map.kind.other"}
# What the Notifications list says of a kind that has something left to find.
NOTICES = {"birds": "pods.second.map.notice.birds", "items": "pods.second.map.notice.items",
           "hidden_birds": "pods.second.map.notice.hidden_birds", "stories": "pods.second.map.notice.stories",
           "archives": "pods.second.map.notice.archives", "scarecrow": "pods.second.map.notice.scarecrow",
           "other": "pods.second.map.notice.other"}
STALE_MS = 3000   # a place the game wrote longer ago than this is not shown


def project(info: dict, x: float, z: float) -> tuple[float, float]:
    """Where a place in a level (x east, z north) is on the chapter's picture as the game shows it: fractions
    from the left and from the top.

    From the game (Dark…WorldMapMapInfo, 3.7.1):
        mapScale    = imageSize.y / (2 * orthographicSize)             pixels of picture to a unit of level
        mapRotation = Quaternion.Euler(0, 0, imageDirection * 90)
        ui          = mapRotation * ((x - cameraPosition.x) * mapScale, (z - cameraPosition.z) * mapScale)
    `ui` is from the picture's middle, y up. The picture is shown turned by the same rotation (`turn`).
    """
    width, height = info["imageSize"]
    scale = height / (2 * info["orthographicSize"])
    dx, dy = (x - info["cameraPosition"][0]) * scale, (z - info["cameraPosition"][2]) * scale
    quarter = int(info.get("imageDirection", 0)) % 4
    cos, sin = ((1, 0), (0, 1), (-1, 0), (0, -1))[quarter]   # exact for quarter turns
    return 0.5 + (dx * cos - dy * sin) / width, 0.5 - (dx * sin + dy * cos) / height


def heading(info: dict, x: float, z: float, yaw: float) -> int:
    """Degrees clockwise from up, on the picture as shown, of a facing in a level (the game's yaw: 0 looks north
    along z, 90 east along x)."""
    width, height = info["imageSize"]
    (u0, v0), (u1, v1) = project(info, x, z), project(info, x + math.sin(math.radians(yaw)), z + math.cos(math.radians(yaw)))
    return round(math.degrees(math.atan2((u1 - u0) * width, -(v1 - v0) * height))) % 360


def turn(info: dict) -> int:
    """Degrees clockwise the page turns the picture, to show it as the game does (which turns it the other way
    round by quarter turns)."""
    return (360 - 90 * int(info.get("imageDirection", 0))) % 360


def _place(info, point):
    u, v = project(info, point[0], point[2])
    return {"u": round(u, 4), "v": round(v, 4)}


# --- The save -------------------------------------------------------------------

_read_lock = threading.Lock()
_read_cache = OrderedDict()
_READ_CACHE_MAX = 32


def _read_uncached(save, user_id):
    out = {"current": 0, "head": 0, "cleared": set(), "held": [], "done": set(), "bits": {}, "cage": False}
    try:
        with contextlib.closing(sqlite3.connect(database_uri(save, "mode=ro"), uri=True)) as db:
            db.execute("BEGIN")
            row = db.execute("select current_quest_scene_id, head_quest_scene_id from user_main_quest where user_id = ?", (user_id,)).fetchone()
            cleared = {q for (q,) in db.execute("select quest_id from user_quests where user_id = ? and clear_count > 0", (user_id,))}
            held = sorted(db.execute("select gimmick_sequence_schedule_id, gimmick_sequence_id from user_gimmick_sequences where user_id = ?", (user_id,)))
            done = {tuple(r) for r in db.execute(
                "select gimmick_sequence_schedule_id, gimmick_sequence_id, gimmick_id from user_gimmick_progress"
                " where user_id = ? and is_gimmick_cleared != 0", (user_id,))}
            bits = {tuple(r[:4]): r[4] for r in db.execute(
                "select gimmick_sequence_schedule_id, gimmick_sequence_id, gimmick_id, gimmick_ornament_index, progress_value_bit"
                " from user_gimmick_ornament_progress where user_id = ?", (user_id,))}
            try:
                room = db.execute("select is_current_progress from user_portal_cage where user_id = ?", (user_id,)).fetchone()
                out["cage"] = bool(room and room[0])
            except sqlite3.Error:
                pass   # a save from before the table: not in the room
    except sqlite3.Error:
        return out, False
    if row:
        out["current"], out["head"] = row[0] or row[1] or 0, row[1] or row[0] or 0
    out.update(cleared=cleared, held=held, done=done, bits=bits)
    return out, True


def _read(save, user_id):
    """What the map needs from the save, read in one go: {"current", "head": scene ids, "cleared": quest ids,
    "held": [(schedule, sequence)], "done": {(schedule, sequence, gimmick)}, "bits": {(…, ornament index): bits},
    "cage": the player is in Mama's Room}.
    A save that is not there, or is not one yet, reads as a new one. Successful reads
    are cached per save path + main/WAL stat snapshot and user id."""
    if user_id is None:
        return {"current": 0, "head": 0, "cleared": set(), "held": [], "done": set(), "bits": {}, "cage": False}
    key = (pod_file_cache.file_key(save), pod_file_cache.file_key(str(save) + "-wal"), user_id)
    with _read_lock:
        if key in _read_cache:
            _read_cache.move_to_end(key)
            return _read_cache[key]
    out, ok = _read_uncached(save, user_id)
    if ok:
        with _read_lock:
            _read_cache[key] = out
            _read_cache.move_to_end(key)
            while len(_read_cache) > _READ_CACHE_MAX:
                _read_cache.popitem(last=False)
    return out


# --- The story's shape ------------------------------------------------------------

_story_lock = threading.Lock()
_story_cache = OrderedDict()
_STORY_CACHE_MAX = 16


def _story(tables, read):
    """The story as this save plays it: chapters in order ({"id", "season", "quests"}; of a season with several
    routes, the one the save took, or its first), each scene's place in that order, and each scene's quest."""
    version = getattr(tables, "version_key", None)
    key = ("v", version, read["head"], frozenset(read["cleared"])) if version is not None else (
        "o", id(tables), read["head"], frozenset(read["cleared"]))
    with _story_lock:
        if key in _story_cache:
            stored_tables, result = _story_cache[key]
            if version is not None or stored_tables is tables:
                _story_cache.move_to_end(key)
                return result
    import android_story
    seasons, _, by_route = android_story._build_story(
        tables["MainQuestRoute"], tables["MainQuestSequenceGroup"], tables["MainQuestSequence"], tables["MainQuestChapter"])
    quest_of = {row["QuestSceneId"]: row["QuestId"] for row in tables["QuestScene"]}
    route_of = {q: c["route"] for cs in by_route.values() for c in cs for q in c["quests"]}
    chapters = []
    for season in sorted(seasons):
        routes = seasons[season]
        if len(routes) > 1:
            taken = android_story._taken_route({season: routes} if season != android_story.SEASON2 else seasons,
                                               by_route, route_of, quest_of.get(read["head"], 0), read["cleared"])
            routes = [taken if taken in routes else routes[0]]
        chapters += [{"id": c["id"], "season": season, "quests": c["quests"]} for r in routes for c in by_route.get(r, [])]
    scenes: dict[int, list] = {}
    for row in tables["QuestScene"]:
        scenes.setdefault(row["QuestId"], []).append((row.get("SortOrder", 0), row["QuestSceneId"]))
    order = {}
    for chapter in chapters:
        for quest in chapter["quests"]:
            for _, scene in sorted(scenes.get(quest, [])):
                order.setdefault(scene, len(order))
    result = (chapters, order, quest_of)
    with _story_lock:
        _story_cache[key] = (tables, result)
        _story_cache.move_to_end(key)
        while len(_story_cache) > _STORY_CACHE_MAX:
            _story_cache.popitem(last=False)
    return result


def _current(chapters, quest_of, read):
    """The chapter the save is in: the one holding its scene, or the first for a save that has not begun."""
    quest = quest_of.get(read["current"], 0)
    return next((c["id"] for c in chapters if quest in c["quests"]), chapters[0]["id"] if chapters else CAGE)


def chapters(tables, save, user_id, titles=None) -> list[dict]:
    """The chapters the map can show, Mama's Room first: {"id", "name", "group" (0, or the season), "reached",
    "current", "left" (pickups not all found, of a chapter reached)}."""
    return _listed(tables, _read(save, user_id), titles)[0]


def _listed(tables, read, titles=None):
    """The chapters (see chapters) and what is left to find in each ({chapter: {kind: n}})."""
    story, _, quest_of = _story(tables, read)
    current = _current(story, quest_of, read)
    head = quest_of.get(read["head"], 0)
    titles = titles or {}
    left = _left(tables, read)
    out = [{"id": CAGE, "name": t("pods.second.map.cage"), "group": 0, "reached": True, "current": False,
            "left": sum(left.get(CAGE, {}).values())}]
    # Reached: every chapter up to the one the save's story is at, and any with a quest it has cleared.
    furthest = max((i for i, c in enumerate(story) if c["id"] == current or head in c["quests"]), default=0)
    for index, chapter in enumerate(story):
        reached = index <= furthest or any(q in read["cleared"] for q in chapter["quests"])
        out.append({"id": chapter["id"], "name": titles.get(chapter["id"], {}).get("name") or t("pods.story.chapter_n", n=chapter["id"]),
                    "group": chapter["season"], "reached": reached, "current": chapter["id"] == current,
                    "left": sum(left.get(chapter["id"], {}).values()) if reached else 0})
    return out, left


def notices(tables, save, user_id, titles=None) -> list[dict]:
    """What is left to find in the chapters reached, a line for each kind in each chapter: [{"chapter", "name" (the
    chapter's), "kind", "text", "left"}]: the chapter the save is in first (the game's own list is about that one), then the
    others in their order. Chapters ahead of the save are left out."""
    return _notices(*_listed(tables, _read(save, user_id), titles))


def _notices(listed, left):
    return [{"chapter": c["id"], "name": c["name"], "kind": kind, "text": t(NOTICES[kind]), "left": left[c["id"]][kind]}
            for c in sorted(listed, key=lambda c: not c["current"]) if c["reached"] and c["left"] for kind in sorted(left[c["id"]])]


# --- A chapter ----------------------------------------------------------------------

_layout_lock = threading.Lock()
_layout_cache = OrderedDict()
_LAYOUT_CACHE_MAX = 8


def _build_layout(tables):
    sequences = {row["GimmickSequenceId"]: row["GimmickGroupId"] for row in tables["GimmickSequence"]}
    groups: dict[int, list] = {}
    for row in tables["GimmickGroup"]:
        groups.setdefault(row["GimmickGroupId"], []).append(row["GimmickId"])
    gimmicks = {row["GimmickId"]: row for row in tables["Gimmick"]}
    ornaments: dict[int, list] = {}
    for row in tables["GimmickOrnament"]:
        ornaments.setdefault(row["GimmickOrnamentGroupId"], []).append(row)
    return sequences, groups, gimmicks, ornaments


def _layout(tables):
    version = getattr(tables, "version_key", None)
    if version is None:
        return _build_layout(tables)
    with _layout_lock:
        if version in _layout_cache:
            _layout_cache.move_to_end(version)
            return _layout_cache[version]
    layout = _build_layout(tables)
    with _layout_lock:
        _layout_cache[version] = layout
        _layout_cache.move_to_end(version)
        while len(_layout_cache) > _LAYOUT_CACHE_MAX:
            _layout_cache.popitem(last=False)
    return layout


def _held(tables, read, chapter_id=None):
    """The pickups the game has been given, of one chapter or of all: {key: {"kind", "row" (its place in the
    game's tables), "done", "of"}}. The server gives the game the sequences that are open (a schedule that has
    begun, and whose quest, if it asks for one, is cleared: GimmickCatalog.ActiveScheduleKeys) and keeps them in
    the save; the map shows those, so it never differs from the game's own."""
    sequences, groups, gimmicks, ornaments = _layout(tables)
    found: dict[tuple, dict] = {}
    for schedule, sequence in read["held"]:
        for gimmick_id in groups.get(sequences.get(sequence), []):
            gimmick = gimmicks.get(gimmick_id)
            for row in ornaments.get(gimmick["GimmickOrnamentGroupId"], []) if gimmick else []:
                if chapter_id is not None and row["ChapterId"] != chapter_id:
                    continue
                index = row["GimmickOrnamentIndex"]
                of = max(int(row.get("Count") or 0), 1)
                bits = read["bits"].get((schedule, sequence, gimmick_id, index), 0)
                done = of if (schedule, sequence, gimmick_id) in read["done"] else min(bin(bits & (2 ** 62 - 1)).count("1"), of)
                kind = KINDS.get(gimmick["GimmickType"], "other")
                key = (gimmick["GimmickType"], row["GimmickOrnamentGroupId"], index)
                if key not in found or done > found[key]["done"]:
                    found[key] = {"kind": kind, "row": row, "done": done, "of": of}
    return found


def _pickups(tables, read, chapter_id, info):
    """A chapter's pickups as the map shows them."""
    found = _held(tables, read, chapter_id)
    return [{"type": one["kind"], **_place(info, (one["row"]["PositionX"], one["row"]["PositionY"], one["row"]["PositionZ"])),
             "done": one["done"], "of": one["of"], "name": t(NAMES[one["kind"]])} for one in (found[key] for key in sorted(found))]


def _left(tables, read) -> dict:
    """What is left to find: {chapter: {kind: how many pickups not all found}}."""
    out: dict[int, dict] = {}
    for one in _held(tables, read).values():
        if one["done"] < one["of"]:
            kinds = out.setdefault(one["row"]["ChapterId"], {})
            kinds[one["kind"]] = kinds.get(one["kind"], 0) + 1
    return out


def chapter_state(tables, save, user_id, chapter_id, files, read=None) -> dict:
    """What the map shows of a chapter: {"picture": its address or None, "turn": degrees clockwise to show it,
    "starts": [{"number", "u", "v", "locked"}], "obelisks": [{"u", "v"}], "pickups": [{"type", "u", "v", "done",
    "of", "name"}], "here": {"u", "v"} or None, "version"}. Places are fractions of the picture as shown.
    `version` changes only when something shown does."""
    info = files.world_map(chapter_id)
    out = {"picture": None, "turn": 0, "starts": [], "obelisks": [], "pickups": [], "here": None}
    if info:
        read = _read(save, user_id) if read is None else read
        story, order, quest_of = _story(tables, read)
        head = max(order.get(read["head"], -1), 0)
        levels = info.get("levels") or []
        out["picture"], out["turn"] = files.picture(chapter_id), turn(info)
        for number, level in enumerate(levels, 1):
            at = order.get(level["sceneId"])
            out["starts"].append({"number": number, **_place(info, level["startPoint"]), "locked": at is not None and at > head})
            if level.get("hasObelisk"):
                out["obelisks"].append(_place(info, level["obeliskPoint"]))
        now = order.get(read["current"])
        if now is not None and _current(story, quest_of, read) == chapter_id and read["current"]:
            behind = [(order[level["sceneId"]], i) for i, level in enumerate(levels) if order.get(level["sceneId"], now + 1) <= now]
            if behind:
                out["here"] = _place(info, levels[max(behind)[1]]["startPoint"])
        out["pickups"] = _pickups(tables, read, chapter_id, info)
    out["version"] = hashlib.sha1(json.dumps(out, sort_keys=True).encode()).hexdigest()[:12]
    return out


# --- Where the player is, live ------------------------------------------------------------

def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def live(path, now_ms: int) -> dict | None:
    """The place the game wrote (saves/map.now, map_live.c), {"x", "z", "yaw" (None until the character has
    moved)}, or None: no file, not what the game writes, or older than three seconds (the game is closed, or in
    a screen with no character, or its clock and ours disagree)."""
    try:
        data = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or isinstance(data.get("t"), bool) or not isinstance(data.get("t"), int):
        return None
    if not _number(data.get("x")) or not _number(data.get("z")) or not (data.get("yaw") is None or _number(data["yaw"])):
        return None
    if abs(now_ms - data["t"]) > STALE_MS:
        return None
    return {"x": float(data["x"]), "z": float(data["z"]), "yaw": None if data.get("yaw") is None else float(data["yaw"])}


def live_place(tables, save, user_id, chapter_id, files, values) -> dict | None:
    """Where the player is on a chapter's map as shown: {"u", "v", "turn" (degrees clockwise from up, or None)}.
    None when nothing was read, when the player is on another map (the chapter the save is in, or Mama's Room
    while the save says the player is there), or when the place is off the picture."""
    info = files.world_map(chapter_id) if values else None
    if not info:
        return None
    read = _read(save, user_id)
    story, _, quest_of = _story(tables, read)
    if chapter_id != (CAGE if read["cage"] else _current(story, quest_of, read)):
        return None
    u, v = project(info, values["x"], values["z"])
    if not (0 <= u <= 1 and 0 <= v <= 1):
        return None
    facing = None if values["yaw"] is None else heading(info, values["x"], values["z"], values["yaw"])
    return {"u": round(u, 4), "v": round(v, 4), "turn": facing}


# --- The game's files -----------------------------------------------------------------

_clock = time.monotonic
RETRY_SECONDS = 60   # a map read with a part missing is read again after this long
_partial = {}        # (the kept file's path): (when read, what was read) for maps read with a part missing


class Files:
    """Each chapter's map from the game's files: read by the native library once per bundle, and kept in a
    folder of Bunker's own (the name carries the bundle's size and date, so an updated bundle is read again)."""

    def __init__(self, assetbundle, cache, world_map, texture):
        self.assetbundle, self.cache, self.convert = Path(assetbundle), Path(cache), world_map
        self.folder = self.assetbundle / "ui" / "world_map"
        self.texture = texture

    def world_map(self, chapter: int):
        """The chapter's map as the library reads it (WorldMapToJSON), or None."""
        bundle = self.folder / "map" / f"wm_map_{int(chapter):03d}.assetbundle"
        try:
            stat = bundle.stat()
        except OSError:
            return None
        if not self.convert:
            return None
        target = self.cache / f"wm_{int(chapter):03d}-{stat.st_size}-{stat.st_mtime_ns}.json"
        partial = _partial.get(str(target))
        if partial and _clock() - partial[0] < RETRY_SECONDS:
            return partial[1]
        data = self._kept(target)
        if data is None:
            try:
                self.cache.mkdir(parents=True, exist_ok=True)
                for old in self.cache.glob(f"wm_{int(chapter):03d}-*.json"):
                    old.unlink(missing_ok=True)
                failed = str(self.convert(str(bundle), str(target)) or "")
            except OSError:
                return None
            data = None if failed else self._kept(target)
            if data is None:
                target.unlink(missing_ok=True)
                return None
        if not data.get("picture") or not data.get("levels"):
            # The picture and the level points are in other bundles than the map's own; with game files still
            # arriving they can be missing. Such a reading is not kept: the name would never change.
            target.unlink(missing_ok=True)
            _partial[str(target)] = (_clock(), data)
        return data

    @staticmethod
    def _kept(target):
        """What a kept file holds, or None: not there, or cut off while it was written (it is removed)."""
        missing = object()
        data = pod_file_cache.read_json(target, missing)
        if data is not missing:
            return data if isinstance(data, dict) else None
        try:
            raw = target.read_bytes()
        except OSError:
            # Missing or transiently unreadable: leave any kept file for a later try.
            return None
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            return None
        return parsed if isinstance(parsed, dict) else None

    def _picture_bundle(self, chapter):
        name = (self.world_map(chapter) or {}).get("picture") or ""
        bundle = (self.folder / name).resolve()
        if not name or self.folder.resolve() not in bundle.parents or bundle.suffix != ".assetbundle" or not bundle.is_file():
            return None
        return bundle

    def picture(self, chapter: int):
        """The address of the chapter's picture, or None when the files have none."""
        return f"/second/map/picture/{int(chapter)}.png" if self._picture_bundle(chapter) else None

    def picture_file(self, chapter: int):
        """The picture as a PNG file, made on first use; None when it cannot be."""
        from archive.media import Textures
        bundle = self._picture_bundle(chapter)
        if not bundle or not self.texture:
            return None
        try:
            return Textures(self.assetbundle, self.cache / "pictures", self.texture).png(
                bundle.relative_to(self.assetbundle.resolve()).as_posix(), "full")
        except (OSError, ValueError):
            return None


# --- The page's routes ------------------------------------------------------------------

def _version(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


@lru_cache(maxsize=16)
def _table(path, version):
    return json.loads(path.read_bytes()) or []


_TABLE_NAMES = ("MainQuestRoute", "MainQuestSequenceGroup", "MainQuestSequence", "MainQuestChapter", "QuestScene",
                "GimmickSequence", "GimmickGroup", "Gimmick", "GimmickOrnament")


class _Tables:
    """The game's tables by name, read once per edition of the installed game data."""

    def __init__(self, version_key):
        self.version_key = version_key
        self._rows = {}

    def __getitem__(self, name):
        if name in self._rows:
            return self._rows[name]
        from web import config
        path = config.MASTERDATA_DIR / f"EntityM{name}Table.json"
        try:
            rows = _table(path, _version(path))
        except (OSError, ValueError):
            rows = []
        self._rows[name] = rows
        return rows


_tables_lock = threading.Lock()
_tables_cache = OrderedDict()
_TABLES_CACHE_MAX = 4


def _tables():
    from web import config
    root = Path(config.MASTERDATA_DIR)
    key = (str(root.resolve()), tuple(pod_file_cache.file_key(root / f"EntityM{name}Table.json") for name in _TABLE_NAMES))
    with _tables_lock:
        if key in _tables_cache:
            _tables_cache.move_to_end(key)
            return _tables_cache[key]
    tables = _Tables(key)
    with _tables_lock:
        _tables_cache[key] = tables
        _tables_cache.move_to_end(key)
        while len(_tables_cache) > _TABLES_CACHE_MAX:
            _tables_cache.popitem(last=False)
    return tables


def _save():
    import android_players
    from web import config
    return str(config.GAME_DB_PATH), android_players.device_player()


def _files():
    import android_archive
    import android_runtime
    from web import config
    root = android_archive.revision_root(Path(android_runtime._asset_root or config.ASSETS_DIR.parent))
    return Files(root / "assetbundle", config.DATA_DIR / "second", android_runtime.WORLD_MAP, android_runtime.TEXTURE)


def _titles():
    import android_story
    return android_story._titles()


@router.get("/second/map")
async def map_tab(request: Request):
    import second_tabs
    return second_tabs.page(request, "second_map.html", "map")


@router.get("/second/map/state")
def state(chapter: int | None = None):
    tables, (save, user_id), files = _tables(), _save(), _files()
    read = _read(save, user_id)
    listed, left = _listed(tables, read, _titles())
    known = {c["id"] for c in listed}
    if chapter not in known:
        chapter = next((c["id"] for c in listed if c["current"]), CAGE)
    return JSONResponse({"chapter": chapter, "chapters": listed, "notices": _notices(listed, left),
                         **chapter_state(tables, save, user_id, chapter, files, read=read)})


def _live_path():
    from web import config
    return Path(config.GAME_DB_PATH).parent / "map.now"   # FilesStore.data: DisplayPatch.mapLivePaths


def _now_ms() -> int:
    return int(time.time() * 1000)


@router.get("/second/map/live")
def live_state(chapter: int):
    """Where the player is on the chapter's map now; asked several times a second while the map shows."""
    tables, (save, user_id), files = _tables(), _save(), _files()
    here = live_place(tables, save, user_id, chapter, files, live(_live_path(), _now_ms()))
    return JSONResponse({"here": here}, headers={"Cache-Control": "no-store"})


@router.get("/second/map/picture/{chapter}.png")
def picture(chapter: int):
    path = _files().picture_file(chapter)
    if not path:
        return Response(status_code=404)
    return FileResponse(path, media_type="image/png")

