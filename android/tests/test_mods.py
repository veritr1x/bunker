"""Pod Programs > Mods: mods.json, its presets and the page.

Every mod is off without the file. Needs fastapi and jinja2.
"""

import asyncio
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from urllib.parse import parse_qs, urlparse

import android_mods
import android_runtime
import android_story_characters as story
import bunker_text
import mod_settings
import pytest
from external_mods import effects
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]


class _AsyncForm:
    def __init__(self, values):
        self.values = values

    async def __call__(self):
        return self.values


class _SaveSettings:
    def __init__(self):
        self.calls = []
        self.fail = False

    def __call__(self, settings):
        self.calls.append(settings)
        if self.fail:
            raise OSError("save failed")
        return False


class TestSettings:
    @pytest.fixture(autouse=True)
    def _settings_path(self, tmp_path):
        self.path = tmp_path / "mods.json"

    def _write_refused(self, settings):
        try:
            android_mods.write_settings(settings, self.path)
        except ValueError:
            return
        pytest.fail(f"expected ValueError for {settings!r}")

    def test_no_file_means_every_mod_off(self):
        s = android_mods.read_settings(self.path)
        assert s == android_mods.OFF
        assert s["rewardMultiplier"] == 1
        assert not any(v for k, v in s.items() if android_mods.KIND[k] == "bool")
        assert all(v == 1 for k, v in s.items() if android_mods.KIND[k] in ("multiplier", "hard"))
        assert (s["storyCharacters"], s["storyCharacter"]) == ({}, 0)
        assert android_mods.preset_of(s) == "original"

    def test_saving_and_reading_back(self):
        android_mods.write_settings({"staminaFree": True, "rewardMultiplier": 4}, self.path)
        saved = json.loads(self.path.read_text())
        assert saved["staminaFree"]
        assert saved["rewardMultiplier"] == 4
        # Every key the server knows is written, so the file says what is off too.
        assert set(saved) == set(android_mods.KEYS)
        s = android_mods.read_settings(self.path)
        assert s["staminaFree"]
        assert not s["shopUnlimited"]
        assert android_mods.preset_of(s) is None

    def test_turning_everything_off_removes_the_file(self):
        android_mods.write_settings({"shopUnlimited": True}, self.path)
        assert self.path.exists()
        android_mods.write_settings({}, self.path)
        assert not self.path.exists()

    def test_comfort_preset_is_the_comfort_mods_eight(self):
        _, _, values = android_mods.PRESETS["comfort"]
        android_mods.write_settings(values, self.path)
        s = android_mods.read_settings(self.path)
        assert android_mods.preset_of(s) == "comfort"
        assert s["rewardMultiplier"] == android_mods.MAX_MULTIPLIER
        on = {k for k, v in s.items() if v is True}
        assert on == {
            "staminaFree",
            "staminaItemsToGold",
            "ticketsToGems",
            "shopUnlimited",
            "lostItemGems",
            "noDuplicateFourStar",
            "pityRewards",
        }
        assert s["expMultiplier"] == 1
        assert s["hardEnemies"] == 1

    def test_all_in_one_is_opt_in_and_saved_independently(self):
        android_mods.write_settings({"freeSkips": True}, self.path)
        prior = json.loads(self.path.read_text())
        prior.pop("allInOne")
        self.path.write_text(json.dumps(prior))
        settings = android_mods.read_settings(self.path)
        assert not settings["allInOne"]
        android_mods.write_settings({**settings, "allInOne": True}, self.path)
        assert android_mods.read_settings(self.path) == {**settings, "allInOne": True}
        assert android_mods.comfort_on({**android_mods.OFF, "allInOne": True})

    def test_everything_preset(self):
        _, _, values = android_mods.PRESETS["everything"]
        android_mods.write_settings(values, self.path)
        s = android_mods.read_settings(self.path)
        assert android_mods.preset_of(s) == "everything"
        for key, kind, *_ in (m for g, mods in android_mods.GROUPS if g != "challenges" for m in mods):
            if kind in ("story", "storyall"):
                assert not s[key]  # a choice of costumes, not a switch: "Everything" leaves the story's own
                continue
            assert s[key] == (True if kind == "bool" else android_mods.MAX_MULTIPLIER), key
        assert (s["hardEnemies"], s["weaknessOnly"], s["slowSkills"]) == (1, False, False)

    def test_groups_and_order(self):
        # Groups by their titles (the catalogue's pods.mods.group.<id>).
        groups = {bunker_text.t(f"pods.mods.group.{g}"): [m[0] for m in mods] for g, mods in android_mods.GROUPS}
        assert list(groups) == ["Quests", "Items & shops", "Summons", "World", "Challenges"]
        assert groups["Quests"] == ["staminaFree", "unlimitedDailyPlays", "freeSkips", "rewardMultiplier", "expMultiplier"]
        assert groups["Items & shops"] == ["staminaItemsToGold", "ticketsToGems", "shopUnlimited", "shopPacksUnlimited", "lostItemGems"]
        assert groups["Summons"] == ["allInOne", "noDuplicateFourStar", "pityRewards"]
        assert groups["World"] == ["freeHiddenStories", "storyFriends", "storyCharacter", "storyCharacters"]
        assert groups["Challenges"] == ["hardEnemies", "hardEnemiesSubjugation", "weaknessOnly", "slowSkills"]
        assert tuple(groups["Challenges"]) == android_mods.CHALLENGE_KEYS

    def test_packs_take_their_settings_from_the_table(self):
        titles = {key: title for _, mods in android_mods.GROUPS for key, _, title, _ in mods}
        assert {key: bunker_text.t(title) for key, title in titles.items()} == mod_settings.NAMES
        offered = set(android_mods.KEYS)
        assert {*effects.SWITCHES, *effects.NUMBERS, "storyCharacters"} == offered
        assert set(effects.NUMBERS) == {"rewardMultiplier", "expMultiplier", "hardEnemies", "storyCharacter"}
        assert ("storyCharacters", *android_mods.CHALLENGE_KEYS) == effects.DATA
        assert all(effects.LABELS[key] == mod_settings.NAMES[key] for key in offered)

    def test_a_pack_is_held_to_the_tables_values(self):
        for key, good, bad in (("hardEnemies", 1.5, 4), ("rewardMultiplier", 10, 11), ("staminaFree", True, 1)):
            assert effects._check(key, good) == good
            with pytest.raises(ValueError, match="Invalid value"):
                effects._check(key, bad)
        with pytest.raises(ValueError, match="Unknown effect"):
            effects._check("noSuchMod", True)

    def test_packs_reach_the_settings_added_after_the_first_packs(self):
        later = {"shopPacksUnlimited": True, "allInOne": True, "freeHiddenStories": True, "hardEnemiesSubjugation": True}
        pack = {"id": "later", "effects": {**later, "hardEnemies": 2}}
        policy, player = effects.plan([pack])
        assert policy["settings"] == {**later, "hardEnemies": 2}
        assert not player
        # What the server reads is what the Mods page would have saved, so its own check passes.
        merged = effects.effective(dict(android_mods.OFF), policy)
        android_mods.validate({key: merged[key] for key in android_mods.KEYS})
        assert all(merged[key] is True for key in later)
        # Including Subjugation bosses changes the game data, as it does from the Mods page.
        assert effects.data_settings(policy) == {"hardEnemies": 2, "hardEnemiesSubjugation": True}
        with pytest.raises(ValueError, match="both control"):
            effects.plan([pack, {"id": "other", "effects": {"allInOne": False}}])

    def test_subjugation_is_opt_in_and_does_not_change_rewards(self):
        self.path.write_text('{"hardEnemies": 2}')
        settings = android_mods.read_settings(self.path)
        assert not settings["hardEnemiesSubjugation"]
        settings["hardEnemiesSubjugation"] = True
        android_mods.write_settings(settings, self.path)
        assert android_mods.read_settings(self.path) == settings
        assert android_mods.challenge_bonus(settings) == 3
        assert android_mods.challenge_bonus({**settings, "hardEnemies": 1}) == 1
        for _, _, preset in android_mods.PRESETS.values():
            android_mods.write_settings(preset, self.path)
            assert not android_mods.read_settings(self.path)["hardEnemiesSubjugation"]

    def test_validate_new_ranges(self):
        for bad in ({"expMultiplier": 11}, {"expMultiplier": 0}, {"hardEnemies": 4}, {"hardEnemies": 0.5}):
            self._write_refused(bad)
        for ok in ({"expMultiplier": 10}, {"hardEnemies": 1.5}, {"hardEnemies": 5}):
            android_mods.write_settings(ok, self.path)

    def test_old_file_keeps_its_mods(self):
        self.path.write_text('{"staminaFree": true, "rewardMultiplier": 10}')
        s = android_mods.read_settings(self.path)
        assert s["staminaFree"]
        assert s["rewardMultiplier"] == 10
        assert (s["expMultiplier"], s["hardEnemies"], s["freeSkips"], s["storyFriends"]) == (1, 1, False, False)

    def test_challenge_bonus_matches_go(self):
        b = android_mods.challenge_bonus
        on = lambda **kw: {**android_mods.OFF, **kw}
        assert b(on(), False) == 1
        assert b(on(hardEnemies=2), False) == 3
        assert b(on(hardEnemies=5, weaknessOnly=True), False) == 10
        assert b(on(hardEnemies=1.5, slowSkills=True), False) == 4
        assert b(on(weaknessOnly=True, slowSkills=True), False) == 4
        assert b(on(hardEnemies=2, storyFriends=True), False) == 3
        assert b(on(hardEnemies=2, freeSkips=True), False) == 1
        assert b(on(hardEnemies=2, expMultiplier=2), False) == 1
        assert b(on(hardEnemies=2, rewardMultiplier=2), False) == 1
        assert b(on(hardEnemies=2), True) == 1

    def test_out_of_range_or_unknown_settings_are_refused(self):
        for bad in ({"rewardMultiplier": 0}, {"rewardMultiplier": 11}, {"somethingElse": True}):
            self._write_refused(bad)
        assert not self.path.exists()
        # A broken file reads as no mods, like the server.
        self.path.write_text('{"rewardMultiplier": 50, "staminaFree": true}')
        assert android_mods.read_settings(self.path) == android_mods.OFF

    def test_story_characters_are_saved_as_character_to_costume(self):
        android_mods.write_settings({"storyCharacters": {"10113": 24003, "10105": 10100}}, self.path)
        assert json.loads(self.path.read_text())["storyCharacters"] == {"10105": 10100, "10113": 24003}
        s = android_mods.read_settings(self.path)
        assert s["storyCharacters"] == {"10105": 10100, "10113": 24003}
        assert android_mods.preset_of(s) is None
        assert not android_mods.comfort_on(s)  # not a comfort mod: challenges keep their bonus
        assert android_mods.challenge_bonus({**s, "hardEnemies": 2}) == 3
        # Not a story character, the character's own costume, not a costume id: refused, nothing written.
        for bad in ({"24003": 10100}, {"10113": 10113}, {"10113": "2B"}, {"10113": 0}, ["10113"], True):
            self._write_refused({"storyCharacters": bad})
        for bad in (-1, True, "2B"):
            self._write_refused({"storyCharacter": bad})
        # Mama, Papa and Carrier, by minus their actor: someone to replace, and someone to play, the story as too.
        side = {"-4001001": 24003, "10113": -4004001}
        android_mods.write_settings({"storyCharacters": side, "storyCharacter": -4002001}, self.path)
        s = android_mods.read_settings(self.path)
        assert (s["storyCharacters"], s["storyCharacter"]) == (side, -4002001)
        for bad in ({"-4001001": -4001001}, {"-5": 24003}, {"10113": -5}):
            self._write_refused({"storyCharacters": bad})
        # A file naming a character this build does not know keeps the rest.
        self.path.write_text('{"storyCharacters": {"10113": 24003, "99999": 5}, "staminaFree": true}')
        s = android_mods.read_settings(self.path)
        assert (s["storyCharacters"], s["staminaFree"]) == ({"10113": 24003}, True)
        android_mods.write_settings({}, self.path)
        assert not self.path.exists()

    def test_one_costume_for_the_main_characters_and_a_choice_for_each(self):
        value = lambda form: android_mods.form_value("storyCharacters", None, form)
        main = ["10104", "10105", "10111", "10112", "10113", "10114"]  # Argo, the girl, Levania, Fio, Hina, Yuzuki
        # "Play the story as" alone: every main character, and no other.
        assert value({"storyCharacter": "24003"}) == dict.fromkeys(main, 24003)
        assert android_mods.form_value("storyCharacter", "24003", {}) == 24003
        assert android_mods.form_value("storyCharacter", "", {}) == 0
        assert value({"storyCharacter": "-4001001", "storyCharacters.-4004001": "24003", "storyCharacters.-4002001": ""}) == {
            "-4004001": 24003,
            **dict.fromkeys(main, -4001001),
        }
        # One of them another costume, one kept as the story has them, and one of the other characters changed.
        form = {
            "storyCharacter": "24003",
            "storyCharacters.10114": "25005",
            "storyCharacters.10112": "original",
            "storyCharacters.10113": "",
            "storyCharacters.10100": "24004",
            "storyCharacters.10115": "",
        }
        want = {k: 24003 for k in main if k != "10112"} | {"10114": 25005, "10100": 24004}
        assert value(form) == dict(sorted(want.items()))
        # Without it, only what is chosen for a character; as Hina's own costume, Hina stays herself.
        assert value({"storyCharacters.10113": "24003", "storyCharacters.10114": "", "staminaFree": "on"}) == {"10113": 24003}
        assert value({"staminaFree": "on"}) == {}
        assert value({"storyCharacter": "10113"}) == {k: 10113 for k in main if k != "10113"}
        # The page shows the saved setting as it was chosen.
        shown = story.picked({"storyCharacter": 24003, "storyCharacters": value(form)})
        assert (shown[10113], shown[10114], shown[10112], shown[10100], shown[10115]) == ("", 25005, "original", 24004, "")
        assert set(story.picked({}).values()) == {""}

    def test_keys_match_the_server(self):
        server = (ROOT / "server/internal/mods/mods.go").read_text()
        for key in android_mods.KEYS:
            assert f'`json:"{key}"`' in server, key


class TestPage:
    def test_the_page_renders_every_mod_and_credits_the_comfort_mod(self, render):
        html = render()
        rendered = unescape(html)
        for _, mods in android_mods.GROUPS:
            for key, kind, title, *_ in mods:
                assert (f'name="{key}.10113"' if kind == "story" else f'name="{key}"') in html
                assert bunker_text.t(title) in rendered
        assert "NavHobbyDev" in html
        assert android_mods.COMFORT_MOD in html
        # The credit is in the Comfort preset's info, not a line on the page.
        comfort = html[html.index('value="comfort"') :]
        comfort = comfort[: comfort.index("</details>")]
        assert "NavHobbyDev" in comfort
        assert android_mods.COMFORT_MOD in comfort
        assert f'Most mods come from the <a href="{android_mods.COMFORT_MOD}">Lunar Tear Comfort Mod</a> by NavHobbyDev.' in comfort
        assert '<p class="credit" data-side>Most mods' not in html

    MAIN: ClassVar[list[dict[str, object]]] = [
        {"id": 10113, "name": "Hina (Dedicated Pupil)"},
        {"id": 10114, "name": "Yuzuki (Devoted Student)"},
    ]
    OTHERS: ClassVar[list[dict[str, object]]] = [{"id": 10100, "name": "Rion (Sickly Exile)"}]
    COSTUMES: ClassVar[list[tuple[str, list[dict[str, object]]]]] = [
        ("2B", [{"id": 24003, "name": "Praying Battler"}]),
        ("Hina", [{"id": 10113, "name": "Dedicated Pupil"}]),
    ]

    def test_story_characters_one_choice_and_one_for_each(self, render):
        html = render({"storyCharacter": 24003, "storyCharacters": {"10113": 24003}})  # Yuzuki kept as he is
        # Each choice is a hidden field the form saves, and a button (the field's label is its label) that
        # opens the chooser. The looks to choose from are the chooser's, by character.
        assert '<input type="hidden" name="storyCharacter" value="24003">' in html
        assert '<label for="storyCharacter">Play the story as' in html
        assert '<button type="button" class="story-pick" id="storyCharacter" data-kind="all" data-who="Play the story as"></button>' in html
        assert '<details class="story-each" open>' in html  # a character has its own choice: shown
        each = html[html.index('<details class="story-each"') :]
        each = each[: each.index("</details>")]
        assert "<summary>Choose for each character</summary>" in each
        assert '<input type="hidden" name="storyCharacters.10113" value="">' in each  # Hina: as everyone
        assert '<label for="storyCharacters.10113">Hina (Dedicated Pupil)</label>' in each
        assert 'id="storyCharacters.10113" data-kind="main" data-who="Hina" data-self="10113"></button>' in each
        assert '<input type="hidden" name="storyCharacters.10114" value="original">' in each  # Yuzuki: kept
        # The other story characters, and Mama, Papa and Carrier: as they are unless one is chosen.
        assert "Other story characters" in each
        assert '<input type="hidden" name="storyCharacters.10100" value="">' in each
        assert 'id="storyCharacters.10100" data-kind="others"' in each
        assert each.index("Other story characters") < each.rindex("Mama, Papa and Carrier")
        for ident, name in ((-4001001, "Mama"), (-4004001, "Papa"), (-4002001, "Carrier")):
            assert f'<input type="hidden" name="storyCharacters.{ident}" value="">' in each
            assert f'id="storyCharacters.{ident}" data-kind="side" data-who="{name}" data-self="{ident}"></button>' in each
        # In a row the label is the last but one, which the page's side-by-side layout goes by (automata.css).
        for row in re.findall(r'<div class="setting">(.*?)</div>', each, flags=re.DOTALL):
            assert re.search(r'^<input type="hidden"[^>]*>\s*<label[^>]*>[^<]*</label>\s*<button[^>]*></button>$', row.strip())
        assert '<div id="story-chooser" class="story-chooser" hidden>' in html
        assert '{"items": [{"id": 24003, "img": "/decks/portrait/24003.png", "name": "Praying Battler"}], "name": "2B"}' in html
        # Reset: one press, saved at once, and only the story characters change.
        assert (
            '<button type="submit" class="secondary" formaction="/mods/story/reset" formnovalidate>Reset story characters</button>' in html
        )
        cleared = android_mods.without_story_characters(
            {**android_mods.OFF, "staminaFree": True, "storyCharacter": 24003, "storyCharacters": {"10113": 24003, "10100": 24004}}
        )
        assert cleared == {**android_mods.OFF, "staminaFree": True}
        assert "/mods/story/reset" in [r.path for r in android_mods.router.routes]
        # With no choice of its own the section is folded.
        assert '<details class="story-each">' in render({"storyCharacter": 24003, "storyCharacters": {str(c): 24003 for c in story.MAIN}})
        assert '<details class="story-each">' in render()
        # A costume choice is neither a comfort mod nor a challenge to the live bonus line.
        assert 'data-group="world" open>' in html
        assert 'name="freeHiddenStories"' in html
        assert "Unlock Hidden Stories" in html
        assert "Unlock All Stories" in html
        assert 'form.querySelectorAll("[data-comfort] input[type=checkbox], [data-comfort] select")' in html
        # Before the game's names were read there is nothing to choose from, and the page says why.
        empty = render(main=[], costumes=[], others=[])
        assert 'name="storyCharacters.' not in empty
        assert '<select name="storyCharacter"' not in empty
        assert "/mods/story/reset" not in empty
        assert "Start the game once first, so the costume list can load." in empty

    @pytest.fixture
    def render(self):
        main_default, costumes_default, others_default = self.MAIN, self.COSTUMES, self.OTHERS

        def render_page(
            settings=None,
            paused=False,
            main=main_default,
            costumes=costumes_default,
            others=others_default,
            startup=(),
            visual=False,
            **extra,
        ):
            env = Environment(
                loader=FileSystemLoader(str(Path(android_mods.__file__).parent / "lunar_base/web/templates")), autoescape=True
            )  # as the app
            bunker_text.install(env)
            settings = {**android_mods.OFF, **(settings or {})}
            request = {"cookies": {}, "state": {"visual": True} if visual else {}, "app": {"state": {"external_mods": False}}}
            return env.get_template("mods.html").render(
                request=request,
                active="mods",
                settings=settings,
                groups=android_mods.GROUPS,
                presets=android_mods.PRESETS,
                current=android_mods.preset_of(settings),
                max_multiplier=10,
                hard_enemies=android_mods.HARD_ENEMIES,
                source=android_mods.COMFORT_MOD,
                message="",
                error="",
                story_main=main,
                story_others=others,
                story_side=story.side() if main else [],
                story_groups=[
                    {"name": name, "items": [{**c, "img": f"/decks/portrait/{c['id']}.png"} for c in looks]} for name, looks in costumes
                ],
                story_picked=story.picked(settings),
                story_keep=story.KEEP,
                startup=startup,
                battle_options=android_mods.BATTLE_OPTIONS,
                **extra,
                **android_mods.bonus_view(settings, paused),
            )

        return render_page

    def test_subjugation_switch_follows_hard_enemies(self, render):
        html = render({"hardEnemies": 2, "hardEnemiesSubjugation": True})
        assert html.index('name="hardEnemies"') < html.index('name="hardEnemiesSubjugation" checked')
        assert "Include Subjugation bosses" in html
        assert 'name="hardEnemiesSubjugation" checked' not in render()

    def test_page_groups_render_and_fold(self, render):
        html = render()
        for group, title in [("Preset", "Preset")] + [(g, bunker_text.t(f"pods.mods.group.{g}")) for g, _ in android_mods.GROUPS]:
            name = re.escape(title.replace("&", "&amp;"))
            assert re.search(
                rf'<details class="mods-group" data-group="{re.escape(group)}" open[^>]*>\s*<summary[^>]*>[^<]*{name}', html
            ), group
        assert "localStorage" in html  # which groups are folded, per viewer
        assert "Everything" in html

    def test_bonus_line(self, render):
        assert "Turn on a challenge to earn it." in render()
        html = render({"hardEnemies": 2})
        assert 'id="bonus-x">×3<' in html
        assert "Earned on every quest clear." in html
        assert "Paused: a Quests, Items &amp; shops or Summons mod is on." in render({"hardEnemies": 2, "freeSkips": True})
        assert "Paused until tomorrow: you started a new day." in render({"hardEnemies": 2}, paused=True)
        assert '<option value="2" selected>Enemies ×2 — rewards ×3</option>' in html

    def test_the_live_bonus_line_knows_about_a_new_day(self, render):
        # Loaded with no challenge on, or with a comfort mod on, the page must
        # still pause the bonus once a challenge is ticked or the mod unticked.
        for settings in ({}, {"hardEnemies": 2, "freeSkips": True}):
            assert "PAUSED_TODAY = true" in render(settings, paused=True), settings
            assert "PAUSED_TODAY = false" in render(settings), settings

    def test_saved_message_says_what_happened_to_the_challenges(self, monkeypatch):
        with monkeypatch.context() as patch_next:
            patch_next.setattr(android_runtime, "next_step", lambda: "NEXT")
            assert android_mods.saved_message("Saved.", False, {**android_mods.OFF}) == "Saved. The mods apply from the game's next action."
            assert android_mods.saved_message("Saved.", True, {**android_mods.OFF, "slowSkills": True}) == "Saved. Challenges are on. NEXT"
            assert android_mods.saved_message("Saved.", True, {**android_mods.OFF}) == "Saved. Challenges are off. NEXT"
            assert (
                android_mods.saved_message("Saved.", True, {**android_mods.OFF, "storyCharacters": {"10113": 24003}})
                == "Saved. The story now uses the characters you picked. NEXT"
            )
            assert (
                android_mods.saved_message("Saved.", True, {**android_mods.OFF}, had_story=True)
                == "Saved. The story is back to its own characters. NEXT"
            )
            assert (
                android_mods.saved_message("Saved.", True, {**android_mods.OFF, "slowSkills": True, "storyCharacters": {"10113": 24003}})
                == "Saved. Challenges are on. NEXT"
            )

    def test_free_camera_is_a_file_the_game_reads(self):
        # free_cam.conf beside the saves (free_cam.c reads it): on is "enabled=on", off is no file.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "free_cam.conf"
            assert not android_mods.read_switch(path)
            android_mods.write_switch(path, True)
            assert path.read_text() == "enabled=on\n"
            assert android_mods.read_switch(path)
            path.write_text("enabled = off\n")
            assert not android_mods.read_switch(path)
            android_mods.write_switch(path, False)
            assert not path.exists()

    def test_startup_is_opt_in_and_independent_of_gameplay_and_presets(self, render, monkeypatch):
        with tempfile.TemporaryDirectory() as tmp:
            save = _SaveSettings()
            monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db")
            monkeypatch.setattr(android_mods, "save_settings", save)
            monkeypatch.setattr(android_mods, "read_settings", lambda: dict(android_mods.OFF))
            path = Path(tmp) / "skip_startup.conf"
            assert 'name="skipStartup">' in render()
            form = _AsyncForm({"skipStartup": "on"})
            request = SimpleNamespace(form=form)
            response = asyncio.run(android_mods.save(request))
            message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
            assert "next launch" in message
            assert path.read_text() == "enabled=on\n"
            assert save.calls[-1] == android_mods.OFF
            html = render({"hardEnemies": 2}, startup=android_mods.read_switches(path))
            assert 'name="skipStartup" checked' in html
            assert "Earned on every quest clear." in html
            form.values = {"name": "original"}
            asyncio.run(android_mods.preset(request))
            assert path.exists()
            form.values = {}
            save.fail = True
            asyncio.run(android_mods.save(request))
            assert path.exists()
            save.fail = False
            asyncio.run(android_mods.save(request))
            assert not path.exists()

    def test_startup_and_interface_switches_save_independently(self, render, monkeypatch):
        with tempfile.TemporaryDirectory() as tmp:
            save = _SaveSettings()
            monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db")
            monkeypatch.setattr(android_mods, "save_settings", save)
            monkeypatch.setattr(android_mods, "read_settings", lambda: dict(android_mods.OFF))
            path = Path(tmp) / "skip_startup.conf"
            form = _AsyncForm({})
            request = SimpleNamespace(form=form)
            names = {
                "skipStartup": "enabled",
                "skipMamaNews": "skip_news",
                "hideRewardCounts": "hide_reward_counts",
                "hideRoulette": "hide_roulette",
                "hideSaleNotifications": "hide_sale_notifications",
                "unlockAllStories": "unlock_all_stories",
            }
            for selected in [set(names), *({name} for name in names), set()]:
                form.values = dict.fromkeys(selected, "on")
                asyncio.run(android_mods.save(request))
                assert save.calls[-1] == android_mods.OFF
                switches = android_mods.read_switches(path)
                assert switches == {names[name] for name in selected}
                html = render(startup=switches)
                for name in names:
                    checked = " checked" if name in selected else ""
                    assert f'name="{name}"{checked}>' in html
                assert 'data-group="interface" open data-comfort' not in html
                assert 'data-group="quests" open data-comfort' in html
            assert not path.exists()

    def test_battle_mods_share_the_hud_file_and_keep_choices_while_disabled(self, render, monkeypatch, tmp_path):
        save = _SaveSettings()
        monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", tmp_path / "game.db")
        monkeypatch.setattr(android_mods, "save_settings", save)
        monkeypatch.setattr(android_mods, "read_settings", lambda: dict(android_mods.OFF))
        path = tmp_path / "battle_mods.conf"
        html = render()
        assert 'name="battleMods" checked' in html
        assert 'name="realTimeBattles"' not in html
        for name, label in (("noDeath", "No Death"), ("oneHit", "One Hit"), ("zeroCooldown", "Zero Cooldown")):
            assert f'name="{name}">' in html
            assert f"<strong>{label}</strong>" in html

        form = _AsyncForm({"battleOriginal": "", "battleMods": "on", "noDeath": "on", "zeroCooldown": "on"})
        request = SimpleNamespace(form=form)
        response = asyncio.run(android_mods.save(request))
        message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
        assert "next battle" in message
        assert save.calls[-1] == android_mods.OFF
        assert android_mods.read_switches(path) == {"no_death", "zero_cooldown"}
        form.values = {"battleOriginal": "no_death,zero_cooldown"}
        asyncio.run(android_mods.save(request))
        html = render(battle_mods=android_mods.read_switches(path))
        assert 'name="battleMods">' in html
        assert 'name="noDeath" checked' in html and 'name="zeroCooldown" checked' in html
        assert 'name="battleOriginal" value="disabled,no_death,zero_cooldown"' in html
        form.values = {"name": "original"}
        asyncio.run(android_mods.preset(request))
        assert android_mods.read_switches(path) == {"disabled", "no_death", "zero_cooldown"}
        form.values = {"battleOriginal": "disabled,no_death,zero_cooldown", "battleMods": "on", "oneHit": "on"}
        asyncio.run(android_mods.save(request))
        assert android_mods.read_switches(path) == {"one_hit"}

    @pytest.mark.parametrize("costume", [None, 24003])
    def test_battle_settings_do_not_count_as_story_overrides(self, render, page_factory, costume):
        # battleOriginal is a hidden form field too. Only actual cast choices open the roster.
        settings = {"storyCharacters": {"10113": costume}} if costume else {}
        html = render(settings, visual=True, real_time_controls=[], battle_mods={"disabled", "no_death"})
        page = page_factory(viewport={"width": 1280, "height": 720})
        static = ROOT / "overlays/python/web/static"

        def answer(route):
            path = urlparse(route.request.url).path
            if path == "/mods":
                route.fulfill(body=html, content_type="text/html")
            elif path.startswith("/static/"):
                route.fulfill(path=static / path.removeprefix("/static/"))
            else:
                route.fulfill(status=404)

        page.route("**/*", answer)
        page.goto("http://bunker.test/mods")
        roster = page.locator(".md-story-open")
        roster.wait_for(timeout=5000)
        assert roster.get_attribute("aria-expanded") == ("true" if costume else "false")
        assert roster.inner_text().strip() == ("Story overrides · 1" if costume else "Original")

    def test_battle_mods_save_merges_only_edits_since_the_page_opened(self, monkeypatch, tmp_path):
        monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", tmp_path / "game.db")
        path = tmp_path / "battle_mods.conf"
        path.write_text("no_death=on\none_hit=on\nzero_cooldown=off\n")
        # One Hit was turned on in the HUD after Pod Programs opened.
        form = {"battleOriginal": "no_death", "battleMods": "on", "noDeath": "on"}
        assert not android_mods.save_battle_mods({})
        assert not android_mods.save_battle_mods(form)
        assert android_mods.save_battle_mods({**form, "zeroCooldown": "on"})
        assert android_mods.read_switches(path) == {"no_death", "one_hit", "zero_cooldown"}

    def test_real_time_follows_host_support_and_is_not_part_of_a_preset(self, render, monkeypatch):
        with tempfile.TemporaryDirectory() as tmp:
            save = _SaveSettings()
            monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db")
            monkeypatch.setattr(android_mods, "save_settings", save)
            monkeypatch.setattr(android_mods, "read_settings", lambda: dict(android_mods.OFF))
            path = Path(tmp) / "real_time_battles.conf"
            assert not path.exists()
            assert 'name="realTimeBattles"' not in render()
            for mode in ("touch", "desktop"):
                state = SimpleNamespace(real_time_battles=mode, desktop_pods=mode == "desktop")
                form = _AsyncForm({"realTimeBattles": "on"})
                request = SimpleNamespace(app=SimpleNamespace(state=state), form=form)
                controls = android_mods.real_time_controls(request)
                assert controls == mode
                html = render(real_time_controls=controls)
                assert 'name="realTimeBattles">' in html
                assert ("Drag on the left" if mode == "touch" else "WASD") in html
                response = asyncio.run(android_mods.save(request))
                message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
                assert "next wave" in message
                assert "next launch" not in message
                assert save.calls[-1] == android_mods.OFF
                assert path.read_text() == "enabled=on\n"
                form.values = {"name": "original"}
                asyncio.run(android_mods.preset(request))
                assert android_mods.read_switch(path)
                # An older desktop player may run the same Android pages.
                form.values = {}
                state.desktop_pods = mode != "desktop"
                asyncio.run(android_mods.save(request))
                assert android_mods.read_switch(path)
                state.desktop_pods = mode == "desktop"
                asyncio.run(android_mods.save(request))
                assert not path.exists()

    def test_story_buttons_are_chosen_where_the_game_has_them(self, render, monkeypatch, tmp_path):
        save = _SaveSettings()
        monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", tmp_path / "game.db")
        monkeypatch.setattr(android_mods, "save_settings", save)
        monkeypatch.setattr(android_mods, "read_settings", lambda: dict(android_mods.OFF))
        path = tmp_path / "story_buttons.conf"
        names = {"showPauseButton": "show_pause", "hideLogButton": "hide_log"}
        assert not any(name in render() for name in names)
        form = _AsyncForm({})
        desktop = SimpleNamespace(form=form, app=SimpleNamespace(state=SimpleNamespace(story_buttons=True)))
        other = SimpleNamespace(form=form, app=SimpleNamespace(state=SimpleNamespace()))

        async def saves():
            for selected in (set(names), *({name} for name in names), set()):
                form.values = dict.fromkeys(selected, "on")
                response = await android_mods.save(desktop)
                assert "next launch" not in parse_qs(urlparse(response.headers["location"]).query)["message"][0]
                chosen = android_mods.read_switches(path)
                assert chosen == {names[name] for name in selected}
                html = render(story_buttons_offered=True, story_buttons=chosen)
                interface = html[html.index('data-group="interface"') :]
                for name in names:
                    assert f'name="{name}"{" checked" if name in selected else ""}>' in interface
            assert not path.exists()
            path.write_text("hide_log=on\n")
            await android_mods.save(other)  # a page without these entries leaves the choices alone
            assert path.read_text() == "hide_log=on\n"

        # Only the computers have a pause key to speak of.
        assert "pause key" in render(story_buttons_offered=True, story_pause_key=True)
        assert "pause key" not in render(story_buttons_offered=True)
        # A loop of its own: a browser test that ran before in this process may still hold this thread's.
        with ThreadPoolExecutor(1) as pool:
            pool.submit(asyncio.run, saves()).result()

    def test_free_camera_is_offered_only_where_the_game_has_it(self):
        assert not android_mods.free_camera_offered(SimpleNamespace())
        assert not android_mods.free_camera_offered(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())))
        assert android_mods.free_camera_offered(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(free_camera=True))))

    def test_saving_keeps_pod_programs_answering(self, monkeypatch):
        # A challenge change rewrites the game data for seconds: that runs
        # off the event loop, so other pages keep loading meanwhile.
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

        with tempfile.TemporaryDirectory() as tmp:
            monkeypatch.setattr(android_mods.config, "GAME_DB_PATH", Path(tmp) / "game.db")
            monkeypatch.setattr(android_mods, "save_settings", save_settings)
            monkeypatch.setattr(android_mods, "read_settings", lambda: dict(android_mods.OFF))
            asyncio.run(android_mods.save(Request({})))
            asyncio.run(android_mods.preset(Request({"name": "original"})))
        assert ran == ["off it", "off it"]

    def test_reset_puts_the_story_characters_back_and_keeps_the_other_mods(self, monkeypatch):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mods.json"
            android_mods.write_settings(
                {"staminaFree": True, "rewardMultiplier": 3, "storyCharacter": 24003, "storyCharacters": {"10113": 24003, "10100": 24004}},
                path,
            )
            saved = []

            def save_settings(settings):  # as the page's: writes the file; the game data is not this test's business
                saved.append(settings)
                android_mods.write_settings(settings, path)
                return True

            with monkeypatch.context() as patch_reset:
                patch_reset.setattr(android_mods, "save_settings", save_settings)
                patch_reset.setattr(android_mods, "mods_path", lambda: path)
                patch_reset.setattr(android_runtime, "next_step", lambda: "NEXT")
                response = asyncio.run(android_mods.reset_story_characters())
            after = android_mods.read_settings(path)
            assert (after["storyCharacter"], after["storyCharacters"]) == (0, {})
            assert (after["staminaFree"], after["rewardMultiplier"]) == (True, 3)
            assert len(saved) == 1
            message = parse_qs(urlparse(response.headers["location"]).query)["message"][0]
            assert message == "Saved. The story is back to its own characters. NEXT"

    def test_changing_mods_leaves_the_game_running(self):
        # The server reads mods.json as each mod is used: nothing to restart.
        assert "/mods" in android_runtime.LIVE_SAFE
        assert "/mods/preset" in android_runtime.LIVE_SAFE
