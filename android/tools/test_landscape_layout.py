"""Pod Programs on a phone on its side: the pieces each part needs.

The layout itself is checked on a device.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"
QUERY = "(orientation: landscape) and (max-height: 599px) and (min-width: 560px)"

# Each page and what it puts beside its content (data-side), and whether it lists sections (data-toc).
PAGES = {
    "patcher.html": True,
    "users.html": False,
    "backup.html": False,
    "display.html": True,
    "gacha.html": True,
    "mods.html": True,
    "gift.html": False,
    "deck_builder.html": False,
    "user_items.html": False,
    "user_costumes.html": True,
    "user_weapons.html": True,
    "upgrade_manager.html": True,
    "memoir_editor.html": True,
    "mission_editor.html": False,
}


def read(p):
    return (WEB / p).read_text(encoding="utf-8")


class TestBase:
    def test_tab_column_has_title_and_close(self):
        html = read("templates/base.html")
        nav = html[html.index('<nav class="primary">') : html.index("</nav>")]
        assert 'class="shell-head"' in nav
        assert 'href="/bunker/close"' in nav

    def test_page_can_draw_under_the_notch(self):
        assert "viewport-fit=cover" in read("templates/base.html")

    def test_live_notice_has_a_short_form(self):
        html = read("templates/base.html")
        assert 'class="live-short"' in html
        assert 'class="live-long"' in html

    def test_split_script_runs_right_after_main(self):
        html = read("templates/base.html")
        after = html[html.index("</main>") + len("</main>") :]
        assert after.lstrip().startswith("<script>"), "the split script must run before the first paint"
        script = after[: after.index("</script>")]
        for part in ("data-side", "data-toc", QUERY, "bunkerHoleChanged", "BunkerShell", "bunkerCutout"):
            assert part in script


class TestCss:
    def test_one_query_for_a_phone_on_its_side(self):
        css = read("static/css/automata.css")
        assert "@media " + QUERY in css
        assert "max-height: 540px" not in css
        for rule in (".page-split", ".page-side", ".page-main", ".shell-head", ".page-toc", ".by-hole", "@container"):
            assert rule in css


class TestPages:
    def test_weapon_result_stays_with_the_controls(self):
        html = read("templates/user_weapons.html")
        assert re.search(r'<div id="ajax-banner"[^>]* data-side[ >]', html)
        assert "bannerEl.scrollIntoView" in html

    @pytest.mark.parametrize(("page", "toc"), list(PAGES.items()), ids=[page.removesuffix(".html") for page in PAGES])
    def test_each_page_marks_its_side_column(self, page, toc):
        html = read("templates/" + page)
        assert re.search(r"\sdata-side[\s=>]", html)
        assert toc == bool(re.search(r"\sdata-toc[\s=>]", html))


class TestHoleOverlap:
    def test_only_tabs_whose_text_is_beside_the_hole_step_aside(self):
        # A tab's padding reaching a few pixels into the hole's band moved it (Language, under the hole).
        pages = [ROOT / "overlays/python/web/templates/base.html", ROOT / "android/app/src/main/python/archive/templates/base.html"]
        for page in pages:
            script = page.read_text(encoding="utf-8")
            assert "const pad = parseFloat(getComputedStyle(a).paddingTop) || 0;" in script, page
            assert "b.bottom - pad > cut.top && b.top + pad < cut.bottom" in script, page


class TestApps:
    def test_android_hides_its_bar_and_gives_the_hole(self):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/ToolsActivity.java").read_text(encoding="utf-8")
        for part in (
            "/bunker/close",
            "LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES",
            "BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE",
            "Look.bindShell(web,()->cutout,",
            "Look.cutout(insets",
            "bunkerHoleChanged",
        ):
            assert part in java
        # The hole's JSON is shared with the Archive (test_archive_landscape.py).
        look = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/Look.java").read_text(encoding="utf-8")
        assert "getBoundingRects" in look
        # The tabs hug the hole itself (its shape, Android 12+), not the wider band around it.
        assert "getCutoutPath()" in look

    def test_ios_hides_its_bar_and_gives_the_hole(self):
        m = (ROOT / "ios/launcher/LunarTools.m").read_text(encoding="utf-8")
        for part in ("/bunker/close", "prefersStatusBarHidden", "prefersHomeIndicatorAutoHidden", "bunkerCutout", "bunkerHoleChanged"):
            assert part in m
