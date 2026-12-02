#!/usr/bin/env python3
"""The second screen's Map tab (second_map.html): a page that draws what /second/map/state says and asks again
every two seconds. Needs the Android Python requirements."""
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


def page():
    from fastapi.testclient import TestClient
    c = TestClient(second_runtime.create_app("token", "http://testserver"), follow_redirects=False)
    c.cookies.set("lunar_second", "token")
    return c.get("/second/map")


class MapPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.response = page()
        cls.text = html.unescape(cls.response.text)

    def test_opens(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertRegex(self.text, r'href="/second/map"[^>]*class="on"')

    def test_has_the_chapter_picker_and_the_map(self):
        for element in ('id="map-chapter"', 'id="map-chapters"', 'id="map-view"', 'id="map-layer"', 'id="map-card"'):
            self.assertIn(element, self.text)

    def test_says_when_a_chapter_has_no_picture(self):
        self.assertIn(ENGLISH["pods.second.map.no_picture"], self.text)
        self.assertIn(ENGLISH["pods.second.map.no_map"], self.text)

    def test_every_key_has_its_words(self):
        self.assertNotIn("pods.second.", self.text)

    def test_only_reads(self):
        # Every request the page makes is a plain GET of the second screen's own addresses.
        fetches = re.findall(r"fetch\(([^)]*)\)", self.text)
        self.assertTrue(fetches)
        for call in fetches:
            self.assertNotIn("method", call)
            self.assertNotIn("body", call)
        self.assertNotIn("XMLHttpRequest", self.text)
        self.assertNotIn("sendBeacon", self.text)
        self.assertNotIn("<form", self.text)

    def test_asks_every_two_seconds_while_shown(self):
        self.assertIn("/second/map/state", self.text)
        self.assertRegex(self.text, r"setInterval\(\s*refresh\s*,\s*2000\s*\)")
        self.assertIn('document.visibilityState !== "visible"', self.text)

    def test_redraws_only_on_a_new_version(self):
        self.assertRegex(self.text, r"if \(key === drawn\) return;")

    def test_zoom_is_between_the_whole_map_and_four_times(self):
        self.assertRegex(self.text, r"const MIN_ZOOM = 1, MAX_ZOOM = 4;")

    def test_draws_its_own_icons(self):
        # Icons are the page's own drawings, never pictures from the game's files.
        self.assertIn("<svg", self.text)
        self.assertEqual(re.findall(r'<img[^>]*src="[^"]', self.text), [])

    def test_remembers_a_chapter_picked_by_hand(self):
        self.assertIn('sessionStorage', self.text)
        self.assertIn('"second.map.chapter"', self.text)


if __name__ == "__main__":
    unittest.main()
