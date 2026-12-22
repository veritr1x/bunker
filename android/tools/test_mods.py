#!/usr/bin/env python3
"""Pod Programs > Mods: mods.json, its presets and the page. Every mod is off
without the file. Needs fastapi and jinja2."""
from html import unescape
from pathlib import Path
import json, sys, tempfile, unittest, unittest.mock

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
import android_mods  # noqa: E402
import android_runtime  # noqa: E402
import bunker_text  # noqa: E402


class Settings(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "mods.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_no_file_means_every_mod_off(self):
        s = android_mods.read_settings(self.path)
        self.assertEqual(s, android_mods.OFF)
        self.assertEqual(s["rewardMultiplier"], 1)
        self.assertFalse(any(v for k, v in s.items() if android_mods.KIND[k] == "bool"))
        self.assertTrue(all(v == 1 for k, v in s.items() if android_mods.KIND[k] in ("multiplier", "hard")))
        self.assertEqual((s["storyCharacters"], s["storyCharacter"]), ({}, 0))
        self.assertEqual(android_mods.preset_of(s), "original")

    def test_saving_and_reading_back(self):
        android_mods.write_settings({"staminaFree": True, "rewardMultiplier": 4}, self.path)
        saved = json.loads(self.path.read_text())
        self.assertTrue(saved["staminaFree"])
        self.assertEqual(saved["rewardMultiplier"], 4)
        # Every key the server knows is written, so the file says what is off too.
        self.assertEqual(set(saved), set(android_mods.KEYS))
        s = android_mods.read_settings(self.path)
        self.assertTrue(s["staminaFree"])
        self.assertFalse(s["shopUnlimited"])
        self.assertIsNone(android_mods.preset_of(s))

    def test_turning_everything_off_removes_the_file(self):
        android_mods.write_settings({"shopUnlimited": True}, self.path)
        self.assertTrue(self.path.exists())
        android_mods.write_settings({}, self.path)
        self.assertFalse(self.path.exists())

    def test_comfort_preset_is_the_comfort_mods_eight(self):
        _, _, values = android_mods.PRESETS["comfort"]
        android_mods.write_settings(values, self.path)
        s = android_mods.read_settings(self.path)
        self.assertEqual(android_mods.preset_of(s), "comfort")
        self.assertEqual(s["rewardMultiplier"], android_mods.MAX_MULTIPLIER)
        on = {k for k, v in s.items() if v is True}
        self.assertEqual(on, {"staminaFree", "staminaItemsToGold", "ticketsToGems", "shopUnlimited", "lostItemGems",
                              "noDuplicateFourStar", "pityRewards"})
        self.assertEqual(s["expMultiplier"], 1)
        self.assertEqual(s["hardEnemies"], 1)

    def test_all_in_one_is_opt_in_and_saved_independently(self):
        android_mods.write_settings({"freeSkips": True}, self.path)
        prior = json.loads(self.path.read_text())
        prior.pop("allInOne")
        self.path.write_text(json.dumps(prior))
        settings = android_mods.read_settings(self.path)
        self.assertFalse(settings["allInOne"])
        android_mods.write_settings({**settings, "allInOne": True}, self.path)
        self.assertEqual(android_mods.read_settings(self.path), {**settings, "allInOne": True})
        self.assertTrue(android_mods.comfort_on({**android_mods.OFF, "allInOne": True}))

    def test_everything_preset(self):
        _, _, values = android_mods.PRESETS["everything"]
        android_mods.write_settings(values, self.path)
        s = android_mods.read_settings(self.path)
        self.assertEqual(android_mods.preset_of(s), "everything")
        for key, kind, *_ in (m for g, mods in android_mods.GROUPS if g != "challenges" for m in mods):
            if kind in ("story", "storyall"):
                self.assertFalse(s[key])  # a choice of costumes, not a switch: "Everything" leaves the story's own
                continue
            self.assertEqual(s[key], True if kind == "bool" else android_mods.MAX_MULTIPLIER, key)
        self.assertEqual((s["hardEnemies"], s["weaknessOnly"], s["slowSkills"]), (1, False, False))

    def test_groups_and_order(self):
        # Groups by their titles (the catalogue's pods.mods.group.<id>).
        groups = {bunker_text.t(f"pods.mods.group.{g}"): [m[0] for m in mods] for g, mods in android_mods.GROUPS}
        self.assertEqual(list(groups), ["Quests", "Items & shops", "Summons", "World", "Challenges"])
        self.assertEqual(groups["Quests"], ["staminaFree", "unlimitedDailyPlays", "freeSkips", "rewardMultiplier", "expMultiplier"])
        self.assertEqual(groups["Items & shops"], ["staminaItemsToGold", "ticketsToGems", "shopUnlimited", "shopPacksUnlimited", "lostItemGems"])
        self.assertEqual(groups["Summons"], ["allInOne", "noDuplicateFourStar", "pityRewards"])
        self.assertEqual(groups["World"], ["freeHiddenStories", "storyFriends", "storyCharacter", "storyCharacters"])
        self.assertEqual(groups["Challenges"], ["hardEnemies", "hardEnemiesSubjugation", "weaknessOnly", "slowSkills"])
        self.assertEqual(android_mods.CHALLENGE_KEYS, tuple(groups["Challenges"]))

    def test_subjugation_is_opt_in_and_does_not_change_rewards(self):
        self.path.write_text('{"hardEnemies": 2}')
        settings = android_mods.read_settings(self.path)
        self.assertFalse(settings["hardEnemiesSubjugation"])
        settings["hardEnemiesSubjugation"] = True
        android_mods.write_settings(settings, self.path)
        self.assertEqual(android_mods.read_settings(self.path), settings)
        self.assertEqual(android_mods.challenge_bonus(settings), 3)
        self.assertEqual(android_mods.challenge_bonus({**settings, "hardEnemies": 1}), 1)
        for _, _, preset in android_mods.PRESETS.values():
            android_mods.write_settings(preset, self.path)
            self.assertFalse(android_mods.read_settings(self.path)["hardEnemiesSubjugation"])

    def test_validate_new_ranges(self):
        for bad in ({"expMultiplier": 11}, {"expMultiplier": 0}, {"hardEnemies": 4}, {"hardEnemies": 0.5}):
            with self.assertRaises(ValueError, msg=bad):
                android_mods.write_settings(bad, self.path)
        for ok in ({"expMultiplier": 10}, {"hardEnemies": 1.5}, {"hardEnemies": 5}):
            android_mods.write_settings(ok, self.path)

    def test_old_file_keeps_its_mods(self):
        self.path.write_text('{"staminaFree": true, "rewardMultiplier": 10}')
        s = android_mods.read_settings(self.path)
        self.assertTrue(s["staminaFree"])
        self.assertEqual(s["rewardMultiplier"], 10)
        self.assertEqual((s["expMultiplier"], s["hardEnemies"], s["freeSkips"], s["storyFriends"]), (1, 1, False, False))

    def test_challenge_bonus_matches_go(self):
        b = android_mods.challenge_bonus
        on = lambda **kw: {**android_mods.OFF, **kw}
        self.assertEqual(b(on(), False), 1)
        self.assertEqual(b(on(hardEnemies=2), False), 3)
        self.assertEqual(b(on(hardEnemies=5, weaknessOnly=True), False), 10)
        self.assertEqual(b(on(hardEnemies=1.5, slowSkills=True), False), 4)
        self.assertEqual(b(on(weaknessOnly=True, slowSkills=True), False), 4)
        self.assertEqual(b(on(hardEnemies=2, storyFriends=True), False), 3)
        self.assertEqual(b(on(hardEnemies=2, freeSkips=True), False), 1)
        self.assertEqual(b(on(hardEnemies=2, expMultiplier=2), False), 1)
        self.assertEqual(b(on(hardEnemies=2, rewardMultiplier=2), False), 1)
        self.assertEqual(b(on(hardEnemies=2), True), 1)

    def test_out_of_range_or_unknown_settings_are_refused(self):
        for bad in ({"rewardMultiplier": 0}, {"rewardMultiplier": 11}, {"somethingElse": True}):
            with self.assertRaises(ValueError, msg=bad):
                android_mods.write_settings(bad, self.path)
        self.assertFalse(self.path.exists())
        # A broken file reads as no mods, like the server.
        self.path.write_text('{"rewardMultiplier": 50, "staminaFree": true}')
        self.assertEqual(android_mods.read_settings(self.path), android_mods.OFF)

    def test_story_characters_are_saved_as_character_to_costume(self):
        android_mods.write_settings({"storyCharacters": {"10113": 24003, "10105": 10100}}, self.path)
        self.assertEqual(json.loads(self.path.read_text())["storyCharacters"], {"10105": 10100, "10113": 24003})
        s = android_mods.read_settings(self.path)
        self.assertEqual(s["storyCharacters"], {"10105": 10100, "10113": 24003})
        self.assertIsNone(android_mods.preset_of(s))
        self.assertFalse(android_mods.comfort_on(s))  # not a comfort mod: challenges keep their bonus
        self.assertEqual(android_mods.challenge_bonus({**s, "hardEnemies": 2}), 3)
        # Not a story character, the character's own costume, not a costume id: refused, nothing written.
        for bad in ({"24003": 10100}, {"10113": 10113}, {"10113": "2B"}, {"10113": 0}, ["10113"], True):
            with self.assertRaises(ValueError, msg=bad):
                android_mods.write_settings({"storyCharacters": bad}, self.path)
        for bad in (-1, True, "2B"):
            with self.assertRaises(ValueError, msg=bad):
                android_mods.write_settings({"storyCharacter": bad}, self.path)
        # Mama, Papa and Carrier, by minus their actor: someone to replace, and someone to play, the story as too.
        side = {"-4001001": 24003, "10113": -4004001}
        android_mods.write_settings({"storyCharacters": side, "storyCharacter": -4002001}, self.path)
        s = android_mods.read_settings(self.path)
        self.assertEqual((s["storyCharacters"], s["storyCharacter"]), (side, -4002001))
        for bad in ({"-4001001": -4001001}, {"-5": 24003}, {"10113": -5}):
            with self.assertRaises(ValueError, msg=bad):
                android_mods.write_settings({"storyCharacters": bad}, self.path)
        # A file naming a character this build does not know keeps the rest.
        self.path.write_text('{"storyCharacters": {"10113": 24003, "99999": 5}, "staminaFree": true}')
        s = android_mods.read_settings(self.path)
        self.assertEqual((s["storyCharacters"], s["staminaFree"]), ({"10113": 24003}, True))
        android_mods.write_settings({}, self.path)
        self.assertFalse(self.path.exists())

    def test_one_costume_for_the_main_characters_and_a_choice_for_each(self):
        value = lambda form: android_mods.form_value("storyCharacters", None, form)
        main = ["10104", "10105", "10111", "10112", "10113", "10114"]  # Argo, the girl, Levania, Fio, Hina, Yuzuki
        # "Play the story as" alone: every main character, and no other.
        self.assertEqual(value({"storyCharacter": "24003"}), {k: 24003 for k in main})
        self.assertEqual(android_mods.form_value("storyCharacter", "24003", {}), 24003)
        self.assertEqual(android_mods.form_value("storyCharacter", "", {}), 0)
        self.assertEqual(value({"storyCharacter": "-4001001", "storyCharacters.-4004001": "24003", "storyCharacters.-4002001": ""}),
                         {"-4004001": 24003, **{k: -4001001 for k in main}})
        # One of them another costume, one kept as the story has them, and one of the other characters changed.
        form = {"storyCharacter": "24003", "storyCharacters.10114": "25005", "storyCharacters.10112": "original",
                "storyCharacters.10113": "", "storyCharacters.10100": "24004", "storyCharacters.10115": ""}
        want = {k: 24003 for k in main if k != "10112"} | {"10114": 25005, "10100": 24004}
        self.assertEqual(value(form), dict(sorted(want.items())))
        # Without it, only what is chosen for a character; as Hina's own costume, Hina stays herself.
        self.assertEqual(value({"storyCharacters.10113": "24003", "storyCharacters.10114": "", "staminaFree": "on"}), {"10113": 24003})
        self.assertEqual(value({"staminaFree": "on"}), {})
        self.assertEqual(value({"storyCharacter": "10113"}), {k: 10113 for k in main if k != "10113"})
        # The page shows the saved setting as it was chosen.
        import android_story_characters as story
        shown = story.picked({"storyCharacter": 24003, "storyCharacters": value(form)})
        self.assertEqual((shown[10113], shown[10114], shown[10112], shown[10100], shown[10115]), ("", 25005, "original", 24004, ""))
        self.assertEqual(set(story.picked({}).values()), {""})

    def test_keys_match_the_server(self):
        server = (root / "server/internal/mods/mods.go").read_text()
        for key in android_mods.KEYS:
            self.assertIn(f'`json:"{key}"`', server, key)


class Page(unittest.TestCase):
    def test_the_page_renders_every_mod_and_credits_the_comfort_mod(self):
        html = self.render()
        rendered = unescape(html)
        for _, mods in android_mods.GROUPS:
            for key, kind, title, *_ in mods:
                self.assertIn(f'name="{key}.10113"' if kind == "story" else f'name="{key}"', html)
                self.assertIn(bunker_text.t(title), rendered)
        self.assertIn("NavHobbyDev", html)
        self.assertIn(android_mods.COMFORT_MOD, html)
        # The credit is in the Comfort preset's info, not a line on the page.
        comfort = html[html.index('value="comfort"'):]
        comfort = comfort[:comfort.index("</details>")]
        self.assertIn("NavHobbyDev", comfort)
        self.assertIn(android_mods.COMFORT_MOD, comfort)
        self.assertIn(f'Most mods come from the <a href="{android_mods.COMFORT_MOD}">Lunar Tear Comfort Mod</a> by NavHobbyDev.', comfort)
        self.assertNotIn('<p class="credit" data-side>Most mods', html)

    MAIN = [{"id": 10113, "name": "Hina (Dedicated Pupil)"}, {"id": 10114, "name": "Yuzuki (Devoted Student)"}]
    OTHERS = [{"id": 10100, "name": "Rion (Sickly Exile)"}]
    COSTUMES = [("2B", [{"id": 24003, "name": "Praying Battler"}]), ("Hina", [{"id": 10113, "name": "Dedicated Pupil"}])]

    def test_story_characters_one_choice_and_one_for_each(self):
        import android_story_characters as story
        html = self.render({"storyCharacter": 24003, "storyCharacters": {"10113": 24003}})  # Yuzuki kept as he is
        # Each choice is a hidden field the form saves, and a button (the field's label is its label) that
        # opens the chooser. The looks to choose from are the chooser's, by character.
        self.assertIn('<input type="hidden" name="storyCharacter" value="24003">', html)
        self.assertIn('<label for="storyCharacter">Play the story as', html)
        self.assertIn('<button type="button" class="story-pick" id="storyCharacter" data-kind="all" data-who="Play the story as"></button>', html)
        self.assertIn('<details class="story-each" open>', html)  # a character has its own choice: shown
        each = html[html.index('<details class="story-each"'):]
        each = each[:each.index("</details>")]
        self.assertIn("<summary>Choose for each character</summary>", each)
        self.assertIn('<input type="hidden" name="storyCharacters.10113" value="">', each)  # Hina: as everyone
        self.assertIn('<label for="storyCharacters.10113">Hina (Dedicated Pupil)</label>', each)
        self.assertIn('id="storyCharacters.10113" data-kind="main" data-who="Hina" data-self="10113"></button>', each)
        self.assertIn('<input type="hidden" name="storyCharacters.10114" value="original">', each)  # Yuzuki: kept
        # The other story characters, and Mama, Papa and Carrier: as they are unless one is chosen.
        self.assertIn("Other story characters", each)
        self.assertIn('<input type="hidden" name="storyCharacters.10100" value="">', each)
        self.assertIn('id="storyCharacters.10100" data-kind="others"', each)
        self.assertLess(each.index("Other story characters"), each.rindex("Mama, Papa and Carrier"))
        for ident, name in ((-4001001, "Mama"), (-4004001, "Papa"), (-4002001, "Carrier")):
            self.assertIn(f'<input type="hidden" name="storyCharacters.{ident}" value="">', each)
            self.assertIn(f'id="storyCharacters.{ident}" data-kind="side" data-who="{name}" data-self="{ident}"></button>', each)
        # In a row the label is the last but one, which the page's side-by-side layout goes by (automata.css).
        import re
        for row in re.findall(r'<div class="setting">(.*?)</div>', each, flags=re.S):
            self.assertRegex(row.strip(), r'^<input type="hidden"[^>]*>\s*<label[^>]*>[^<]*</label>\s*<button[^>]*></button>$')
        self.assertIn('<div id="story-chooser" class="story-chooser" hidden>', html)
        self.assertIn('{"items": [{"id": 24003, "img": "/decks/portrait/24003.png", "name": "Praying Battler"}], "name": "2B"}', html)
        # Reset: one press, saved at once, and only the story characters change.
        self.assertIn('<button type="submit" class="secondary" formaction="/mods/story/reset" formnovalidate>Reset story characters</button>', html)
        cleared = android_mods.without_story_characters({**android_mods.OFF, "staminaFree": True, "storyCharacter": 24003,
                                                         "storyCharacters": {"10113": 24003, "10100": 24004}})
        self.assertEqual(cleared, {**android_mods.OFF, "staminaFree": True})
        self.assertIn("/mods/story/reset", [r.path for r in android_mods.router.routes])
        # With no choice of its own the section is folded.
        self.assertIn('<details class="story-each">', self.render({"storyCharacter": 24003, "storyCharacters": {str(c): 24003 for c in story.MAIN}}))
        self.assertIn('<details class="story-each">', self.render())
        # A costume choice is neither a comfort mod nor a challenge to the live bonus line.
        self.assertIn('data-group="world" open>', html)
        self.assertIn('name="freeHiddenStories"', html)
        self.assertIn("Unlock Hidden Stories", html)
        self.assertIn('form.querySelectorAll("[data-comfort] input[type=checkbox], [data-comfort] select")', html)
        # Before the game's names were read there is nothing to choose from, and the page says why.
        empty = self.render(main=[], costumes=[], others=[])
        self.assertNotIn('name="storyCharacters.', empty)
        self.assertNotIn('<select name="storyCharacter"', empty)
        self.assertNotIn("/mods/story/reset", empty)
        self.assertIn("Start the game once first, so the costume list can load.", empty)

    def render(self, settings=None, paused=False, main=MAIN, costumes=COSTUMES, others=OTHERS, startup=(), **extra):
        import android_story_characters as story
        from jinja2 import Environment, FileSystemLoader
        env = Environment(loader=FileSystemLoader(str(Path(android_mods.__file__).parent / "web/templates")), autoescape=True)  # as the app
        import bunker_text
        bunker_text.install(env)
        settings = {**android_mods.OFF, **(settings or {})}
        request = {"cookies": {}, "state": {}, "app": {"state": {"external_mods": False}}}
        return env.get_template("mods.html").render(request=request, active="mods", settings=settings, groups=android_mods.GROUPS,
            presets=android_mods.PRESETS, current=android_mods.preset_of(settings), max_multiplier=10,
            hard_enemies=android_mods.HARD_ENEMIES, source=android_mods.COMFORT_MOD, message="", error="",
            story_main=main, story_others=others, story_side=story.side() if main else [],
            story_groups=[{"name": name, "items": [{**c, "img": f"/decks/portrait/{c['id']}.png"} for c in looks]} for name, looks in costumes],
            story_picked=story.picked(settings), story_keep=story.KEEP, startup=startup, **extra,
            **android_mods.bonus_view(settings, paused))

    def test_subjugation_switch_follows_hard_enemies(self):
        html = self.render({"hardEnemies": 2, "hardEnemiesSubjugation": True})
        self.assertLess(html.index('name="hardEnemies"'), html.index('name="hardEnemiesSubjugation" checked'))
        self.assertIn("Include Subjugation bosses", html)
        self.assertNotIn('name="hardEnemiesSubjugation" checked', self.render())

    def test_page_groups_render_and_fold(self):
        import re
        html = self.render()
        for group, title in [("Preset", "Preset")] + [(g, bunker_text.t(f"pods.mods.group.{g}")) for g, _ in android_mods.GROUPS]:
            name = re.escape(title.replace("&", "&amp;"))
            self.assertRegex(html, r'<details class="mods-group" data-group="%s" open[^>]*>\s*<summary[^>]*>[^<]*%s' % (re.escape(group), name), group)
        self.assertIn("localStorage", html)  # which groups are folded, per viewer
        self.assertIn("Everything", html)

    def test_bonus_line(self):
        self.assertIn("Turn on a challenge to earn it.", self.render())
        html = self.render({"hardEnemies": 2})
        self.assertIn('id="bonus-x">×3<', html)
        self.assertIn("Earned on every quest clear.", html)
        self.assertIn("Paused: a Quests, Items &amp; shops or Summons mod is on.", self.render({"hardEnemies": 2, "freeSkips": True}))
        self.assertIn("Paused until tomorrow: you started a new day.", self.render({"hardEnemies": 2}, paused=True))
        self.assertIn('<option value="2" selected>Enemies ×2 — rewards ×3</option>', html)

    def test_the_live_bonus_line_knows_about_a_new_day(self):
        # Loaded with no challenge on, or with a comfort mod on, the page must
        # still pause the bonus once a challenge is ticked or the mod unticked.
        for settings in ({}, {"hardEnemies": 2, "freeSkips": True}):
            self.assertIn("PAUSED_TODAY = true", self.render(settings, paused=True), settings)
            self.assertIn("PAUSED_TODAY = false", self.render(settings), settings)

    def test_saved_message_says_what_happened_to_the_challenges(self):
        with unittest.mock.patch.object(android_runtime, "next_step", lambda: "NEXT"):
            self.assertEqual(android_mods.saved_message("Saved.", False, {**android_mods.OFF}),
                             "Saved. The mods apply from the game's next action.")
            self.assertEqual(android_mods.saved_message("Saved.", True, {**android_mods.OFF, "slowSkills": True}),
                             "Saved. Challenges are on. NEXT")
            self.assertEqual(android_mods.saved_message("Saved.", True, {**android_mods.OFF}),
                             "Saved. Challenges are off. NEXT")
            self.assertEqual(android_mods.saved_message("Saved.", True, {**android_mods.OFF, "storyCharacters": {"10113": 24003}}),
                             "Saved. The story now uses the characters you picked. NEXT")
            self.assertEqual(android_mods.saved_message("Saved.", True, {**android_mods.OFF}, had_story=True),
                             "Saved. The story is back to its own characters. NEXT")
            self.assertEqual(android_mods.saved_message("Saved.", True, {**android_mods.OFF, "slowSkills": True,
                                                                         "storyCharacters": {"10113": 24003}}),
                             "Saved. Challenges are on. NEXT")

    def test_free_camera_is_a_file_the_game_reads(self):
        # free_cam.conf beside the saves (free_cam.c reads it): on is "enabled=on", off is no file.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "free_cam.conf"
            self.assertFalse(android_mods.read_switch(path))
            android_mods.write_switch(path, True)
            self.assertEqual(path.read_text(), "enabled=on\n")
            self.assertTrue(android_mods.read_switch(path))
            path.write_text("enabled = off\n")
            self.assertFalse(android_mods.read_switch(path))
            android_mods.write_switch(path, False)
            self.assertFalse(path.exists())

    def test_startup_is_opt_in_and_independent_of_gameplay_and_presets(self):
        import asyncio
        from urllib.parse import parse_qs, urlparse

        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db"), \
                unittest.mock.patch.object(android_mods, "save_settings", return_value=False) as save, \
                unittest.mock.patch.object(android_mods, "read_settings", lambda: dict(android_mods.OFF)):
            path = Path(tmp) / "skip_startup.conf"
            self.assertIn('name="skipStartup">', self.render())
            request = unittest.mock.Mock(spec=["form"])
            request.form = unittest.mock.AsyncMock(return_value={"skipStartup": "on"})
            response = asyncio.run(android_mods.save(request))
            message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
            self.assertIn("next launch", message)
            self.assertEqual(path.read_text(), "enabled=on\n")
            self.assertEqual(save.call_args.args[0], android_mods.OFF)
            html = self.render({"hardEnemies": 2}, startup=android_mods.read_switches(path))
            self.assertIn('name="skipStartup" checked', html)
            self.assertIn("Earned on every quest clear.", html)
            request.form.return_value = {"name": "original"}
            asyncio.run(android_mods.preset(request))
            self.assertTrue(path.exists())
            request.form.return_value = {}
            save.side_effect = OSError("save failed")
            asyncio.run(android_mods.save(request))
            self.assertTrue(path.exists())
            save.side_effect = None
            asyncio.run(android_mods.save(request))
            self.assertFalse(path.exists())

    def test_news_counts_and_roulette_save_independently(self):
        import asyncio

        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db"), \
                unittest.mock.patch.object(android_mods, "save_settings", return_value=False) as save, \
                unittest.mock.patch.object(android_mods, "read_settings", lambda: dict(android_mods.OFF)):
            path = Path(tmp) / "skip_startup.conf"
            request = unittest.mock.Mock(spec=["form"])
            names = {"skipStartup": "enabled", "skipMamaNews": "skip_news",
                     "hideRewardCounts": "hide_reward_counts", "hideRoulette": "hide_roulette"}
            for selected in [set(names), {"skipMamaNews"}, {"hideRewardCounts"}, {"hideRoulette"}, set()]:
                request.form = unittest.mock.AsyncMock(return_value={name: "on" for name in selected})
                asyncio.run(android_mods.save(request))
                self.assertEqual(save.call_args.args[0], android_mods.OFF)
                switches = android_mods.read_switches(path)
                self.assertEqual(switches, {names[name] for name in selected})
                html = self.render(startup=switches)
                for name in names:
                    checked = " checked" if name in selected else ""
                    self.assertIn(f'name="{name}"{checked}>', html)
                self.assertNotIn('data-group="interface" open data-comfort', html)
                self.assertIn('data-group="quests" open data-comfort', html)
            self.assertFalse(path.exists())

    def test_real_time_follows_host_support_and_is_not_part_of_a_preset(self):
        import asyncio
        from types import SimpleNamespace as N
        from urllib.parse import parse_qs, urlparse

        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db"), \
                unittest.mock.patch.object(android_mods, "save_settings", return_value=False) as save, \
                unittest.mock.patch.object(android_mods, "read_settings", lambda: dict(android_mods.OFF)):
            path = Path(tmp) / "real_time_battles.conf"
            self.assertFalse(path.exists())
            self.assertNotIn('name="realTimeBattles"', self.render())
            for mode in ("touch", "desktop"):
                state = N(real_time_battles=mode, desktop_pods=mode == "desktop")
                request = N(app=N(state=state), form=unittest.mock.AsyncMock(return_value={"realTimeBattles": "on"}))
                controls = android_mods.real_time_controls(request)
                self.assertEqual(controls, mode)
                html = self.render(real_time_controls=controls)
                self.assertIn('name="realTimeBattles">', html)
                self.assertIn("Drag on the left" if mode == "touch" else "WASD", html)
                response = asyncio.run(android_mods.save(request))
                message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
                self.assertIn("next wave", message)
                self.assertNotIn("next launch", message)
                self.assertEqual(save.call_args.args[0], android_mods.OFF)
                self.assertEqual(path.read_text(), "enabled=on\n")
                request.form.return_value = {"name": "original"}
                asyncio.run(android_mods.preset(request))
                self.assertTrue(android_mods.read_switch(path))
                # An older desktop player may run the same Android pages.
                request.form.return_value = {}
                state.desktop_pods = mode != "desktop"
                asyncio.run(android_mods.save(request))
                self.assertTrue(android_mods.read_switch(path))
                state.desktop_pods = mode == "desktop"
                asyncio.run(android_mods.save(request))
                self.assertFalse(path.exists())

    def test_free_camera_is_offered_only_where_the_game_has_it(self):
        from types import SimpleNamespace as N
        self.assertFalse(android_mods.free_camera_offered(N()))
        self.assertFalse(android_mods.free_camera_offered(N(app=N(state=N()))))
        self.assertTrue(android_mods.free_camera_offered(N(app=N(state=N(free_camera=True)))))

    def test_saving_keeps_pod_programs_answering(self):
        # A challenge change rewrites the game data for seconds: that runs
        # off the event loop, so other pages keep loading meanwhile.
        import asyncio

        class Request:
            def __init__(self, form):
                self._form = form

            async def form(self):
                return self._form
        ran = []

        def save_settings(settings):
            try:
                asyncio.get_running_loop()
                ran.append("on the event loop")
            except RuntimeError:
                ran.append("off it")
            return False
        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db"), \
                unittest.mock.patch.object(android_mods, "save_settings", save_settings), \
                unittest.mock.patch.object(android_mods, "read_settings", lambda: dict(android_mods.OFF)):
            asyncio.run(android_mods.save(Request({})))
            asyncio.run(android_mods.preset(Request({"name": "original"})))
        self.assertEqual(ran, ["off it", "off it"])

    def test_reset_puts_the_story_characters_back_and_keeps_the_other_mods(self):
        import asyncio
        from urllib.parse import parse_qs, urlparse
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mods.json"
            android_mods.write_settings({"staminaFree": True, "rewardMultiplier": 3, "storyCharacter": 24003,
                                         "storyCharacters": {"10113": 24003, "10100": 24004}}, path)
            saved = []

            def save_settings(settings):  # as the page's: writes the file; the game data is not this test's business
                saved.append(settings)
                android_mods.write_settings(settings, path)
                return True
            with unittest.mock.patch.object(android_mods, "save_settings", save_settings), \
                    unittest.mock.patch.object(android_mods, "mods_path", lambda: path), \
                    unittest.mock.patch.object(android_runtime, "next_step", lambda: "NEXT"):
                response = asyncio.run(android_mods.reset_story_characters())
            after = android_mods.read_settings(path)
            self.assertEqual((after["storyCharacter"], after["storyCharacters"]), (0, {}))
            self.assertEqual((after["staminaFree"], after["rewardMultiplier"]), (True, 3))
            self.assertEqual(len(saved), 1)
            message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
            self.assertEqual(message, "Saved. The story is back to its own characters. NEXT")

    def test_changing_mods_leaves_the_game_running(self):
        # The server reads mods.json as each mod is used: nothing to restart.
        self.assertIn("/mods", android_runtime.LIVE_SAFE)
        self.assertIn("/mods/preset", android_runtime.LIVE_SAFE)


if __name__ == "__main__":
    unittest.main()
