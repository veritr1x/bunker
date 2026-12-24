"""The Archive on a phone on its side, as Pod Programs (test_landscape_layout.py).

The Android app drops its bar and draws under the camera hole; the page's tab column carries the title and Close and steps around the hole. The layout itself is checked on a device.
"""

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "android/app/src/main/python/archive"
JAVA = ROOT / "android/app/src/main/java/org/veritr1x/bunker"
QUERY = "(orientation: landscape) and (max-height: 599px) and (min-width: 560px)"


@pytest.fixture(scope="module")
def base_html():
    return (ARCHIVE / "templates/base.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def landscape_assets():
    template = Environment(loader=FileSystemLoader(ARCHIVE / "templates"), autoescape=True).get_template("base.html")
    html = template.render(
        text_language=lambda: "en",
        t=lambda key: key,
        asset=lambda _: "/archive.css",
        pod_css="/automata.css",
        sections=[("home", "Home", "/")],
    )
    styles = {
        "/archive.css": (ARCHIVE / "static/archive.css").read_text(encoding="utf-8"),
        "/automata.css": (ROOT / "overlays/python/web/static/css/automata.css").read_text(encoding="utf-8"),
    }
    return html, styles


class TestPage:
    def test_tab_column_has_title_and_close(self, base_html):
        nav = base_html[base_html.index('<nav class="primary">') : base_html.index("</nav>")]
        assert 'class="shell-head"' in nav
        assert 'href="/bunker/close"' in nav

    def test_page_can_draw_under_the_hole(self, base_html):
        assert "viewport-fit=cover" in base_html

    def test_hole_script_follows_the_tabs(self, base_html):
        after = base_html[base_html.index("</nav>") + len("</nav>") :]
        assert after.lstrip().startswith("<script>")
        script = after[: after.index("</script>")]
        for part in (QUERY, "BunkerShell", "bunkerHoleChanged", "--hole-depth", "--hole-right", "by-hole", "bunker-shell"):
            assert part in script

    @pytest.mark.parametrize(
        ("host", "bridge"),
        [
            pytest.param("desktop", "window.chrome = {webview: {}}", id="desktop"),
            pytest.param("android", "window.BunkerShell = {cutout: () => 'null'}", id="android"),
            pytest.param("ios", "", id="ios"),
        ],
    )
    @pytest.mark.parametrize(
        ("width", "height"),
        [
            pytest.param(440, 700, id="440x700"),
            pytest.param(559, 320, id="559x320"),
            pytest.param(560, 320, id="560x320"),
            pytest.param(820, 599, id="820x599"),
            pytest.param(820, 600, id="820x600"),
            pytest.param(1440, 850, id="1440x850"),
        ],
    )
    def test_close_across_window_sizes(self, page_factory, landscape_assets, host, bridge, width, height):
        html, styles = landscape_assets
        page = page_factory()
        page.add_init_script(bridge)

        def respond(route):
            path = route.request.url.removeprefix("http://archive.test")
            if path.startswith("/static/js/navigation.js"):
                route.fulfill(path=str(ROOT / "overlays/python/web/static/js/navigation.js"))
            elif path in styles:
                route.fulfill(content_type="text/css", body=styles[path])
            else:
                route.fulfill(content_type="text/html", body=html)

        page.route("http://archive.test/**", respond)
        page.goto("http://archive.test/")
        close = page.locator('nav a[href="/bunker/close"]')
        page.set_viewport_size({"width": width, "height": height})
        sidebar = width >= 560 and width > height and height <= 599
        expected = host == "desktop" or (host == "android" and sidebar)
        assert close.is_visible() == expected
        if expected:
            close.click(trial=True)
        if host == "desktop":
            close.click()
            page.wait_for_url("**/bunker/close")

    def test_bottom_bars_start_beside_the_tab_column(self):
        # The music player and the pager are fixed to the bottom; from the left edge, the 148px tab column
        # covered their play button and title.
        css = (ARCHIVE / "static/archive.css").read_text(encoding="utf-8")
        landscape = css[css.index("@media (orientation: landscape) and (max-height: 599px) and (min-width: 560px) {") :]
        assert "footer.player-bar, footer.pager { left: 148px; }" in landscape

    def test_pod_programs_styles_apply(self, base_html):
        # The Archive loads automata.css, whose landscape rules lay out the column and the hole.
        assert "{{ pod_css }}" in base_html
        css = (ROOT / "overlays/python/web/static/css/automata.css").read_text(encoding="utf-8")
        for rule in ("@media " + QUERY, ".shell-head", ".by-hole", "--hole-right"):
            assert rule in css


class TestAndroid:
    def test_archive_hides_its_bar_and_gives_the_hole(self):
        java = (JAVA / "ArchiveActivity.java").read_text(encoding="utf-8")
        for part in (
            "/bunker/close",
            "LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES",
            "BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE",
            "Look.bindShell(web,()->cutout,",
            "Look.cutout(insets",
            "bunkerHoleChanged",
            "screenHeightDp<600&&config.screenWidthDp>=560",
            "compact&&web.getVisibility()==View.VISIBLE",
            "onConfigurationChanged",
        ):
            assert part in java

    def test_both_apps_share_the_hole_json(self):
        look = (JAVA / "Look.java").read_text(encoding="utf-8")
        # Both activities expose their current cutout through the same JavaScript bridge.
        assert '"BunkerShell"' in look
        assert "@JavascriptInterface public String cutout(){return hole.get();}" in look
        assert "static String cutout(android.view.WindowInsets insets,float density)" in look
        assert "getBoundingRects" in look
        assert "Look.cutout(insets" in (JAVA / "ToolsActivity.java").read_text(encoding="utf-8")
