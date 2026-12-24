"""The second screen's Battle tab: the fight the game is in.

Two things are shown. The live values (HP, cooldowns, the wave) come from the game's own process, which writes
them to a small file beside the saves twice a second while the second screen is open (battle_live.c); values
older than three seconds are not shown. The quest's card (its name, missions, enemies, drops and the deck brought)
comes from the save and the game's tables: the save has no single "current quest", so the fight is placed from its
quest rows, the server's notes and the battle flag (current).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
import time
from functools import lru_cache
from pathlib import Path

from bunker_text import t
from fastapi import APIRouter, Request
from pod_database import database_uri

router = APIRouter()

STALE_MS = 3000  # live values older than this are not shown
ACTIVE = 1  # model.UserQuestStateType Active: the quest is in play
QUEST_DECK, ARENA_DECK = 1, 2  # model.DeckType
QUEST_COPY_BASE, QUEST_COPY_STEP = 1_000_000_000, 10_000_000  # store.OriginalQuest: an earlier run's copy of a quest
BOSS = 2  # m_battle_npc_deck_character_type BattleEnemyType
ALL_MISSIONS = 9999  # the mission for clearing the others: the game's quest screen does not list it
# m_weapon AttributeType -> the simulator's element name
ELEMENTS = {1: "dark", 2: "fire", 3: "light", 5: "water", 6: "wind"}
ELEMENT_NAMES = {
    "dark": "common.element.dark",
    "fire": "common.element.fire",
    "light": "common.element.light",
    "water": "common.element.water",
    "wind": "common.element.wind",
}
# The element that does more damage to each (the simulator's ADV, deckbuilder/sim/rules.py: its module needs the
# simulator's whole data loaded, so the five pairs are kept here and a test holds the two together).
WEAK_TO = {"dark": "light", "light": "dark", "fire": "water", "water": "wind", "wind": "fire"}
KIND_NAMES = {
    "main": "pods.second.battle.kind.main",
    "event": "pods.second.battle.kind.event",
    "extra": "pods.second.battle.kind.extra",
    "bighunt": "pods.second.battle.kind.bighunt",
    "arena": "pods.second.battle.kind.arena",
    "other": "pods.second.battle.kind.other",
}
# The game's WeaponType
WEAPON_NAMES = {
    1: "pods.second.battle.weapon.sword",
    2: "pods.second.battle.weapon.spear",
    3: "pods.second.battle.weapon.large_sword",
    4: "pods.second.battle.weapon.fist",
    5: "pods.second.battle.weapon.staff",
    6: "pods.second.battle.weapon.gun",
}
# model.PossessionType -> the names file its ids are in (plain and "enhanced" pieces alike)
POSSESSION_KINDS = {
    1: "costumes",
    7: "costumes",
    2: "weapons",
    8: "weapons",
    3: "companions",
    9: "companions",
    4: "parts",
    10: "parts",
    5: "materials",
    6: "consumables",
    13: "important_items",
    14: "thoughts",
    16: "premium_items",
}
PAID_GEM, FREE_GEM = 11, 12
# What a quest mission's {0} stands for, by QuestMissionConditionType; any other type's is the number itself.
MISSION_CHARACTER, MISSION_ELEMENT, MISSION_WEAPON = (4, 61), (5, 19), (10, 65)
NO_ONE_DOWN = 1  # "Clear with {0} or fewer incapacitations": with 0 the game says it in words


# --- The live values ----------------------------------------------------------------------


def live(path, now_ms: int) -> dict | None:
    """The values the game wrote, or None when there is no usable recent file.

    None when there is no file, not what the game writes, or older than three seconds (the fight is
    over, the game is closed, or its clock and ours disagree).
    """
    try:
        data = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or isinstance(data.get("t"), bool) or not isinstance(data.get("t"), int):
        return None
    if not isinstance(data.get("party"), list) or not isinstance(data.get("enemies"), list):
        return None
    return data if abs(now_ms - data["t"]) <= STALE_MS else None


# --- Which fight --------------------------------------------------------------------------


def _ext(db, user_id) -> dict:
    """Bunker's own notes in the save (store.ExtState); {} when there are none."""
    try:
        row = db.execute("select data from user_bunker_ext where user_id = ?", (user_id,)).fetchone()
        data = json.loads(row[0]) if row else {}
    except (sqlite3.Error, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _part(data, *keys) -> dict:
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def _int(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _one(db, sql, user_id, default=0):
    try:
        row = db.execute(sql, (user_id,)).fetchone()
    except sqlite3.Error:
        return default
    return row[0] if row and len(row) == 1 else row or default


def current(save, user_id) -> dict | None:  # noqa: PLR0911 - one return per save state
    """The fight or quest the save is in.

    Returns {"kind": "main" | "event" | "extra" | "bighunt" | "arena", "quest_id", "deck_type",
    "deck_number", "fighting"} (an Arena fight also has "opponent": costume ids, a Subjugation one
    "big_hunt_quest_id"). None when nothing is in play. "fighting" is the save's battle flag: a story
    quest stays in play between its fights.
    """
    if user_id is None:
        return None
    try:
        with contextlib.closing(sqlite3.connect(database_uri(save, "mode=ro"), uri=True)) as db:
            db.execute("BEGIN")
            fighting = bool(_one(db, "select is_active from user_battle where user_id = ?", user_id))
            quest = db.execute(
                "select quest_id, user_deck_number, latest_start_datetime from user_quests where user_id = ?"
                " and quest_state_type = ? order by latest_start_datetime desc, quest_id desc limit 1",
                (user_id, ACTIVE),
            ).fetchone()
            if quest is None and _one(db, "select progress_quest_scene_id from user_main_quest where user_id = ?", user_id):
                # A cleared quest stays cleared while it is played again; the save keeps the scene it is at until it
                # is finished or quit. The quest is the one started last.
                quest = db.execute(
                    "select quest_id, user_deck_number, latest_start_datetime from user_quests where user_id = ? and latest_start_datetime > 0"
                    " order by latest_start_datetime desc, quest_id desc limit 1",
                    (user_id,),
                ).fetchone()
            event = _one(db, "select current_quest_id from user_event_quest where user_id = ?", user_id)
            extra = _one(db, "select current_quest_id from user_extra_quest where user_id = ?", user_id)
            hunt = _one(
                db,
                "select current_big_hunt_quest_id, deck_type, deck_number, latest_version from user_big_hunt_state where user_id = ?",
                user_id,
                None,
            )
            ext = _ext(db, user_id)
            # An Arena battle started and not finished (upstream's pvp_battles, Bunker 2.8.0 on).
            try:
                arena = db.execute(
                    "select defender_costume_ids from pvp_battles where attacker_user_id = ? and state = 0 order by battle_id desc limit 1",
                    (user_id,),
                ).fetchone()
            except sqlite3.Error:
                arena = None
    except sqlite3.Error:
        return None
    # The deck the server noted at the start of the wave being fought says what kind of fight it is: an opponent
    # or a Subjugation quest stays noted when the game is closed in such a fight, and must not place a later one.
    note = _part(ext, "quest", "battle")
    noted = (_int(note.get("deckType")), _int(note.get("deckNumber"))) if fighting else (0, 0)
    pvp = _part(ext, "pvp")
    if fighting and arena and noted[0] == ARENA_DECK:
        try:
            costumes = json.loads(arena[0])
        except (ValueError, TypeError):
            costumes = []
        return {
            "kind": "arena",
            "quest_id": None,
            "deck_type": ARENA_DECK,
            "deck_number": noted[1],
            "fighting": True,
            "opponent": [c for c in costumes if _int(c)] if isinstance(costumes, list) else [],
        }
    if fighting and _int(pvp.get("opponent")) and noted[0] == ARENA_DECK:  # a save from Bunker 2.7.0 or earlier
        costumes = _part(pvp, "battleDeck").get("costumes")
        return {
            "kind": "arena",
            "quest_id": None,
            "deck_type": ARENA_DECK,
            "deck_number": noted[1],
            "fighting": True,
            "opponent": [c for c in costumes if _int(c)] if isinstance(costumes, list) else [],
        }
    if hunt and hunt[0] and (quest is None or _int(hunt[3]) >= _int(quest[2])):
        return {
            "kind": "bighunt",
            "quest_id": None,
            "big_hunt_quest_id": hunt[0],
            "deck_type": hunt[1],
            "deck_number": hunt[2],
            "fighting": fighting,
        }
    if quest is None:
        # The battle flag alone places nothing: the server leaves it on when a fight is quit.
        return None
    # The deck of the waves fought so far is the server's note; before the first wave, the quest's own row.
    mine = noted[0] and noted[1] and noted[0] != ARENA_DECK
    return {
        "kind": "event" if quest[0] == event else "extra" if quest[0] == extra else "main",
        "quest_id": quest[0],
        "deck_type": noted[0] if mine else QUEST_DECK,
        "deck_number": noted[1] if mine else quest[1],
        "fighting": fighting,
    }


# --- The card -----------------------------------------------------------------------------


def _name(tables, kind, item) -> str:
    """A name from the game's text, or "" when it has none."""
    return tables.name(kind, item) if tables._names(kind).get(item) else ""  # noqa: SLF001 - table lookup helper


def _mission_text(tables, mission) -> str:
    text = _name(tables, "quest_missions", mission["QuestMissionId"])
    if "{0}" not in text:
        return text
    kind, value = mission.get("QuestMissionConditionType"), mission.get("ConditionValue", 0)
    group = sorted(
        tables.grp("QuestMissionConditionValueGroup", "QuestMissionConditionValueGroupId").get(
            mission.get("QuestMissionConditionValueGroupId"), ()
        ),
        key=lambda r: r["SortOrder"],
    )
    values = [r["ConditionValue"] for r in group] or [value]
    if kind == NO_ONE_DOWN and value == 0:
        return t("pods.second.battle.mission.none_down")
    if kind in MISSION_CHARACTER:
        words = [_name(tables, "characters", v) or str(v) for v in values]
    elif kind in MISSION_ELEMENT:
        words = [t(ELEMENT_NAMES[ELEMENTS[v]]) if v in ELEMENTS else str(v) for v in values]
    elif kind in MISSION_WEAPON:
        words = [t(WEAPON_NAMES[v]) if v in WEAPON_NAMES else str(v) for v in values]
    else:
        words = [str(v) for v in values]
    filled = words[0]
    for word in words[1:]:
        filled = t("pods.second.battle.or", a=filled, b=word)
    return text.replace("{0}", filled)


def _missions(tables, quest, done) -> list:
    out = []
    by_id = tables.idx("QuestMission", "QuestMissionId")
    for row in sorted(
        tables.grp("QuestMissionGroup", "QuestMissionGroupId").get(quest.get("QuestMissionGroupId"), ()), key=lambda r: r["SortOrder"]
    ):
        mission = by_id.get(row["QuestMissionId"])
        if not mission or mission.get("QuestMissionConditionType") == ALL_MISSIONS:
            continue
        text = _mission_text(tables, mission)
        if text:
            out.append({"text": text, "done": row["QuestMissionId"] in done})
    return out


@lru_cache(maxsize=4)
def _npc(tables):
    """The enemy decks' tables by their keys, read once per Tables."""
    key = lambda r, column: (r["BattleNpcId"], r[column])
    return {
        "decks": {(r["BattleNpcId"], r["DeckType"], r["BattleNpcDeckNumber"]): r for r in tables.T("BattleNpcDeck")},
        "members": {key(r, "BattleNpcDeckCharacterUuid"): r for r in tables.T("BattleNpcDeckCharacter")},
        "bosses": {
            key(r, "BattleNpcDeckCharacterUuid") for r in tables.T("BattleNpcDeckCharacterType") if r.get("BattleEnemyType") == BOSS
        },
        "costumes": {key(r, "BattleNpcCostumeUuid"): r["CostumeId"] for r in tables.T("BattleNpcCostume")},
        "weapons": {key(r, "BattleNpcWeaponUuid"): r["WeaponId"] for r in tables.T("BattleNpcWeapon")},
    }


def _enemy(tables, npc, npc_id, uuid) -> dict | None:
    member = npc["members"].get((npc_id, uuid))
    if not member:
        return None
    out = {
        "name": _name(tables, "costumes", npc["costumes"].get((npc_id, member.get("BattleNpcCostumeUuid")))),
        "boss": (npc_id, uuid) in npc["bosses"],
    }
    weapon = tables.idx("Weapon", "WeaponId").get(npc["weapons"].get((npc_id, member.get("MainBattleNpcWeaponUuid"))))
    element = ELEMENTS.get(weapon.get("AttributeType")) if weapon else None
    if element:
        out.update(element=element, element_name=t(ELEMENT_NAMES[element]))
        weak = WEAK_TO.get(element)
        if weak:
            out.update(weak_to=weak, weak_name=t(ELEMENT_NAMES[weak]))
    return out


def _waves(tables, quest_id) -> list:
    """The enemies of each wave, scene by scene in the quest's order."""
    npc, out = _npc(tables), []
    battles = tables.idx("Battle", "BattleId")
    for scene in sorted(tables.grp("QuestScene", "QuestId").get(quest_id, ()), key=lambda r: r["SortOrder"]):
        for link in tables.grp("QuestSceneBattle", "QuestSceneId").get(scene["QuestSceneId"], ()):
            for wave in sorted(tables.grp("BattleGroup", "BattleGroupId").get(link["BattleGroupId"], ()), key=lambda r: r["WaveNumber"]):
                battle = battles.get(wave["BattleId"])
                deck = npc["decks"].get((battle["BattleNpcId"], battle["DeckType"], battle["BattleNpcDeckNumber"])) if battle else None
                enemies = (
                    [_enemy(tables, npc, battle["BattleNpcId"], deck.get(f"BattleNpcDeckCharacterUuid{i:02d}")) for i in (1, 2, 3)]
                    if deck
                    else []
                )
                enemies = [e for e in enemies if e]
                if enemies:
                    out.append(enemies)
    return out


def _possession(tables, kind, item) -> str:
    if kind == FREE_GEM:
        return t("pods.gift.gems")
    if kind == PAID_GEM:
        return t("pods.gift.paid_gems")
    return _name(tables, POSSESSION_KINDS.get(kind, ""), item) if kind in POSSESSION_KINDS else ""


def _drops(tables, quest) -> dict:
    """The drops the quest's own screen lists: first-clear rewards and pickup rewards.

    What may also drop is the server's to say: it is worked out there, from tables this side does not
    read.
    """
    out = {}
    first = [
        {"name": _possession(tables, r["PossessionType"], r["PossessionId"]), "count": r.get("Count", 0)}
        for r in sorted(
            tables.grp("QuestFirstClearRewardGroup", "QuestFirstClearRewardGroupId").get(quest.get("QuestFirstClearRewardGroupId"), ()),
            key=lambda r: r["SortOrder"],
        )
    ]
    rewards = tables.idx("BattleDropReward", "BattleDropRewardId")
    pickup = []
    for row in sorted(
        tables.grp("QuestPickupRewardGroup", "QuestPickupRewardGroupId").get(quest.get("QuestPickupRewardGroupId"), ()),
        key=lambda r: r["SortOrder"],
    ):
        reward = rewards.get(row["BattleDropRewardId"])
        if reward:
            pickup.append({"name": _possession(tables, reward["PossessionType"], reward["PossessionId"]), "count": reward.get("Count", 0)})
    for key, items in (("first_clear", first), ("pickup", pickup)):
        kept = [i for i in items if i["name"]]
        if kept:
            out[key] = kept
    return out


def _deck(tables, save, user_id, deck_type, deck_number) -> list:
    """The deck brought, as the Deck Builder shows a deck: each character's portrait and the icons of what it holds."""
    if not deck_type or not deck_number:
        return []
    from deckbuilder import model  # noqa: PLC0415 - lazy save model import

    out = []
    try:
        with contextlib.closing(model.connect_ro(save)) as db:
            for character in model.Deck(model.Save(db, user_id), deck_type, deck_number).characters():
                if character is None or not character.costume or not character.costume.id:
                    continue
                pieces = (
                    [("weapon", character.main_weapon)]
                    + [("weapon", w) for w in character.subs]
                    + [("companion", character.companion)]
                    + [("memoir", m) for m in character.memoirs]
                    + [("debris", character.debris)]
                )
                names = {"weapon": "weapons", "companion": "companions", "memoir": "parts", "debris": "thoughts"}
                out.append(
                    {
                        "name": _name(tables, "costumes", character.costume.id),
                        "portrait": f"/decks/portrait/{character.costume.id}.png",
                        "pieces": [
                            {"kind": kind, "name": _name(tables, names[kind], piece.id), "icon": f"/decks/icon/{kind}/{piece.id}.png"}
                            for kind, piece in pieces
                            if piece and piece.id
                        ],
                    }
                )
    except (sqlite3.Error, OSError, KeyError, TypeError):
        return []
    return out


def _done_missions(save, user_id, quest_id) -> set:
    try:
        with contextlib.closing(sqlite3.connect(database_uri(save, "mode=ro"), uri=True)) as db:
            return {
                m
                for (m,) in db.execute(
                    "select quest_mission_id from user_quest_missions where user_id = ? and quest_id = ? and is_clear != 0",
                    (user_id, quest_id),
                )
            }
    except sqlite3.Error:
        return set()


def card(tables, save, user_id, current: dict) -> dict:
    """The fight's card as a dictionary.

    Contains {"name", "kind", "missions": [{"text", "done"}], "waves": [[{"name", "boss", "element",
    "element_name", "weak_to", "weak_name"}]], "drops": {"first_clear": [{"name", "count"}], "pickup": […]},
    "deck": [{"name", "portrait", "pieces": [{"kind", "name", "icon"}]}]}. A key is absent when there is
    nothing for it: an Arena fight has no missions or drops, an enemy without a known weapon no element.
    """
    kind, quest_id = current["kind"], current.get("quest_id")
    out = {"name": t(KIND_NAMES[kind]) if kind in ("arena", "bighunt", "other") else "", "kind": kind}
    quests = tables.idx("Quest", "QuestId")
    if kind == "bighunt":
        hunt = tables.idx("BigHuntQuest", "BigHuntQuestId").get(current.get("big_hunt_quest_id"))
        quest_id = hunt["QuestId"] if hunt else None
    elif kind == "arena":
        enemies = [{"name": _name(tables, "costumes", c), "boss": False} for c in current.get("opponent", ()) if c]
        if enemies:
            out["waves"] = [enemies]
    played = quest_id
    if quest_id is not None and quest_id not in quests and quest_id >= QUEST_COPY_BASE:
        quest_id %= QUEST_COPY_STEP  # an earlier run's copy: the quest it was made from
    quest = quests.get(quest_id)
    if quest:
        if kind == "main" and any(r["QuestId"] == quest_id for r in tables.T("EventQuestSequence")):
            out["kind"] = "event"
        if kind != "bighunt":
            out["name"] = _name(tables, "quests", quest_id)
            missions = _missions(tables, quest, _done_missions(save, user_id, played))
            drops = _drops(tables, quest)
            if missions:
                out["missions"] = missions
            if drops:
                out["drops"] = drops
        waves = _waves(tables, quest_id)
        if waves:
            out["waves"] = waves
    deck = _deck(tables, save, user_id, current.get("deck_type"), current.get("deck_number"))
    if deck:
        out["deck"] = deck
    return out


# --- The page's routes --------------------------------------------------------------------


@lru_cache(maxsize=2)
def _tables_for(master, names, version):
    from deckbuilder.tables import Tables  # noqa: PLC0415 - lazy tables reader import

    return Tables(master, names)


def _stamp(path):
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    return stat.st_size, stat.st_mtime_ns


def _tables():
    """The game's tables and names; made again when the installed game data changes."""
    from lunar_base.web import config  # noqa: PLC0415 - lazy Lunar Base config import

    _names_ready()
    stamps = tuple(
        _stamp(p)
        for p in (
            config.MASTERDATA_DIR / "EntityMQuestTable.json",
            config.NAMES_DIR / "quests.json",
            config.NAMES_DIR / "quest_missions.json",
            config.NAMES_DIR / "costumes.json",
        )
    )
    return _tables_for(config.MASTERDATA_DIR, config.NAMES_DIR, stamps)


_names_checked = None


def _names_ready():
    """Ensure quest and mission names exist, extracting them when the game data changes.

    They are not among those Pod Programs prepares: taken from the game's text the first time, and again
    when the game data changes (as android_missions does for its own).
    """
    global _names_checked  # noqa: PLW0603 - module-level names stamp
    from lunar_base.web import config  # noqa: PLC0415 - lazy Lunar Base config import

    source = _stamp(config.MASTERDATA_DIR / "EntityMQuestTable.json")
    if source is None or source == _names_checked:
        return
    _names_checked = source
    for kind in ("quests", "quest_missions"):
        path = config.NAMES_DIR / f"{kind}.json"
        # The extractor exits when the game's text is not there: the card shows without names.
        with contextlib.suppress(Exception, SystemExit):
            if path.is_file() and path.stat().st_mtime_ns >= source[1]:
                continue
            from archive.regions import game_text  # noqa: PLC0415 - deferred until name extraction
            from tools import extract_names  # noqa: PLC0415 - deferred until name extraction

            config.NAMES_DIR.mkdir(parents=True, exist_ok=True)
            with contextlib.redirect_stdout(None):
                extract_names.extract_kind(kind, config.MASTERDATA_DIR, game_text(config.REVISIONS_DIR, extract_names), config.NAMES_DIR)


def _save():
    import android_players  # noqa: PLC0415 - lazy Android runtime import
    from lunar_base.web import config  # noqa: PLC0415 - lazy Lunar Base config import

    return str(config.GAME_DB_PATH), android_players.device_player()


def _live_path():
    from lunar_base.web import config  # noqa: PLC0415 - lazy Lunar Base config import

    return Path(config.GAME_DB_PATH).parent / "battle.now"  # FilesStore.data: DisplayPatch.battleLivePaths


def _now_ms() -> int:
    return int(time.time() * 1000)


_card_cache: dict = {}


def _card(now):
    """The card for the fight the save is in, worked out again only when the save or the fight changes."""
    save, user_id = _save()
    key = (json.dumps(now, sort_keys=True), user_id, _stamp(save), _stamp(save + "-wal"), id(_tables()))
    if _card_cache.get("key") != key:
        _card_cache.clear()
        _card_cache.update(key=key, card=card(_tables(), save, user_id, now))
    return _card_cache["card"]


def battle_on() -> bool:
    """Whether a fight is running now: the game is writing live values.

    The save's battle flag does not say so: the server leaves it on when a fight is quit or the game is
    closed in one.
    """
    try:
        return live(_live_path(), _now_ms()) is not None
    except Exception:  # a save being replaced, a player not chosen yet: no fight
        return False


@router.get("/second/battle")
async def battle_tab(request: Request):
    """Render the Battle tab page."""
    import second_tabs  # noqa: PLC0415 - deferred until Battle tab page render

    return second_tabs.page(request, "second_battle.html", "battle")


@router.get("/second/battle/state")
async def battle_state():
    """{"live": the game's values or null, "card": the fight's card or null, "version": changes when the card does}."""
    try:
        values = live(_live_path(), _now_ms())
        now = current(*_save())
        shown = _card(now) if now else None
    except Exception:
        return {"live": None, "card": None, "version": ""}
    version = hashlib.sha1(json.dumps(shown, sort_keys=True).encode(), usedforsecurity=False).hexdigest()[:12] if shown else ""
    return {"live": values, "card": shown, "version": version}
