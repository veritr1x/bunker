"""Mods › World › Story characters: another character in place of one the main story gives you.

The story's maps and the Cage name who stands where by actor object
(m_actor_object), and an actor names its 3D model (m_actor.ActorAssetId) and
the gestures the story plays on it (m_actor_animation, found by their own
names, whatever the model). So a replaced protagonist gets a stand-in actor:
the protagonist's row, gestures and side-view controllers with the chosen
costume's model, and every actor object of the protagonist points at it.
Costumes and their battles are never touched: they keep their own actors.

The story shows a protagonist in more than one look (the opening's girl is
ch004002, the one you walk the Cage as ch004001), each an actor of its own.
Every look of the protagonist's model family that the story places gets a
stand-in, so the choice holds from the first scene on.

One look is never seen: ch019051 walks behind Fio through the last chapter,
and that map's script (maintw001012_01, actor_invisible) switches its model
off by the scene path of the model's own name. Under another model's name
the path finds nothing and the story shows a second Fio (reincomp issue 57),
so it gets no stand-in (UNSEEN).

A model walks with its own family's field motions (3d/motion/<family>/
tw01_<family>_ac). Families that have none (2B, 9S, A2 and other guests)
walk like Hina or Yuzuki. The protagonist's own clips (gestures, the story's
scenes) are played from copies fitted to the model, so it keeps its own size:
the server builds all of these from the same setting
(internal/translation/motions.go, motionclips.go), and the stand-in's
gestures are named by the copies' names here.

Hina and Yuzuki run the second season's tower with run variations, a part the
game gives no other model, and the tower's scripts switch it for their actor
objects without asking whether it is there. With someone else in their place
the server serves those scripts without the switches
(internal/translation/runswitches.go): a scene whose switch failed never ended.

Mama, Papa and Carrier are no costumes: they are named by their actor, as a
negative number (SIDE), both as someone to replace and as someone to play.
Their bodies are nothing like a person's, so no clip of one fits the other:
played as one of them, a character's stand-in moves with that one's own
gestures and nothing is fitted. Replaced, they get no stand-in: the game
finds the one that follows you by its actor, not by a place in a scene, so
their own actor rows take the chosen model, and the server serves that
model's walk under their controller's name (bunker_story_characters.go).
"""

from __future__ import annotations

import android_runtime as runtime
import bunker_text
from patcher import patch_masterdata as pm

# The main characters, by their own costumes: the ones the story follows (you walk its maps and the Cage as
# most of them). "Play the story as" sets all of these at once.
MAIN = (10105, 10112, 10111, 10113, 10114, 10104)  # the girl, Fio, Levania, Hina, Yuzuki, Argo
# The other characters the story's 3D scenes show, each set on its own.
OTHERS = (10115, 10100, 10103, 10120, 10106, 10121, 10118, 10108, 10102, 10110, 10116, 10117, 10107, 10109, 10101, 10119)
PROTAGONISTS = MAIN + OTHERS
# Mama, Papa and Carrier, each by minus the actor that is shown when they are chosen, and the model families the
# story places them as (Mama has two).
SIDE = {-4001001: ("ma001", "ma003"), -4004001: ("ma004",), -4002001: ("ma002",)}
SIDE_ICONS = {-4001001: "ma001001", -4004001: "ma004001", -4002001: "ma002001"}  # ui/actor/<model>: the game's icon of each
CHARACTERS = PROTAGONISTS + tuple(SIDE)
PLAIN = "ma"  # model families with a body of their own kind: nothing of a person's motions fits them, nor theirs a person
KEEP = "original"  # a character's choice on the page: stay as the story has them, whatever "Play the story as" says
GESTURES = "general)anim_tw_"  # a field gesture's clip: general)anim_tw_<family>_<move>
FAMILY = 5  # of a model's asset id: "ch004" of "ch004001", the character whatever the look
# Looks a map hides by the model's name, so they keep their model: every such path in the game's event maps
# (eventmap/, 2,220 bundles, all read 2026-12-27) names ch019051 or ch051053, and only the first is a protagonist's.
UNSEEN = frozenset({"ch019051"})


def choices(settings):
    """The setting as {protagonist costume id: replacement costume id}, without the ones left as they are."""
    raw = (settings or {}).get("storyCharacters") or {}
    out = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            try:
                protagonist, costume = int(key), int(value)
            except (TypeError, ValueError):
                continue
            if protagonist in CHARACTERS and (costume > 0 or costume in SIDE) and costume != protagonist:
                out[protagonist] = costume
    return out


def normal(settings):
    """The setting as mods.json and challenges.json keep it: {"<protagonist>": costume}, sorted."""
    return {str(k): v for k, v in sorted(choices(settings).items())}


def effective(everyone, picks):
    """What the page's choices come to, as normal() keeps it.

    everyone: the costume for every main character (0: as the story has them); picks: {"<character>": "" (as
    everyone, or as the story has them for the others) | KEEP | costume}.
    """
    out = {}
    for character in CHARACTERS:
        pick = picks.get(str(character)) or ""
        if pick == KEEP:
            continue
        try:
            costume = int(pick) if pick else (int(everyone or 0) if character in MAIN else 0)
        except (TypeError, ValueError):
            continue
        if costume:
            out[str(character)] = costume
    return normal({"storyCharacters": out})


def picked(settings):
    """The page's choice for each character, from the saved setting: the inverse of effective()."""
    chosen, everyone = choices(settings), int((settings or {}).get("storyCharacter") or 0)
    out = {}
    for character in CHARACTERS:
        costume = chosen.get(character)
        follows = everyone if character in MAIN and everyone != character else 0
        out[character] = "" if costume == (follows or None) else KEEP if costume is None else costume
    return out


def active(settings):
    """Whether any story character replacement is enabled."""
    return bool(choices(settings))


def _row(columns, record):
    return [record[name] for name in columns]


def apply(toc, blob, changed, settings):
    """Puts the stand-ins into the game data. Returns how many protagonists were replaced."""
    import android_challenges as ch  # noqa: PLC0415 - avoids circular import with android_challenges

    chosen = choices(settings)
    if not chosen:
        return 0
    rec = lambda table: ch.records(toc, blob, changed, table)
    costumes = {r["CostumeId"]: r["ActorId"] for r in rec("m_costume")}
    actors = {r["ActorId"]: r for r in rec("m_actor")}
    placed = {r["ActorId"] for r in rec("m_actor_object")}
    family = lambda actor: actors[actor]["ActorAssetId"][:FAMILY]
    actor_of = lambda ident: -ident if ident < 0 else costumes.get(ident)
    pairs, replaced = {}, 0  # a look of a protagonist (its actor) -> the chosen costume's actor
    recast = {}  # an actor of Mama's kind -> the actor whose model it takes, in its own row
    for protagonist, costume in sorted(chosen.items()):
        source, model = actor_of(protagonist), actor_of(costume)
        if source not in actors or model not in actors or actors[source]["ActorAssetId"] == actors[model]["ActorAssetId"]:
            continue
        replaced += 1
        families = SIDE.get(protagonist) or (family(source),)
        if protagonist in SIDE:
            # The one that follows you is found by its actor, not by a place in a scene: its own rows take the model.
            for look in sorted(actors):
                if family(look) in families:
                    recast.setdefault(look, model)
            continue
        for look in sorted(actors):
            shown = actors[look]["ActorAssetId"]
            if look in placed and family(look) in families and shown not in UNSEEN and shown != actors[model]["ActorAssetId"]:
                pairs.setdefault(look, model)
    if not pairs and not recast:
        return 0
    if recast:
        ch._rewrite(  # noqa: SLF001 - shared internal table rewriter
            toc,
            blob,
            changed,
            "m_actor",
            lambda row: (
                {
                    "ActorAssetId": actors[recast[row["ActorId"]]]["ActorAssetId"],
                    "AnimatorAssetPath": actors[recast[row["ActorId"]]]["AnimatorAssetPath"],
                }
                if row["ActorId"] in recast
                else None
            ),
        )
    if not pairs:
        return replaced
    animations, controllers = rec("m_actor_animation"), rec("m_actor_animation_controller")
    next_actor = max(actors) + 1
    next_animation = max(r["ActorAnimationId"] for r in animations) + 1
    next_controller = max(r["ActorAnimationControllerId"] for r in controllers) + 1
    stand_in, new_actors, new_animations, new_controllers = {}, [], [], []
    for source, model in pairs.items():
        actor = stand_in[source] = next_actor
        next_actor += 1
        new_actors.append(
            {
                **actors[source],
                "ActorId": actor,
                "ActorAssetId": actors[model]["ActorAssetId"],
                "AnimatorAssetPath": actors[model]["AnimatorAssetPath"],
            }
        )
        own, shown = family(source), family(model)
        if own.startswith(PLAIN) or shown.startswith(PLAIN):
            # Mama's kind on either side: the shown model's own gestures and controllers, as they are.
            for r in animations:
                if r["ActorId"] == model:
                    new_animations.append({**r, "ActorAnimationId": next_animation, "ActorId": actor})
                    next_animation += 1
            for r in controllers:
                if r["ActorId"] == model:
                    new_controllers.append({**r, "ActorAnimationControllerId": next_controller, "ActorId": actor})
                    next_controller += 1
            continue
        for r in animations:
            if r["ActorId"] != source or (own != shown and r["IsDefault"]):
                continue  # how it stands, walks and runs by default is the model's own way, not the protagonist's
            path = r["AssetPath"]
            if own != shown and path.startswith(f"{GESTURES}{own}_"):
                # The server's copy of the gesture at the model's size (translation/motions.go: scaledClipPath).
                path = f"{GESTURES}{shown}_from_{own}_" + path[len(f"{GESTURES}{own}_") :]
            new_animations.append({**r, "ActorAnimationId": next_animation, "ActorId": actor, "AssetPath": path})
            next_animation += 1
        for r in controllers:
            if r["ActorId"] == source:
                new_controllers.append({**r, "ActorAnimationControllerId": next_controller, "ActorId": actor})
                next_controller += 1
    for table, rows in (("m_actor", new_actors), ("m_actor_animation", new_animations), ("m_actor_animation_controller", new_controllers)):
        if rows:
            names = ch.columns(table)
            packed = [_row(names, r) for r in rows]
            pm.apply_to_table(toc, blob, changed, table, lambda b, packed=packed: pm.add_table_rows(b, packed))
    ch._rewrite(  # noqa: SLF001 - shared internal table rewriter
        toc, blob, changed, "m_actor_object", lambda row: {"ActorId": stand_in[row["ActorId"]]} if row["ActorId"] in stand_in else None
    )
    return replaced


def side():
    """Mama, Papa and Carrier for the page: [{id, name}]."""
    t = bunker_text.t
    names = (t("pods.mods.story_side.mama"), t("pods.mods.story_side.papa"), t("pods.mods.story_side.carrier"))
    return [{"id": ident, "name": name} for ident, name in zip(SIDE, names, strict=True)]


def options():
    """Return the page's lists by the game's own names: main characters, other story characters, and costume choices.

    Each list is [{id, name}]; choices are [(character, [{id, name}])]; all are empty until the game's names were read.
    """
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    data = runtime.read_json(config.NAMES_DIR / "playable_costumes.json", {}) or {}
    records = [r for r in data.get("records", []) if isinstance(r, dict) and r.get("name_found") and r.get("name") and r.get("id")]
    label = lambda r: f"{r['character_name']} ({r['name']})" if r.get("character_name") else r["name"]
    by_id = {r["id"]: r for r in records}
    rows = lambda ids: [{"id": p, "name": label(by_id[p])} for p in ids if p in by_id]
    groups = {}
    for r in sorted(records, key=lambda r: (r.get("character_name") or "", -int(r.get("RarityType") or 0), r["name"])):
        groups.setdefault(r.get("character_name") or r["name"], []).append({"id": r["id"], "name": r["name"]})
    return rows(MAIN), rows(OTHERS), list(groups.items())
