#!/usr/bin/env python3
"""The second screen's Battle tab (second_battle.html): a page that draws what /second/battle/state says and asks
again twice a second. Needs the Android Python requirements."""
import html
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
import second_runtime  # noqa: E402

ENGLISH = json.loads((ROOT / "translations/bunker/en.json").read_text(encoding="utf-8"))


def client():
    from fastapi.testclient import TestClient
    c = TestClient(second_runtime.create_app("token", "http://testserver"), follow_redirects=False)
    c.cookies.set("lunar_second", "token")
    return c


class BattlePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.response = client().get("/second/battle")
        cls.text = html.unescape(cls.response.text)
        cls.script = cls.text[cls.text.index("const TEXT"):]

    def test_opens(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertRegex(self.text, r'id="second-battle-tab" class="on ')

    def test_says_when_no_fight_is_on(self):
        # Shown as the page comes, before the first answer and whenever there is neither a card nor live values.
        self.assertRegex(self.text, r'<p[^>]*id="battle-none"[^>]*>\s*' + re.escape(ENGLISH["pods.second.battle.none"]))
        self.assertRegex(self.script, r'none\.hidden = Boolean\(state\.card \|\| state\.live\);')

    def test_the_live_part_and_the_card_start_hidden(self):
        self.assertRegex(self.text, r'<section[^>]*id="battle-live"[^>]*hidden')
        self.assertRegex(self.text, r'<section[^>]*id="battle-card"[^>]*hidden')

    def test_every_key_has_its_words(self):
        self.assertNotIn("pods.second.", self.text)
        self.assertNotIn("common.", self.text)

    def test_only_reads(self):
        fetches = re.findall(r"fetch\(([^)]*)\)", self.text)
        self.assertTrue(fetches)
        for call in fetches:
            self.assertNotIn("method", call)
            self.assertNotIn("body", call)
        self.assertNotIn("XMLHttpRequest", self.text)
        self.assertNotIn("sendBeacon", self.text)
        self.assertNotIn("<form", self.text)

    def test_asks_twice_a_second_while_shown(self):
        self.assertIn("/second/battle/state", self.script)
        self.assertRegex(self.script, r"setInterval\(\s*refresh\s*,\s*500\s*\)")
        self.assertIn('document.visibilityState !== "visible"', self.script)

    def test_one_question_at_a_time(self):
        # A slow answer does not pile questions up behind it.
        self.assertRegex(self.script, r"if \(asking\) return;")

    def test_the_live_part_goes_at_once_when_the_values_stop(self):
        # No live values in an answer: the bars are taken away in that same turn, never left showing old numbers.
        self.assertRegex(self.script, r"if \(!state\.live\) \{\s*live\.hidden = true;\s*live\.replaceChildren\(\);")

    def test_a_failed_question_takes_the_live_part_away_too(self):
        self.assertRegex(self.script, r"catch \(error\) \{\s*show\(\{live: null, card: shown, version: drawn\}\);")

    def test_the_card_is_drawn_again_only_on_a_new_version(self):
        self.assertRegex(self.script, r"if \(state\.version !== drawn\)")

    def test_hp_bars_carry_their_numbers(self):
        self.assertRegex(self.script, r'TEXT\.hp\.replace\("\{hp\}", number\.format\(one\.hp\)\)\.replace\("\{max\}", number\.format\(one\.max\)\)')

    def test_cooldown_bars_fill_until_ready(self):
        # The game's cooldown counts up to its max.
        self.assertRegex(self.script, r"Math\.min\(1, skill\.cool / skill\.max\)")
        self.assertIn("skill.cool >= skill.max", self.script)

    def test_live_values_without_a_card_still_have_a_title(self):
        # A fight the save cannot place yet (the values come before the save says so): "Battle", not an empty line.
        self.assertRegex(self.script, r'name\.textContent = about \? about\.name \|\| TEXT\.kind\[about\.kind\] \|\| TEXT\.kind\.other : TEXT\.kind\.other;')

    def test_the_card_stays_through_the_result_screen(self):
        # The save says the quest is over before the result screen is left: while the game's values keep coming,
        # the card drawn last stays.
        self.assertRegex(self.script, r'if \(state\.live && !state\.card && shown\) state = \{live: state\.live, card: shown, version: drawn\};')

    def test_wave_n_of_m(self):
        self.assertEqual(ENGLISH["pods.second.battle.wave"], "Wave {n} of {m}")
        self.assertRegex(self.script, r'TEXT\.wave\.replace\("\{n\}", number\.format\(values\.wave\)\)\.replace\("\{m\}", number\.format\(values\.waves\)\)')

    def test_text_from_the_game_is_never_markup(self):
        # Names come from the game's files and the save: set as text, never as HTML.
        self.assertNotIn("innerHTML", self.text)
        self.assertNotIn("insertAdjacentHTML", self.text)
        self.assertNotIn("document.write", self.text)

    def test_deck_pictures_are_the_deck_builders(self):
        self.assertRegex(self.script, r"img\.src = character\.portrait;")
        self.assertRegex(self.script, r"img\.src = piece\.icon;")
        # A picture the game files do not have leaves its place empty, not a broken-picture mark.
        self.assertIn('addEventListener("error"', self.script)


class DeckPictures(unittest.TestCase):
    """The card's pictures are the Deck Builder's two picture routes; nothing else of the Deck Builder is served."""

    def test_the_two_picture_routes_are_served(self):
        app = second_runtime.create_app("token", "http://testserver")
        paths = {route.path: route.methods for route in app.routes if route.path.startswith("/decks")}
        self.assertEqual(paths, {"/decks/portrait/{costume_id}.png": {"GET"}, "/decks/icon/{kind}/{piece_id}.png": {"GET"}})

    def test_they_are_the_deck_builders_own(self):
        import android_deckbuilder
        app = second_runtime.create_app("token", "http://testserver")
        served = {route.path: route.endpoint for route in app.routes if route.path.startswith("/decks")}
        self.assertIs(served["/decks/portrait/{costume_id}.png"], android_deckbuilder.portrait)
        self.assertIs(served["/decks/icon/{kind}/{piece_id}.png"], android_deckbuilder.icon)

    def test_they_need_the_cookie(self):
        c = client()
        c.cookies.clear()
        self.assertEqual(c.get("/decks/portrait/1.png").status_code, 403)

    def test_a_picture_that_is_not_there(self):
        self.assertEqual(client().get("/decks/icon/nothing/1.png").status_code, 404)

    def test_the_card_points_at_them(self):
        import second_battle
        source = Path(second_battle.__file__).read_text()
        self.assertIn('f"/decks/portrait/{character.costume.id}.png"', source)
        self.assertIn('f"/decks/icon/{kind}/{piece.id}.png"', source)


if __name__ == "__main__":
    unittest.main()
