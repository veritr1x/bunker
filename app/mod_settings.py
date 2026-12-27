"""The gameplay mods' settings: one table for the Mods page, the server's file and mod packs.

android_mods shows and saves them, and external_mods.effects takes from here what a mod pack may set, so a
setting added here reaches both. This module imports nothing: re[in]comp's mod tools load it outside the app.
"""

from __future__ import annotations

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
# English names, for what a mod pack's page and messages show (external_mods.effects). The Mods page shows the
# catalogue's titles, which are the same words in English (test_mods).
NAMES = {
    "staminaFree": "Free stamina",
    "unlimitedDailyPlays": "Unlimited daily plays",
    "freeSkips": "Free skips",
    "rewardMultiplier": "Reward multiplier",
    "expMultiplier": "EXP multiplier",
    "staminaItemsToGold": "Stamina items become gold",
    "ticketsToGems": "Premium tickets become gems",
    "shopUnlimited": "Unlimited shop stock",
    "shopPacksUnlimited": "Unlimited packs",
    "lostItemGems": "Lost Items give gems",
    "allInOne": "Bunker's All in One",
    "noDuplicateFourStar": "No duplicate ★4",
    "pityRewards": "Medals become gems",
    "freeHiddenStories": "Unlock Hidden Stories",
    "storyFriends": "Friends from the story",
    "storyCharacter": "Play the story as",
    "storyCharacters": "Choose for each character",
    "hardEnemies": "Hard enemies",
    "hardEnemiesSubjugation": "Include Subjugation bosses",
    "weaknessOnly": "Weakness only",
    "slowSkills": "Slow skills",
}
# Settings a mod pack cannot set yet: no pack has been tried with them. Every other one is offered to packs.
NOT_IN_PACKS = ("shopPacksUnlimited", "allInOne", "freeHiddenStories", "hardEnemiesSubjugation")
if list(NAMES) != KEYS:
    raise RuntimeError("mod_settings: NAMES needs one name for each setting of GROUPS, in the same order")
