"""Mods: gameplay changes the player turns on, for the whole device.

Writes mods.json in the save folder, which the server reads again whenever it
changes (internal/mods), so a mod takes effect on the next call that uses it.
Every mod is off without the file: Bunker plays like the original game.
"Original" removes the file; "Comfort" turns on the Comfort Mod's set and
"Everything" every mod but the challenges.

Most mods come from the Lunar Tear Comfort Mod by NavHobbyDev (MIT):
https://github.com/NavHobbyDev/lunar-tear-comfort-mod
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

import android_story_characters as story
import bunker_text
from external_mods import effects as external_effects
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from lunar_base.web import config
from pod_template_cache import page_templates as templates
from starlette.concurrency import run_in_threadpool

router = APIRouter()

COMFORT_MOD = "https://github.com/NavHobbyDev/lunar-tear-comfort-mod"
MAX_MULTIPLIER = 10

# (group, [(key, kind, title, what it does)]). kind is "bool", "multiplier"
# (×1–×10), "hard" (Hard enemies), "storyall" (Play the story as: one costume for every main character) or
# "story" (the costume each story character is shown as, which is what the game data and the server use; the
# page works it out from "storyall" and the choices per character: android_story_characters). Keys match
# internal/mods.Settings. A group's
# title is the catalogue's "pods.mods.group.<group>"; titles and what each mod
# does are catalogue keys, translated when the page shows them.
GROUPS = [
    (
        "quests",
        [
            ("staminaFree", "bool", "pods.mods.mod.stamina_free", "pods.mods.mod.stamina_free_info"),
            ("unlimitedDailyPlays", "bool", "pods.mods.mod.unlimited_daily_plays", "pods.mods.mod.unlimited_daily_plays_info"),
            ("freeSkips", "bool", "pods.mods.mod.free_skips", "pods.mods.mod.free_skips_info"),
            ("rewardMultiplier", "multiplier", "pods.mods.mod.reward_multiplier", "pods.mods.mod.reward_multiplier_info"),
            ("expMultiplier", "multiplier", "pods.mods.mod.exp_multiplier", "pods.mods.mod.exp_multiplier_info"),
        ],
    ),
    (
        "items",
        [
            ("staminaItemsToGold", "bool", "pods.mods.mod.stamina_items_to_gold", "pods.mods.mod.stamina_items_to_gold_info"),
            ("ticketsToGems", "bool", "pods.mods.mod.tickets_to_gems", "pods.mods.mod.tickets_to_gems_info"),
            ("shopUnlimited", "bool", "pods.mods.mod.shop_unlimited", "pods.mods.mod.shop_unlimited_info"),
            ("shopPacksUnlimited", "bool", "pods.mods.mod.shop_packs_unlimited", "pods.mods.mod.shop_packs_unlimited_info"),
            ("lostItemGems", "bool", "pods.mods.mod.lost_item_gems", "pods.mods.mod.lost_item_gems_info"),
        ],
    ),
    (
        "summons",
        [
            ("allInOne", "bool", "pods.mods.mod.all_in_one", "pods.mods.mod.all_in_one_info"),
            ("noDuplicateFourStar", "bool", "pods.mods.mod.no_duplicate_four_star", "pods.mods.mod.no_duplicate_four_star_info"),
            ("pityRewards", "bool", "pods.mods.mod.pity_rewards", "pods.mods.mod.pity_rewards_info"),
        ],
    ),
    (
        "world",
        [
            ("freeHiddenStories", "bool", "pods.mods.mod.free_hidden_stories", "pods.mods.mod.free_hidden_stories_info"),
            ("storyFriends", "bool", "pods.mods.mod.story_friends", "pods.mods.mod.story_friends_info"),
            ("storyCharacter", "storyall", "pods.mods.mod.story_character", "pods.mods.mod.story_character_info"),
            ("storyCharacters", "story", "pods.mods.mod.story_characters", "pods.mods.mod.story_characters_info"),
        ],
    ),
    (
        "challenges",
        [
            ("hardEnemies", "hard", "pods.mods.mod.hard_enemies", "pods.mods.mod.hard_enemies_scope"),
            ("hardEnemiesSubjugation", "bool", "pods.mods.mod.include_subjugation", "pods.mods.mod.include_subjugation_info"),
            ("weaknessOnly", "bool", "pods.mods.mod.weakness_only", "pods.mods.mod.weakness_only_info"),
            ("slowSkills", "bool", "pods.mods.mod.slow_skills", "pods.mods.mod.slow_skills_info"),
        ],
    ),
]
KEYS = [key for _, mods in GROUPS for key, *_ in mods]
KIND = {key: kind for _, mods in GROUPS for key, kind, *_ in mods}
CHALLENGE_KEYS = ("hardEnemies", "hardEnemiesSubjugation", "weaknessOnly", "slowSkills")
# Hard enemies: the enemies' strength and the reward bonus it pays.
HARD_ENEMIES = {1.5: 2, 2: 3, 3: 4, 5: 6}
OFF = {
    key: (1 if KIND[key] in ("multiplier", "hard") else {} if KIND[key] == "story" else 0 if KIND[key] == "storyall" else False)
    for key in KEYS
}
COMFORT_KEYS = ("staminaFree", "staminaItemsToGold", "ticketsToGems", "shopUnlimited", "lostItemGems", "noDuplicateFourStar", "pityRewards")
# (title, what it does, values); title and what are catalogue keys.
PRESETS = {
    "original": ("pods.mods.preset.original", "pods.mods.preset.original_info", {}),
    "comfort": (
        "pods.mods.preset.comfort",
        "pods.mods.preset.comfort_info",
        {**dict.fromkeys(COMFORT_KEYS, True), "rewardMultiplier": MAX_MULTIPLIER},
    ),
    "everything": (
        "pods.mods.preset.everything",
        "pods.mods.preset.everything_info",
        {
            key: (MAX_MULTIPLIER if KIND[key] == "multiplier" else True)
            for group, mods in GROUPS
            if group != "challenges"
            for key, kind, *_ in mods
            if kind not in ("story", "storyall")
        },
    ),
}


def comfort_on(settings):
    """Whether a Quests, Items & shops or Summons mod is on (as mods.Settings.Comfort)."""
    world = {key for group, mods in GROUPS if group in ("world", "challenges") for key, *_ in mods}
    return bool(settings.get("externalGrants")) or any(
        settings[k] > 1 if KIND[k] == "multiplier" else bool(settings[k]) for k in KEYS if k not in world
    )


def bonus_view(settings, paused=False):
    """The Challenges panel's bonus line: the bonus, and why it is what it is."""
    on = (
        settings.get("externalBonus", 1) > 1
        or HARD_ENEMIES.get(settings.get("hardEnemies"), 1) > 1
        or settings.get("weaknessOnly")
        or settings.get("slowSkills")
    )
    full = (
        challenge_bonus(settings)
        if not comfort_on(settings)
        else challenge_bonus({**OFF, **{k: settings[k] for k in CHALLENGE_KEYS}, "externalBonus": settings.get("externalBonus", 1)})
    )
    if not on:
        reason = bunker_text.t("pods.mods.bonus_off")
    elif comfort_on(settings):
        reason = bunker_text.t("pods.mods.bonus_paused_comfort")
    elif paused:
        reason = bunker_text.t("pods.mods.bonus_paused_new_day")
    else:
        reason = bunker_text.t("pods.mods.bonus_earned")
    return {
        "bonus": full,
        "bonus_reason": reason,
        "bonus_paused": bool(on) and challenge_bonus(settings, paused) == 1,
        "new_day": bool(paused),
    }  # the page's live line, whatever the reason shown now


def challenge_bonus(settings, paused=False):
    """The reward bonus the challenges pay, as mods.Settings.ChallengeBonus."""
    if paused or comfort_on(settings):
        return 1
    bonus = HARD_ENEMIES.get(settings.get("hardEnemies"), 1)
    bonus *= 2 if settings.get("weaknessOnly") else 1
    bonus *= 2 if settings.get("slowSkills") else 1
    return min(bonus * settings.get("externalBonus", 1), MAX_MULTIPLIER)


def mods_path():
    """Path of the mods.json settings file."""
    return config.GAME_DB_PATH.parent / "mods.json"


def free_camera_path():
    """Path of the free-camera configuration file."""
    return config.GAME_DB_PATH.parent / "free_cam.conf"


def real_time_path():
    """Path of the real-time battles configuration file."""
    return config.GAME_DB_PATH.parent / "real_time_battles.conf"


def real_time_controls(request):
    """Only offer controls supported by the native player running these pages."""
    state = getattr(getattr(request, "app", None), "state", None)
    controls = getattr(state, "real_time_battles", None)
    if getattr(state, "desktop_pods", False):
        return controls if controls == "desktop" else None
    return controls if controls == "touch" else None


def startup_path():
    """Path of the skip-startup configuration file."""
    return config.GAME_DB_PATH.parent / "skip_startup.conf"


# Device settings read on launch, independent of gameplay presets and bonuses.
# Keep the original splash setting's "enabled" key for existing installs.
STARTUP_SWITCHES = {
    "skipStartup": "enabled",
    "skipMamaNews": "skip_news",
    "hideRewardCounts": "hide_reward_counts",
    "hideRoulette": "hide_roulette",
}


def read_switches(path):
    """Read enabled switches from a key=on configuration file."""
    try:
        lines = path.read_text().splitlines()
    except (OSError, UnicodeError):
        return set()
    values = dict((part.strip() for part in line.split("=", 1)) for line in lines if "=" in line)
    return {key for key, value in values.items() if value == "on"}


def write_switches(path, keys):
    """Write enabled switches atomically, removing the file when empty."""
    if not keys:
        path.unlink(missing_ok=True)
        return
    pending = path.with_name(path.name + ".tmp")
    pending.write_text("".join(f"{key}=on\n" for key in sorted(keys)))
    pending.replace(path)


def read_switch(path):
    """Whether the enabled switch is on in path."""
    return "enabled" in read_switches(path)


def write_switch(path, enabled):
    """Set whether the enabled switch is on in path."""
    write_switches(path, {"enabled"} if enabled else set())


def free_camera_offered(request):
    """Whether this game can fly its camera: the player that runs these pages says so (app.state.free_camera)."""
    state = getattr(getattr(request, "app", None), "state", None)
    return bool(getattr(state, "free_camera", False))


def validate(settings):
    """Validate mod settings against supported keys and values."""
    if set(settings) - set(KEYS):
        raise ValueError(bunker_text.t("pods.mods.error_unknown_mod"))
    for key in ("rewardMultiplier", "expMultiplier"):
        m = settings.get(key, 1)
        if not isinstance(m, int) or isinstance(m, bool) or not 1 <= m <= MAX_MULTIPLIER:
            raise ValueError(
                bunker_text.t("pods.mods.error_reward_multiplier", max=MAX_MULTIPLIER)
                if key == "rewardMultiplier"
                else bunker_text.t("pods.mods.error_exp_multiplier", max=MAX_MULTIPLIER)
            )
    h = settings.get("hardEnemies", 1)
    if isinstance(h, bool) or h not in (1, *HARD_ENEMIES):
        raise ValueError(bunker_text.t("pods.mods.error_hard_enemies"))
    if settings.get("storyCharacters", {}) != story.normal(settings):
        raise ValueError(bunker_text.t("pods.mods.error_story_characters"))
    everyone = settings.get("storyCharacter", 0)
    if not isinstance(everyone, int) or isinstance(everyone, bool) or (everyone < 0 and everyone not in story.SIDE):
        raise ValueError(bunker_text.t("pods.mods.error_story_characters"))


def read_settings(path=None):
    """The mods in use; a missing or invalid file means none."""
    try:
        saved = json.loads((path or mods_path()).read_text())
        settings = {**OFF, **{k: saved[k] for k in KEYS if k in saved}}
        for k in KEYS:
            if KIND[k] == "multiplier":
                settings[k] = int(settings[k] or 1)
            elif KIND[k] == "hard":
                h = float(settings[k] or 1)
                settings[k] = int(h) if h.is_integer() else h
            elif k == "hardEnemiesSubjugation":
                settings[k] = settings[k] is True
            elif KIND[k] == "story":
                settings[k] = story.normal(settings)  # a choice this build does not know is left out
            elif KIND[k] == "storyall":
                everyone = int(settings[k] or 0)
                settings[k] = everyone if everyone > 0 or everyone in story.SIDE else 0
            else:
                settings[k] = bool(settings[k])
        validate(settings)
    except (OSError, ValueError, TypeError, KeyError):
        return dict(OFF)
    else:
        return settings


def write_settings(settings, path=None):
    """Saves the mods; with every mod off, removes the file (the original game)."""
    settings = {**OFF, **settings}
    validate(settings)
    path = path or mods_path()
    if settings == OFF:
        path.unlink(missing_ok=True)
        return
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(json.dumps(settings, indent=2) + "\n")
    pending.replace(path)


def preset_of(settings):
    """The preset these settings match, or None."""
    for key, (_, _, values) in PRESETS.items():
        if settings == {**OFF, **values}:
            return key
    return None


def story_view(settings):
    """The story characters for the page: who can be replaced, each one's saved choice, and the looks to choose from.

    Who can be replaced: the main characters, the other story characters, and Mama, Papa and Carrier. Looks are by
    character, with the game's own pictures. Empty lists until the game's names were read.
    """
    main, others, costumes = story.options()
    side = story.side() if main else []
    groups = [
        {"name": character, "items": [{**c, "img": f"/decks/portrait/{c['id']}.png"} for c in looks]} for character, looks in costumes
    ]
    groups += [{"name": s["name"], "icon": True, "items": [{**s, "img": f"/mods/story/icon/{-s['id']}.png"}]} for s in side]
    return {
        "story_main": main,
        "story_others": others,
        "story_side": side,
        "story_groups": groups,
        "story_picked": story.picked(settings),
        "story_keep": story.KEEP,
    }


@router.get("/mods/story/icon/{actor}.png")
def story_icon(actor: int):
    """Mama's, Papa's or Carrier's icon from the game's own files."""
    import android_deckbuilder  # noqa: PLC0415 - deferred: keeps Deck Builder out of startup; only used for story icons

    asset = story.SIDE_ICONS.get(-actor)
    return android_deckbuilder.game_png(asset and f"ui/actor/{asset}/{asset}_01_actor_icon.assetbundle")


@router.get("/mods")
def view(request: Request, message: str = "", error: str = ""):
    """Show the mods page with current settings, presets and external policy."""
    import android_patcher  # noqa: PLC0415 - deferred: avoids loading patcher at module import

    settings = read_settings()
    policy, player = external_effects.current()
    return templates.TemplateResponse(
        request,
        "mods.html",
        {
            **bonus_view(external_effects.effective(settings, policy), android_patcher.new_day_today()),
            "external_policy": policy,
            "external_controls": external_effects.summary(policy, player),
            **story_view(settings),
            "active": "mods",
            "settings": settings,
            "groups": GROUPS,
            "free_camera_offered": free_camera_offered(request),
            "free_camera": read_switch(free_camera_path()),
            "startup": read_switches(startup_path()),
            "real_time_controls": real_time_controls(request),
            "real_time": read_switch(real_time_path()),
            "presets": PRESETS,
            "current": preset_of(settings),
            "max_multiplier": MAX_MULTIPLIER,
            "hard_enemies": HARD_ENEMIES,
            "source": COMFORT_MOD,
            "message": message,
            "error": error,
        },
    )


def save_settings(settings):
    """Save the mods, reapplying game data when challenges or story characters changed.

    When a challenge or a story character changed, the game data is built again with them (android_challenges.reapply)
    with the server stopped around it, and the game goes back to its title screen. Returns whether it did.
    """
    import android_challenges as challenges  # noqa: PLC0415 - deferred: avoids loading challenges tooling until save
    import android_runtime as runtime  # noqa: PLC0415 - deferred: runtime configured after module import

    before = read_settings()
    write_settings(settings)
    # Against what the game data has, not the last mods.json: a save that
    # failed part-way is applied again rather than taken as done.
    want, applied = challenges.wanted(external_effects.effective(read_settings())), challenges.applied_challenges()
    if all(want[k] == applied[k] for k in challenges.DATA_MODS):  # the language's texts are Language's business
        return False
    live = runtime.game_live()
    if live:
        error = runtime.pause_game()
        if error:
            write_settings(before)
            raise RuntimeError(error)
    try:
        challenges.reapply()
    except Exception:
        write_settings(before)  # mods.json stays as the game data is
        raise
    finally:
        if live:
            error = runtime.resume_game(True)
            if error:
                runtime.log.warning("The server did not start again after the challenges changed: %s", error)
    return True


def saved_message(title, reapplied, settings, had_story=False):
    """title: what was saved ("Saved.", already translated), then what happens next."""
    import android_challenges as challenges  # noqa: PLC0415 - deferred: avoids loading challenges tooling for the message
    import android_runtime as runtime  # noqa: PLC0415 - deferred: runtime configured after module import

    if reapplied and challenges.active(settings):
        return bunker_text.t("pods.mods.saved_challenges_on", saved=title, next=runtime.next_step())
    if reapplied and settings.get("storyCharacters"):
        return bunker_text.t("pods.mods.saved_story_characters_on", saved=title, next=runtime.next_step())
    if reapplied and had_story:
        return bunker_text.t("pods.mods.saved_story_characters_off", saved=title, next=runtime.next_step())
    if reapplied:
        return bunker_text.t("pods.mods.saved_challenges_off", saved=title, next=runtime.next_step())
    return bunker_text.t("pods.mods.saved_next_action", saved=title)


@router.post("/mods")
async def save(request: Request):
    """Save the submitted mod settings and related switches."""
    form = await request.form()
    had_story = bool(read_settings()["storyCharacters"])
    try:
        if free_camera_offered(request):
            write_switch(free_camera_path(), form.get("freeCamera") == "on")
        # Off the event loop: a challenge change rewrites the game data for seconds.
        reapplied = await run_in_threadpool(save_settings, {k: form_value(k, form.get(k), form) for k in KEYS})
        startup = {key for name, key in STARTUP_SWITCHES.items() if form.get(name) == "on"}
        changed = startup != read_switches(startup_path())
        if changed:
            write_switches(startup_path(), startup)
        battle_changed = False
        if real_time_controls(request):
            enabled = form.get("realTimeBattles") == "on"
            battle_changed = enabled != read_switch(real_time_path())
            if battle_changed:
                write_switch(real_time_path(), enabled)
    except Exception as exc:
        return redirect(error=str(exc))
    message = saved_message(bunker_text.t("pods.mods.saved"), reapplied, read_settings(), had_story)
    if changed:
        message = bunker_text.t("pods.mods.saved_startup", saved=message if reapplied else bunker_text.t("pods.mods.saved"))
    if battle_changed:
        message = bunker_text.t("pods.mods.saved_battle", saved=message if reapplied or changed else bunker_text.t("pods.mods.saved"))
    return redirect(message=message)


@router.post("/mods/preset")
async def preset(request: Request):
    """Apply a named mod preset."""
    name = (await request.form()).get("name")
    if name not in PRESETS:
        return redirect(error=bunker_text.t("common.unknown_preset"))
    title, _, values = PRESETS[name]
    had_story = bool(read_settings()["storyCharacters"])
    try:
        reapplied = await run_in_threadpool(save_settings, values)
    except Exception as exc:
        return redirect(error=str(exc))
    return redirect(
        message=saved_message(bunker_text.t("pods.mods.preset_saved", preset=bunker_text.t(title)), reapplied, read_settings(), had_story)
    )


def without_story_characters(settings):
    """Settings with every story character as the story has them; the other mods stay."""
    return {**settings, "storyCharacter": 0, "storyCharacters": {}}


@router.post("/mods/story/reset")
async def reset_story_characters():
    """The Reset button under Story characters: saved at once, whatever else the form holds."""
    before = read_settings()
    try:
        reapplied = await run_in_threadpool(save_settings, without_story_characters(before))
    except Exception as exc:
        return redirect(error=str(exc))
    return redirect(message=saved_message(bunker_text.t("pods.mods.saved"), reapplied, read_settings(), bool(before["storyCharacters"])))


def form_value(key, raw, form=None):
    """A mod's value from the page's form."""
    if KIND[key] == "storyall":
        return int(raw or 0)
    if KIND[key] == "story":  # a field per character, "<key>.<character>": a costume, "" (as everyone) or to keep them
        picked = {name.split(".", 1)[1]: value for name, value in (form or {}).items() if name.startswith(key + ".")}
        return story.effective(int((form or {}).get("storyCharacter") or 0), picked)
    if KIND[key] == "multiplier":
        return int(raw or 1)
    if KIND[key] == "hard":
        h = float(raw or 1)
        return int(h) if h.is_integer() else h
    return raw == "on"


def redirect(**kwargs):
    """Redirect back to the mods page with the given query parameters."""
    return RedirectResponse("/mods?" + urlencode(kwargs), status_code=303)
