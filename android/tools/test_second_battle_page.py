#!/usr/bin/env python3
"""The second screen's Battle tab (second_battle.html): a page that draws what /second/battle/state says and asks
again twice a second. Needs the uv environment."""

import html
import json
import re
from pathlib import Path
from types import SimpleNamespace

import android_deckbuilder
import pytest
import second_battle
import second_runtime
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]

ENGLISH = json.loads((ROOT / "translations/bunker/en.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="class")
def client():
    def make_client():
        c = TestClient(second_runtime.create_app("token", "http://testserver"), follow_redirects=False)
        c.cookies.set("lunar_second", "token")
        return c

    return make_client


@pytest.fixture(scope="class")
def battle_page(client):
    response = client().get("/second/battle")
    text = html.unescape(response.text)
    script = text[text.index("const TEXT") :]
    return SimpleNamespace(response=response, text=text, script=script)


class TestBattlePage:
    def test_opens(self, battle_page):
        assert battle_page.response.status_code == 200
        assert re.search(r'id="second-battle-tab" class="on ', battle_page.text)

    def test_says_when_no_fight_is_on(self, battle_page):
        # Shown as the page comes, before the first answer and whenever there is neither a card nor live values.
        assert re.search(r'<p[^>]*id="battle-none"[^>]*>\s*' + re.escape(ENGLISH["pods.second.battle.none"]), battle_page.text)
        assert re.search(r"none\.hidden = Boolean\(state\.card \|\| state\.live\);", battle_page.script)

    def test_the_live_part_and_the_card_start_hidden(self, battle_page):
        assert re.search(r'<section[^>]*id="battle-live"[^>]*hidden', battle_page.text)
        assert re.search(r'<section[^>]*id="battle-card"[^>]*hidden', battle_page.text)

    def test_every_key_has_its_words(self, battle_page):
        assert "pods.second." not in battle_page.text
        assert "common." not in battle_page.text

    def test_only_reads(self, battle_page):
        fetches = re.findall(r"fetch\(([^)]*)\)", battle_page.text)
        assert fetches
        for call in fetches:
            assert "method" not in call
            assert "body" not in call
        assert "XMLHttpRequest" not in battle_page.text
        assert "sendBeacon" not in battle_page.text
        assert "<form" not in battle_page.text

    def test_asks_twice_a_second_while_shown(self, battle_page):
        assert "/second/battle/state" in battle_page.script
        assert re.search(r"setInterval\(\s*refresh\s*,\s*500\s*\)", battle_page.script)
        assert 'document.visibilityState !== "visible"' in battle_page.script

    def test_one_question_at_a_time(self, battle_page):
        # A slow answer does not pile questions up behind it.
        assert re.search(r"if \(asking\) return;", battle_page.script)

    def test_the_live_part_goes_at_once_when_the_values_stop(self, battle_page):
        # No live values in an answer: the bars are taken away in that same turn, never left showing old numbers.
        assert re.search(r"if \(!state\.live\) \{\s*live\.hidden = true;\s*live\.replaceChildren\(\);", battle_page.script)

    def test_a_failed_question_takes_the_live_part_away_too(self, battle_page):
        assert re.search(r"catch \(error\) \{\s*show\(\{live: null, card: shown, version: drawn\}\);", battle_page.script)

    def test_the_card_is_drawn_again_only_on_a_new_version(self, battle_page):
        assert re.search(r"if \(state\.version !== drawn\)", battle_page.script)

    def test_hp_bars_carry_their_numbers(self, battle_page):
        assert re.search(
            r'TEXT\.hp\.replace\("\{hp\}", number\.format\(one\.hp\)\)\.replace\("\{max\}", number\.format\(one\.max\)\)',
            battle_page.script,
        )

    def test_cooldown_bars_fill_until_ready(self, battle_page):
        # The game's cooldown counts up to its max.
        assert re.search(r"Math\.min\(1, skill\.cool / skill\.max\)", battle_page.script)
        assert "skill.cool >= skill.max" in battle_page.script

    def test_live_values_without_a_card_still_have_a_title(self, battle_page):
        # A fight the save cannot place yet (the values come before the save says so): "Battle", not an empty line.
        assert re.search(
            r"name\.textContent = about \? about\.name \|\| TEXT\.kind\[about\.kind\] \|\| TEXT\.kind\.other : TEXT\.kind\.other;",
            battle_page.script,
        )

    def test_the_card_stays_through_the_result_screen(self, battle_page):
        # The save says the quest is over before the result screen is left: while the game's values keep coming,
        # the card drawn last stays.
        assert re.search(
            r"if \(state\.live && !state\.card && shown\) state = \{live: state\.live, card: shown, version: drawn\};", battle_page.script
        )

    def test_wave_n_of_m(self, battle_page):
        assert ENGLISH["pods.second.battle.wave"] == "Wave {n} of {m}"
        assert re.search(
            r'TEXT\.wave\.replace\("\{n\}", number\.format\(values\.wave\)\)\.replace\("\{m\}", number\.format\(values\.waves\)\)',
            battle_page.script,
        )

    def test_text_from_the_game_is_never_markup(self, battle_page):
        # Names come from the game's files and the save: set as text, never as HTML.
        assert "innerHTML" not in battle_page.text
        assert "insertAdjacentHTML" not in battle_page.text
        assert "document.write" not in battle_page.text

    def test_deck_pictures_are_the_deck_builders(self, battle_page):
        assert re.search(r"img\.src = character\.portrait;", battle_page.script)
        assert re.search(r"img\.src = piece\.icon;", battle_page.script)
        # A picture the game files do not have leaves its place empty, not a broken-picture mark.
        assert 'addEventListener("error"' in battle_page.script


class TestDeckPictures:
    """The card's pictures are the Deck Builder's two picture routes; nothing else of the Deck Builder is served."""

    def test_the_two_picture_routes_are_served(self):
        app = second_runtime.create_app("token", "http://testserver")
        paths = {route.path: route.methods for route in app.routes if route.path.startswith("/decks")}
        assert paths == {"/decks/portrait/{costume_id}.png": {"GET"}, "/decks/icon/{kind}/{piece_id}.png": {"GET"}}

    def test_they_are_the_deck_builders_own(self):
        app = second_runtime.create_app("token", "http://testserver")
        served = {route.path: route.endpoint for route in app.routes if route.path.startswith("/decks")}
        assert served["/decks/portrait/{costume_id}.png"] is android_deckbuilder.portrait
        assert served["/decks/icon/{kind}/{piece_id}.png"] is android_deckbuilder.icon

    def test_they_need_the_cookie(self, client):
        c = client()
        c.cookies.clear()
        assert c.get("/decks/portrait/1.png").status_code == 403

    def test_a_picture_that_is_not_there(self, client):
        assert client().get("/decks/icon/nothing/1.png").status_code == 404

    def test_the_card_points_at_them(self):
        source = Path(second_battle.__file__).read_text()
        assert 'f"/decks/portrait/{character.costume.id}.png"' in source
        assert 'f"/decks/icon/{kind}/{piece.id}.png"' in source
