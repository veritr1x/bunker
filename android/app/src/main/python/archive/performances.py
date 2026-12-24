"""Motion sources used by the installed actors and their controllers."""

import re

from bunker_text import t

from .objects import model_id

# Empty bundles and prop rigs with no matching transform bindings.
UNPLAYABLE = frozenset(
    (
        "anim_pb_pc010_turn_r_090_04",
        "anim_pb_pc031_an_0201001_01_gen_st_lp_en",
        "anim_pb_pc031_an_0201001_03_per_st_lp_en",
    )
)

# Cross-rig references in bt01, sv01 and tw01 and the associated battle
# timelines. Only these clips are shared. Never import another costume's
# personal skill, story performance or the rest of its motion directory.
SHARED_RIGS = {"ch019": "ch004", "ch049": "ch020", "ch050": "ch027"}


def _references(actor, source):
    battle = [
        "common_skill_001_en",
        "common_skill_001_lp",
        "common_skill_001_st",
        "damage_b_01",
        "damage_b_02",
        "damage_blow_01",
        "damage_blow_01_01_en",
        "damage_blow_01_02_en",
        "damage_l_01",
        "damage_r_01",
        "down_f_01",
        "getup_01",
        "getup_02",
        "idle_01_01_lp",
        "idle_01_02_lp",
        "run_01_lp",
        "status_01_lp",
        "step_b_01",
        "step_f_01",
    ]
    battle.extend(f"walk_{n:03d}_01_lp" for n in range(0, 360, 45))
    if actor in ("ch019", "ch049"):
        battle.extend(("skill_008", "win_01_lp", "win_01_st"))
    if actor == "ch019":
        battle.append("avoid_attack_01")
        battle.extend(f"skill_001_{n:02d}" for n in range(1, 6))
        battle.extend(f"skill_{n:03d}" for n in range(2, 8))
    field = []
    if actor in ("ch019", "ch050"):
        field.extend(
            [
                "fall_01_en",
                "fall_01_lp",
                "fall_01_st",
                "idle_01_01_lp",
                "run_01_lp",
                "turn_l_045_01",
                "turn_l_180_01",
                "turn_r_045_01",
                "turn_r_180_01",
                "walk_01_lp",
            ]
        )
    if actor == "ch019":
        field.extend(
            [
                "climbdown_01_en",
                "climbdown_01_lp",
                "climbdown_01_st",
                "climbstop_01_lp",
                "climbup_01_en",
                "climbup_01_lp",
                "climbup_01_st",
                "jump_01_01",
                "no_add_01",
                "run_01_add_lp",
                "run_turn_01",
                "slide_01_en",
                "slide_01_lp",
                "slide_01_st",
                "yes_add_01",
            ]
        )
    faces = [
        "a_lp",
        "anger_lp",
        "close_eye_lp",
        "damage_lp",
        "e_lp",
        "happy_lp",
        "i_lp",
        "joy_lp",
        "o_lp",
        "sad_lp",
        "twdefault_lp",
        "u_lp",
    ]
    return frozenset(
        f"anim_{group}_{source}_{suffix}" for group, names in (("bt", battle), ("tw", field), ("fc", faces)) for suffix in names
    )


SHARED_CLIPS = {actor: _references(actor, source) for actor, source in SHARED_RIGS.items()}


def playable(asset, clip):
    """Whether a motion clip can be played for a model."""
    if asset.startswith(("prop-oa062", "scenery-oa004", "scenery-oa033")):
        return False
    family = model_id(asset)[:5]
    if clip in SHARED_CLIPS.get(family, ()):
        return True
    return clip not in UNPLAYABLE and bool(re.fullmatch(rf"anim_(tw|bt|pb|fc)_{family}_[a-z0-9_]+", clip))


def story_label(parts, phases):
    """Keep scene and take numbers searchable while giving common actions readable names."""
    words = {
        "r": "right",
        "l": "left",
        "falldown": "fall down",
        "sleeptowake": "wake up",
        "startledpose": "startled",
        "holdhand": "hold hands",
        "holdhandwalk": "walk holding hands",
        "shootarrow": "shoot arrow",
        "climbup": "climb up",
        "climbdown": "climb down",
        "gunup": "raise gun",
        "pickup": "pick up",
        "holdhead": "hold head",
        "drawnsword": "drawn sword",
        "sitstandup": "stand up",
        "idleinblizzard": "idle in blizzard",
    }
    parts = [p for p in parts if p not in ("an", "gen", "per")]
    phases_in_clip = [p for p in parts if p in phases]
    actions = [p for p in parts if p not in phases]
    if actions and actions[0].isdigit():
        label = t("archive.viewer.scene") + " " + " · ".join(actions)
    else:
        label = " ".join(words.get(p, p) for p in actions).capitalize()
    if len(phases_in_clip) == 1:
        label += " (" + phases[phases_in_clip[0]] + ")"
    return label or " ".join(parts)


def expressions(items, texts):
    """Grouped facial expression clips with their localized labels."""
    names = {m["clip"].split("_", 3)[-1].removesuffix("_lp"): m["clip"] for m in items}
    if not names:
        return []

    def facial(key, fallback):
        return texts.get("bt.characterViewer.facial." + key) or fallback

    groups = [
        (
            "face",
            facial("face", "Face"),
            [
                ("twdefault", facial("default", "Neutral")),
                ("btdefault", t("archive.viewer.battle")),
                ("happy", facial("happy", "Happy")),
                ("joy", facial("joy", "Cheerful")),
                ("anger", facial("anger", "Angry")),
                ("sad", facial("sad", "Sad")),
                ("damage", facial("damage", "Hurt")),
                ("shout", t("archive.viewer.shout")),
            ],
        ),
        ("eyes", facial("eye", "Eyes"), [("close_eye", facial("eye.close", "Closed"))]),
        ("mouth", t("archive.viewer.mouth"), [(v, v.upper()) for v in "aiueo"]),
    ]
    result = []
    for key, label, choices in groups:
        options = [(names[k], title) for k, title in choices if k in names]
        if options:
            result.append((key, label, options))
    return result
