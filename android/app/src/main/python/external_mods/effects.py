"""Typed contributions from enabled local packs. The player's own preferences stay separate."""

import json
from contextvars import ContextVar

import android_story_characters as story

# The keys here are shared with Bunker v2.0.6 and the authoring CLI.
SWITCHES = {
    "staminaFree": "Free stamina",
    "unlimitedDailyPlays": "Unlimited daily plays",
    "freeSkips": "Free skips",
    "staminaItemsToGold": "Stamina items become gold",
    "ticketsToGems": "Premium tickets become gems",
    "shopUnlimited": "Unlimited shop stock",
    "lostItemGems": "Lost Items give gems",
    "noDuplicateFourStar": "No duplicate ★4",
    "pityRewards": "Medals become gems",
    "storyFriends": "Friends from the story",
    "weaknessOnly": "Weakness only",
    "slowSkills": "Slow skills",
}
NUMBERS = {
    "rewardMultiplier": "Reward multiplier",
    "expMultiplier": "EXP multiplier",
    "hardEnemies": "Hard enemies",
    "storyCharacter": "Play the story as",
}
PLAYER = {
    "realTimeBattles": "Real-time battles",
    "skipStartup": "Skip startup",
    "skipMamaNews": "Skip Mama’s daily news",
    "hideRewardCounts": "Hide reward counts",
    "hideRoulette": "Hide Mama’s roulette button",
    "freeCamera": "Free camera",
    "noDeath": "No Death",
    "oneHit": "One Hit",
    "zeroCooldown": "Zero Cooldown",
    "storyBattles": "Story Battles",  # accepted for older packs; the battle mods work in every battle now
}
LABELS = {**SWITCHES, **NUMBERS, **PLAYER, "storyCharacters": "Choose for each character"}
DATA = ("storyCharacters", "hardEnemies", "weaknessOnly", "slowSkills")
MAIN = (10105, 10112, 10111, 10113, 10114, 10104)
SIDE = (-4001001, -4004001, -4002001)
OTHERS = (10115, 10100, 10103, 10120, 10106, 10121, 10118, 10108, 10102, 10110, 10116, 10117, 10107, 10109, 10101, 10119)
ACTORS = {str(k) for k in (*MAIN, *OTHERS, *SIDE)}
CAMERA = {  # default, min, max. Distances are in centimetres.
    "distance": (400, 100, 1500),
    "height": (140, 30, 400),
    "pitch": (12, -20, 65),
    "fov": (50, 25, 95),
    "tracking": (65, 0, 100),
    "shoulder": (0, -150, 150),
    "turnPull": (20, 0, 60),
    "collision": (True, None, None),
}
INERTIA = {
    "runDistance": (480, 100, 1500),
    "sprintDistance": (500, 100, 1500),
    "sensitivity": (100, 25, 200),
    "runSpeed": (200, 25, 1500),
    "sprintSpeed": (600, 25, 3000),
}
SERVER_FILE = "external-gameplay.json"
PLAYER_FILE = "external-player.conf"
candidate = ContextVar("external_gameplay_selection", default=None)


def costume(value):
    """Return whether value is a valid story-character costume ID."""
    return type(value) is int and (0 <= value <= 2147483647 or value in SIDE)


def _check(key, value, limits=None):
    if limits is not None:
        lo, hi = limits
        valid = type(value) is int and lo <= value <= hi
    elif key in SWITCHES or key in PLAYER or key in ("collision", "inertia"):
        valid = type(value) is bool
    elif key in ("storyCharacter", "storyCharacters"):
        valid = costume(value)
    elif key == "hardEnemies":
        valid = type(value) in (int, float) and value in (1, 1.5, 2, 3, 5)
    elif key in ("rewardMultiplier", "expMultiplier"):
        valid = type(value) is int and 1 <= value <= 10
    else:
        raise ValueError(f"Unknown effect {key}")
    if not valid:
        raise ValueError(f"Invalid value for {key}: {value!r}")
    return value


def _option(option, options):
    if option not in options:
        raise ValueError(f"Unknown option {option}")
    return options[option]


def validate_scale(value, options):
    """Validate a numeric scale or a nonnegative slider option."""
    if type(value) is int:
        _check("scale", value, (0, 2147483647))
    else:
        opt = _option(value.option, options)
        if opt.type != "slider" or opt.min < 0:
            raise ValueError(f"Scale needs a nonnegative slider: {value.option}")


def resolve(mod, values, validate=False):
    """Check every selectable branch at import, then freeze only the player's choices."""

    def resolve_value(key, value, limits=None):
        if not hasattr(value, "option"):
            return _check(key, value, limits)
        opt = _option(value.option, mod.options)
        choice = values[value.option]
        if value.choices is not None:
            if opt.type != "select" or value.choices.keys() != opt.choices.keys():
                raise ValueError(f"{key} needs one value for each {value.option} choice")
            if validate:
                for alternative in value.choices.values():
                    _check(key, alternative, limits)
            choice = value.choices[choice]
        elif opt.type == "slider":
            if key in ("hardEnemies", "storyCharacter", "storyCharacters"):
                raise ValueError(f"Use a select with explicit choices for {key}")
            _check(key, opt.min, limits)
            _check(key, opt.max, limits)
        elif opt.type == "costume":
            if key not in ("storyCharacter", "storyCharacters"):
                raise ValueError(f"Costume option {value.option} needs a story character")
        elif opt.type != "toggle":
            raise ValueError(f"Use a toggle, slider or mapped select for {key}")
        return _check(key, choice, limits)

    settings = {}
    for key, value in mod.effects.items():
        if key == "storyCharacters":
            if not isinstance(value, dict) or not value or value.keys() - ACTORS:
                raise ValueError("Use known character IDs for storyCharacters")
            settings[key] = {actor: resolve_value(key, target) for actor, target in value.items()}
        elif key in LABELS:
            settings[key] = resolve_value(key, value)
        else:
            raise ValueError(f"Unknown effect {key}")
    if "storyCharacters" in settings or "storyCharacter" in settings:
        # A casting list is one unit. An explicit zero keeps a character in their original role.
        default = settings.setdefault("storyCharacter", 0)
        picks = {str(actor): default for actor in MAIN}
        picks.update(settings.get("storyCharacters", {}))
        settings["storyCharacters"] = {k: v for k, v in picks.items() if v and v != int(k)}
    profile = {}
    if mod.camera:
        if set(mod.camera) - CAMERA.keys() - INERTIA.keys() - {"inertia"}:
            raise ValueError("Unknown follow camera parameter")
        if "freeCamera" in settings:
            raise ValueError("A camera profile already enables Free camera")
        settings["freeCamera"] = True
        inertia = resolve_value("inertia", mod.camera.get("inertia", False))
        if INERTIA.keys() & mod.camera.keys() and "inertia" not in mod.camera:
            raise ValueError("Run, sprint and stick tuning need an inertia camera profile")
        defaults = {"distance": 380, "height": 170, "pitch": 4} if inertia else {}
        for key, (default, lo, hi) in CAMERA.items():
            value = mod.camera.get(key, defaults.get(key, default))
            profile[key] = resolve_value(key, value, None if lo is None else (lo, hi))
        if "inertia" in mod.camera:
            motion = {key: resolve_value(key, mod.camera.get(key, default), (lo, hi)) for key, (default, lo, hi) in INERTIA.items()}
            if motion["sprintSpeed"] < motion["runSpeed"]:
                raise ValueError("Sprint speed must be at least the running speed")
            if inertia:
                profile.update(inertia=True, **motion)
    rules = []
    for rule in mod.rules:
        if rule.event == "challenge":
            row = {"event": rule.event, "multiplier": resolve_value("challenge", rule.multiplier, (1, 10))}
        else:
            row = {"event": rule.event, "item": rule.item, "to": rule.to, "amount": resolve_value("amount", rule.amount, (1, 2147483647))}
        if not rule.when or values[rule.when]:
            rules.append(row)
    tactics = [rule.dict(exclude={"when"}) for rule in mod.battleAI if not rule.when or values[rule.when]]
    techniques = [move.dict(exclude={"when"}) for move in mod.techniques if not move.when or values[move.when]]
    if any(not rule.quest for rule in mod.battleAI) and "realTimeBattles" in settings:
        raise ValueError("A battle policy already enables real-time battles")
    if any(not rule["quest"] for rule in tactics):
        settings["realTimeBattles"] = True
    return {
        key: val
        for key, val in (("effects", settings), ("camera", profile), ("rules", rules), ("battleAI", tactics), ("techniques", techniques))
        if val
    }


def slot_name(quest, slot):
    """Format the owner label for a combat button slot."""
    return (f"Quest {quest} " if quest else "Global ") + f"combat button {slot}"


def describe(mod):
    """List the manager-visible capabilities a mod declares."""
    labels = [LABELS[k] for k in mod.effects]
    if mod.battleAI:
        labels.append("Real-time battle tactics")
    if mod.techniques:
        labels.append("Real-time combat buttons")
    if mod.encounters:
        labels.append("Native encounters")
    if mod.campaign:
        labels.append("Saved quest progress")
        if any(scene.level for scene in mod.scenes.values()):
            labels.append("3D exploration")
        if any(scene.widgets for scene in mod.scenes.values()):
            labels.append("In-game controls")
    if mod.gameProgram:
        labels.append("Sandboxed field controls, animation, costumes and overlays")
    if mod.camera:
        labels.append("Follow camera with sandboxed WebAssembly" if mod.cameraProgram else "Third-person follow camera")
    labels.extend("Challenge reward bonus" if rule.event == "challenge" else f"Convert item {rule.item} to {rule.to}" for rule in mod.rules)
    return list(dict.fromkeys(labels))


def claims(mod):
    """Mirror exclusive owners for the manager's preview, including conditional rules."""
    keys = dict.fromkeys("storyCharacter" if k == "storyCharacters" else k for k in mod.effects)
    if mod.camera:
        keys["freeCamera"] = None
    return (
        [{"label": LABELS[key]} for key in keys]
        + ([{"label": "main game WebAssembly program"}] if mod.gameProgram else [])
        + [
            {"label": f"Quest {quest} tactics" if quest else LABELS["realTimeBattles"], "when": key}
            for quest, key in dict.fromkeys((r.quest, r.when) for r in mod.battleAI)
        ]
        + [{"label": slot_name(t.quest, t.slot), "when": t.when} for t in mod.techniques]
        + [{"label": f"item {rule.item}", "when": rule.when} for rule in mod.rules if rule.event == "grant"]
    )


def costume_choices():
    """Read local names once for the whole catalog, including translated names and side characters."""
    main, others, groups = story.options()
    side = story.side()
    return {"roles": {str(row["id"]): row["name"] for row in main + others + side}, "groups": [("Companions", side), *groups]}


def validate_cast(toc, blob, changed):
    """Reject a missing stand-in before publishing the selection on a different game edition."""
    if candidate.get() is None:
        return
    picks = current()[0]["settings"].get("storyCharacters")
    if not picks:
        return
    import android_challenges as challenges  # noqa: PLC0415 - deferred to avoid circular import with android_challenges

    available = {row["CostumeId"]: row["ActorId"] for row in challenges.records(toc, blob, changed, "m_costume")}
    actors = {row["ActorId"] for row in challenges.records(toc, blob, changed, "m_actor")}
    for value in picks.values():
        if (-value if value in SIDE else available.get(value)) not in actors:
            raise ValueError(f"Story character {value} is unavailable in this game data")


def plan(active):
    """One writer per setting or converted item. Bonuses stack with Bunker's normal cap."""
    owners, gameplay, player, grants = {}, {}, {}, []
    bonus = 1

    def claim(key, owner):
        if key in owners:
            raise ValueError(f"{owners[key]} and {owner} both control {LABELS.get(key, key)}. Disable one of them.")
        owners[key] = owner

    for mod in active:
        for move in mod.get("techniques", []):
            claim(slot_name(move["quest"], move["slot"]), mod["id"])
        for quest in dict.fromkeys(r.get("quest") for r in mod.get("battleAI", [])):
            if quest:
                claim(f"Quest {quest} tactics", mod["id"])
        for key, value in mod.get("effects", {}).items():
            claim(key, mod["id"])
            (player if key in PLAYER else gameplay)[key] = value
        if mod.get("gameProgram"):
            claim("main game WebAssembly program", mod["id"])
        if mod.get("camera"):
            player.update({"follow." + key: value for key, value in mod["camera"].items()})
        for rule in mod.get("rules", []):
            if rule["event"] == "challenge":
                bonus = min(bonus * rule["multiplier"], 10)
            else:
                claim(f"item {rule['item']}", mod["id"])
                grants.append({key: rule[key] for key in ("item", "to", "amount")})
    # Several mods may contribute separate slots, with or without an AI
    # policy. Show the effective switch on the built-in settings page.
    controls = next((mod["id"] for mod in active if any(not move["quest"] for move in mod.get("techniques", []))), None)
    if controls:
        if player.get("realTimeBattles") is False:
            raise ValueError(f"{controls} needs Real-time battles, disabled by {owners['realTimeBattles']}.")
        player["realTimeBattles"] = True
    return {"settings": gameplay, "challenge": bonus, "grants": grants}, player


def current():
    """Return the active gameplay policy and player settings from the saved state."""
    if candidate.get() is not None:
        return candidate.get()
    from lunar_base.web import config  # noqa: PLC0415 - Lunar Base web config is generated at runtime

    from . import state  # noqa: PLC0415 - deferred to avoid circular import through external_mods package init

    return plan(state(config.DATA_DIR)["active"])


def effective(settings, policy=None):
    """Merge a gameplay policy into player settings."""
    if policy is None:
        policy = current()[0]
    return {**settings, **policy["settings"], "externalBonus": policy["challenge"], "externalGrants": bool(policy["grants"])}


def summary(policy, player):
    """Summarize the active policy and player preferences for display."""
    names = [LABELS[key] for key in (*policy["settings"], *player) if key in LABELS]
    if policy["challenge"] > 1:
        names.append(f"Challenge rewards ×{policy['challenge']}")
    if policy["grants"]:
        names.append("Item conversions")
    return names


def data_settings(policy):
    """Return the policy's gameplay settings that affect master data."""
    return {k: policy["settings"][k] for k in DATA if k in policy["settings"]}


def files(after):
    """Reconcile both derived files on every Apply, even after restoring an older save."""
    from lunar_base.web import config  # noqa: PLC0415 - Lunar Base web config is generated at runtime

    folder = config.GAME_DB_PATH.parent
    server, player = after
    enabled = server["settings"] or server["grants"] or server["challenge"] > 1
    data = json.dumps(server, sort_keys=True).encode() if enabled else None
    if data and len(data) > 1 << 20:  # Match the server's bounded reader.
        raise ValueError("Combined gameplay rules exceed the server's 1 MiB limit")
    lines = "".join(f"{key}={int(value)}\n" for key, value in sorted(player.items()))
    return [(folder / SERVER_FILE, data), (folder / PLAYER_FILE, lines.encode("ascii") if lines else None)]
