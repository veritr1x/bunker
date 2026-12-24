"""Exercise Back using the same Archive templates and local scripts as the WebViews."""

from pathlib import Path
from urllib.parse import urlparse

import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "android/app/src/main/python/archive"
SCRIPTS = ROOT / "overlays/python/web/static/js"


@pytest.fixture
def navigation_page(page_factory):
    env = Environment(loader=FileSystemLoader(ARCHIVE / "templates"), autoescape=True)
    html = env.from_string("""
        {% extends "base.html" %}
        {% block content %}
        <a href="/characters/7" class="af-back">Character</a>
        <a href="/media/image/full/figure" id="portrait"><img alt="Test costume"></a>
        <input type="search">
        <details class="info"><summary>Info</summary><p>Explanation</p></details>
        {% endblock %}
    """).render(
        text_language=lambda: "en",
        t=lambda key: key,
        asset=lambda path: "/" + path,
        pod_css="/automata.css",
        view="costume",
        images=True,
        sections=[("home", "Home", "/")],
    )
    page = page_factory(viewport={"width": 390, "height": 844})
    page.set_default_timeout(5000)

    def answer(route):
        path = urlparse(route.request.url).path
        if path == "/static/js/navigation.js":
            route.fulfill(path=str(SCRIPTS / "navigation.js"))
        elif path in ("/gallery.js", "/gallery.css", "/archive.css"):
            route.fulfill(path=str(ARCHIVE / "static" / path[1:]))
        elif path == "/media/image/full/figure":
            route.fulfill(content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="40" height="80"/>')
        elif path == "/automata.css":
            route.fulfill(path=str(SCRIPTS.parent / "css/automata.css"))
        else:
            route.fulfill(content_type="text/html", body=html)

    page.route("http://archive.test/**", answer)
    page.goto("http://archive.test/costume/test")
    return page


@pytest.fixture
def appearance_page(page_factory):
    pods = "http://127.0.0.1:8090/"
    archive = "http://127.0.0.1:8091/"
    page = page_factory(color_scheme="dark")
    page.set_default_timeout(4000)

    def serve(route):
        service = "archive" if route.request.url == archive else "pods"
        route.fulfill(
            content_type="text/html",
            body=f"""
            <html data-design="visual" data-service="{service}" data-page="home">
            <head><meta name="color-scheme" content="light dark">
            <script>{(SCRIPTS / "appearance.js").read_text(encoding="utf-8")}</script></head>
            <body><nav class="primary"></nav><main><input></main>
            <script id="visual-words" type="application/json">
            {{"archiveRoot":"bunker-archive:", "theme":"Theme"}}</script>
            <script>{(SCRIPTS / "visual.js").read_text(encoding="utf-8")}</script></body></html>
        """,
        )

    page.route(pods, serve)
    page.route(archive, serve)
    return page


class TestNavigation:
    @pytest.mark.parametrize("method", ["escape", "button", "history"])
    def test_close_zoomed_artwork_before_leaving_a_deep_link(self, navigation_page, method):
        page = navigation_page
        portrait = page.locator("#portrait")
        portrait.click()
        page.locator("#art-preview [data-grow]").click()
        assert page.locator("#art-preview [data-reset]").text_content() != "100%"
        if method == "escape":
            page.keyboard.press("Escape")
        elif method == "button":
            page.locator("#art-preview [data-dismiss]").click()
        else:
            page.go_back()
        page.wait_for_function("!document.querySelector('#art-preview[open]') && !history.state?.artPreview")
        assert portrait.evaluate("el => document.activeElement === el")
        assert page.url == "http://archive.test/costume/test"
        page.keyboard.press("Escape")
        page.wait_for_url("**/characters/7")

    def test_search_and_info_consume_one_press_each(self, navigation_page):
        page = navigation_page
        field = page.locator('main input[type="search"]')
        field.fill("test")
        page.keyboard.press("Escape")
        assert field.input_value() == ""
        page.locator("details.info summary").click()
        page.keyboard.press("Escape")
        assert not page.locator("details.info").evaluate("el => el.open")
        assert page.url == "http://archive.test/costume/test"


class TestAppearance:
    pods = "http://127.0.0.1:8090/"
    archive = "http://127.0.0.1:8091/"

    def toggle(self, page):
        return page.get_by_role("button", name="Theme", exact=True)

    def palette(self, page, expected):
        page.wait_for_function("v => document.documentElement.dataset.theme === v", arg=expected)
        assert page.locator('meta[name="color-scheme"]').get_attribute("content") == expected

    def test_launcher_waits_for_both_the_status_and_fonts(self, appearance_page):
        page = appearance_page
        page.goto(self.pods)
        steps = page.evaluate("""async () => {
            const seen = [];
            let releaseFont, releaseStatus;
            const font = new Promise(resolve => releaseFont = resolve);
            document.fonts.load = () => font;
            BunkerAppearance.liveStatus = new Promise(resolve => releaseStatus = resolve);
            const ready = BunkerAppearance.beforeShow().then(() => seen.push('shown'));
            releaseStatus();
            await new Promise(resolve => setTimeout(resolve, 0));
            seen.push('status');
            releaseFont();
            await ready;
            return seen;
        }""")
        assert steps == ["status", "shown"]

    def test_unavailable_status_cannot_leave_the_launcher_waiting(self, appearance_page):
        page = appearance_page
        page.goto(self.pods)
        page.evaluate("""() => {
            BunkerAppearance.liveStatus = new Promise(() => {});
            BunkerAppearance.beforeShow().then(() => window.finished = true);
        }""")
        page.wait_for_function("window.finished", timeout=2000)

    def test_explicit_pick_survives_back_and_reopening_both_services(self, appearance_page):
        page = appearance_page
        page.goto(self.pods)
        self.palette(page, "dark")
        self.toggle(page).click()
        self.palette(page, "light")
        page.goto(self.archive)
        self.palette(page, "light")
        self.toggle(page).click()
        page.go_back()
        self.palette(page, "dark")
        page.emulate_media(color_scheme="light")
        page.goto(self.archive)
        self.palette(page, "dark")
        page.goto(self.pods)
        self.palette(page, "dark")

    def test_system_and_native_restore_do_not_write_a_choice(self, appearance_page):
        page = appearance_page
        page.add_init_script("window.events=[]; window.BunkerShell={setTheme: value=>events.push(value)}")
        page.goto(self.pods)
        self.palette(page, "dark")
        page.emulate_media(color_scheme="light")
        self.palette(page, "light")
        page.locator("input").fill("unsaved")
        page.evaluate("BunkerAppearance.apply('dark')")
        self.palette(page, "dark")
        assert page.locator("input").input_value() == "unsaved"
        assert page.evaluate("events") == []
        self.toggle(page).click()
        assert page.evaluate("events") == ["light"]
        assert "lunar_theme_pick" not in page.evaluate("document.cookie")
