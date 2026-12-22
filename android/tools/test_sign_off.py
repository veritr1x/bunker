#!/usr/bin/env python3
"""The NieR sign-off, in light and dark themes alike: the Bunker's main page (the launchers) closes with
END OF TRANSMISSION // GLORY TO MANKIND; the programs (Pod Programs, the Archive) with
OPERATOR LINK // STANDING BY. The web builder closes as the main page."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPERATOR, END = "OPERATOR LINK // STANDING BY", "END OF TRANSMISSION // GLORY TO MANKIND"


class TestSignOff:
    def test_launchers_close_the_transmission(self):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/Look.java").read_text(encoding="utf-8")
        ios = (ROOT / "ios/launcher/LunarLauncher.m").read_text(encoding="utf-8")
        for name, text in (("Look.java", java), ("LunarLauncher.m", ios)):
            assert END in text, name
            assert OPERATOR not in text, name

    def test_programs_keep_the_operator_link(self):
        for path in ("overlays/python/web/templates/base.html", "android/app/src/main/python/archive/templates/base.html"):
            text = (ROOT / path).read_text(encoding="utf-8")
            footer = re.search(r"<footer>.*?</footer>", text, re.S).group(0).upper()
            assert OPERATOR in footer, path
            assert END not in footer, path
            assert "sign-dark" not in text, path
            assert "sign-light" not in text, path
        css = (ROOT / "overlays/python/web/static/css/automata.css").read_text(encoding="utf-8")
        assert "sign-dark" not in css

    def test_the_web_builder_closes_the_transmission(self):
        text = (ROOT / "web/index.html").read_text(encoding="utf-8").upper()
        assert END in text
        assert OPERATOR not in text
