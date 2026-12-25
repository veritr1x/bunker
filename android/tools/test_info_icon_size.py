"""The "i" that opens an explanation looks the same everywhere.

It is an 18px circle with a thin border and a bold italic serif "i", with a 44px tap area around it (Pod Programs, the Archive, the Android and iOS launchers).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POD = (ROOT / "overlays/python/web/templates/base.html").read_text(encoding="utf-8")
POD_CSS = (ROOT / "overlays/python/web/static/css/automata.css").read_text(encoding="utf-8")
ARCHIVE = (ROOT / "android/app/src/main/python/archive/static/archive.css").read_text(encoding="utf-8")
LOOK = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/Look.java").read_text(encoding="utf-8")
IOS = (ROOT / "ios/launcher/LunarLauncher.m").read_text(encoding="utf-8")


def rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r" \{([^}]*)\}", css)
    assert match is not None, selector
    return match.group(1)


class TestInfoIconSize:
    def test_web_pages_draw_the_same_18px_circle(self):
        for css in (POD, ARCHIVE):
            summary = rule(css, "details.info > summary")
            for part in ("width: 18px", "height: 18px", "border: 1px solid"):
                assert part in summary
            assert "inset: -13px" in rule(css, "details.info > summary::before")  # 44px to tap

    def test_no_other_size_for_the_icon(self):
        assert "#bunker-live details.info > summary" not in POD
        assert "intro-info" not in POD_CSS  # the old scripted button is gone

    def test_android_draws_the_same_circle(self):
        assert "INFO_DP=18" in LOOK
        assert "Typeface.create(Typeface.SERIF,Typeface.BOLD_ITALIC)" in LOOK

    def test_ios_draws_the_same_circle(self):
        assert "UIButtonTypeInfoLight" not in IOS
        assert "kInfoSize = 18" in IOS
        assert 'fontWithName:@"Georgia-BoldItalic" size:12' in IOS
