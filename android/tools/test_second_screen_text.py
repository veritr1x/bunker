#!/usr/bin/env python3
"""The second screen's words: every key its Java, Python and templates use is in the English catalogue."""

import json
import re
from pathlib import Path

import pytest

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


class TestSecondScreenText:
    @pytest.mark.parametrize(
        "key",
        (
            "launcher.menu.second",
            "launcher.second.title",
            "launcher.second.auto",
            "launcher.second.on",
            "launcher.second.off",
            "launcher.second.about",
        ),
    )
    def test_the_launcher_option_has_its_words(self, key):
        assert key in used(), key

    def test_every_key_used_is_in_the_catalogue(self):
        assert sorted(key for key in used() if key not in CATALOGUE) == []
