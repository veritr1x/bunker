#!/usr/bin/env python3
"""The second screen's words: every key its Java, Python and templates use is in the English catalogue."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"
PYTHON = ROOT / "android/app/src/main/python"
WEB = ROOT / "overlays/python/web"
CATALOGUE = json.loads((ROOT / "translations/bunker/en.json").read_text(encoding="utf-8"))
KEY = re.compile(r'"((?:launcher|pods)\.second\.[a-z0-9_.]+|launcher\.menu\.second)"')


def used():
    files = list(JAVA.glob("*.java")) + list(PYTHON.glob("second_*.py")) + list(WEB.rglob("second*"))
    keys = set()
    for path in files:
        if path.is_file():
            keys |= set(KEY.findall(path.read_text(encoding="utf-8")))
    return keys


class SecondScreenText(unittest.TestCase):
    def test_the_launcher_option_has_its_words(self):
        for key in ("launcher.menu.second", "launcher.second.title", "launcher.second.auto", "launcher.second.on",
                    "launcher.second.off", "launcher.second.about"):
            self.assertIn(key, used(), key)

    def test_every_key_used_is_in_the_catalogue(self):
        self.assertEqual(sorted(key for key in used() if key not in CATALOGUE), [])


if __name__ == "__main__":
    unittest.main()
