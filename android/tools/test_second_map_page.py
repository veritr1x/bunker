#!/usr/bin/env python3
"""The second screen's Map tab (second_map.html): a page that draws what /second/map/state says and asks again
every two seconds. Needs the uv environment."""

import html
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import second_runtime
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]

ENGLISH = json.loads((ROOT / "translations/bunker/en.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="class")
def map_page():
    c = TestClient(second_runtime.create_app("token", "http://testserver"), follow_redirects=False)
    c.cookies.set("lunar_second", "token")
    response = c.get("/second/map")
    text = html.unescape(response.text)
    return SimpleNamespace(response=response, text=text)


class TestMapPage:
    def test_opens(self, map_page):
        assert map_page.response.status_code == 200
        assert re.search(r'href="/second/map"[^>]*class="on"', map_page.text)

    def test_has_the_chapter_picker_and_the_map(self, map_page):
        for element in ('id="map-chapter"', 'id="map-chapters"', 'id="map-view"', 'id="map-layer"', 'id="map-card"'):
            assert element in map_page.text

    def test_says_when_a_chapter_has_no_picture(self, map_page):
        assert ENGLISH["pods.second.map.no_picture"] in map_page.text
        assert ENGLISH["pods.second.map.no_map"] in map_page.text

    def test_every_key_has_its_words(self, map_page):
        assert "pods.second." not in map_page.text

    def test_only_reads(self, map_page):
        # Every request the page makes is a plain GET of the second screen's own addresses.
        fetches = re.findall(r"fetch\(([^)]*)\)", map_page.text)
        assert fetches
        for call in fetches:
            assert "method" not in call
            assert "body" not in call
        assert "XMLHttpRequest" not in map_page.text
        assert "sendBeacon" not in map_page.text
        assert "<form" not in map_page.text

    def test_asks_every_two_seconds_while_shown(self, map_page):
        assert "/second/map/state" in map_page.text
        assert re.search(r"setInterval\(\s*refresh\s*,\s*2000\s*\)", map_page.text)
        assert 'document.visibilityState !== "visible"' in map_page.text

    def test_redraws_only_on_a_new_version(self, map_page):
        assert re.search(r"if \(key === drawn\) return;", map_page.text)

    def test_zoom_is_between_the_whole_map_and_four_times(self, map_page):
        assert re.search(r"const MIN_ZOOM = 1, MAX_ZOOM = 4;", map_page.text)

    def test_draws_its_own_icons(self, map_page):
        # Icons are the page's own drawings, never pictures from the game's files.
        assert "<svg" in map_page.text
        assert re.findall(r'<img[^>]*src="[^"]', map_page.text) == []

    def test_remembers_a_chapter_picked_by_hand(self, map_page):
        assert "sessionStorage" in map_page.text
        assert '"second.map.chapter"' in map_page.text


class TestLivePin(TestMapPage):
    def test_asks_where_the_player_is_four_times_a_second_while_shown(self, map_page):
        assert '"/second/map/live?chapter="' in map_page.text
        assert re.search(r"setInterval\(\s*locate\s*,\s*250\s*\)", map_page.text)
        body = map_page.text.split("async function locate()", 1)[1].split("\n  }\n", 1)[0]
        assert 'document.visibilityState !== "visible"' in body
        assert "locating" in body  # one ask at a time

    def test_draws_the_player_with_an_icon_of_its_own(self, map_page):
        assert 'data-kind="you"' in map_page.text
        assert ENGLISH["pods.second.map.here"] in map_page.text

    def test_the_pin_takes_the_place_of_the_glow(self, map_page):
        # With a live place, the glow on the level's start point (all the save knows) is not shown as well.
        assert re.search(r"#map-layer\.live \.map-icon\.here\s*\{[^}]*display:\s*none", map_page.text)

    def test_can_follow_the_player_and_let_go(self, map_page):
        assert 'id="map-follow"' in map_page.text
        assert ENGLISH["pods.second.map.follow_me"] in map_page.text
        # A finger moving the map lets go; so does asking for the whole map.
        assert re.search(r'moved = touched = true;[^\n]*follow = "off"', map_page.text)
        assert re.search(r'getElementById\("map-whole"\)\.addEventListener\("click",[^\n]*follow = "off"', map_page.text)

    def test_the_follow_button_shows_only_with_a_place_to_follow(self, map_page):
        assert re.search(r'id="map-follow"[^>]*hidden', map_page.text)


class TestNoticesList(TestMapPage):
    def test_has_the_notices_button_and_list(self, map_page):
        assert 'id="map-notices"' in map_page.text
        assert 'id="map-notices-list"' in map_page.text
        assert ENGLISH["pods.second.map.notices"] in map_page.text
        assert ENGLISH["pods.second.map.notices_none"] in map_page.text

    def test_a_notice_opens_its_chapter(self, map_page):
        body = map_page.text.split("function notices()", 1)[1].split("\n  }\n", 1)[0]
        assert "store.setItem(PICKED, String(n.chapter))" in body

    def test_chapters_say_how_many_are_left(self, map_page):
        body = map_page.text.split("function chapters()", 1)[1].split("\n  }\n", 1)[0]
        assert "c.left" in body
        assert "{n} left".replace("{n}", "") in ENGLISH["pods.second.map.left"].replace("{n}", "")
        assert "WORDS.left" in body
