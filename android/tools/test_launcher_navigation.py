"""Exercise Back using the same Archive templates and local scripts as the WebViews."""
from pathlib import Path
import unittest
from urllib.parse import urlparse

if __package__:
    from .web_test_browser import isolated_page
else:
    from web_test_browser import isolated_page

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "android/app/src/main/python/archive"
SCRIPTS = ROOT / "overlays/python/web/static/js"


class Navigation(unittest.TestCase):
    def setUp(self):
        try:
            from jinja2 import Environment, FileSystemLoader
        except ImportError:
            self.skipTest("needs jinja2")
        env = Environment(loader=FileSystemLoader(ARCHIVE / "templates"))
        html = env.from_string("""
            {% extends "base.html" %}
            {% block content %}
            <a href="/characters/7" class="af-back">Character</a>
            <a href="/media/image/full/figure" id="portrait"><img alt="Test costume"></a>
            <input type="search">
            <details class="info"><summary>Info</summary><p>Explanation</p></details>
            {% endblock %}
        """).render(text_language=lambda: "en", t=lambda key: key, asset=lambda path: "/" + path,
                   pod_css="/automata.css", view="costume", images=True, sections=[("home", "Home", "/")])
        self.page = isolated_page(self, viewport={"width": 390, "height": 844})
        self.page.set_default_timeout(5000)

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

        self.page.route("http://archive.test/**", answer)
        self.page.goto("http://archive.test/costume/test")

    def test_close_zoomed_artwork_before_leaving_a_deep_link(self):
        page = self.page
        portrait = page.locator("#portrait")
        for method in ("escape", "button", "history"):
            with self.subTest(method=method):
                portrait.click()
                page.locator("#art-preview [data-grow]").click()
                self.assertNotEqual(page.locator("#art-preview [data-reset]").text_content(), "100%")
                if method == "escape":
                    page.keyboard.press("Escape")
                elif method == "button":
                    page.locator("#art-preview [data-dismiss]").click()
                else:
                    page.go_back()
                page.wait_for_function("!document.querySelector('#art-preview[open]') && !history.state?.artPreview")
                self.assertTrue(portrait.evaluate("el => document.activeElement === el"))
                self.assertEqual(page.url, "http://archive.test/costume/test")
        page.keyboard.press("Escape")
        page.wait_for_url("**/characters/7")

    def test_search_and_info_consume_one_press_each(self):
        page = self.page
        field = page.locator('main input[type="search"]')
        field.fill("test")
        page.keyboard.press("Escape")
        self.assertEqual(field.input_value(), "")
        page.locator("details.info summary").click()
        page.keyboard.press("Escape")
        self.assertFalse(page.locator("details.info").evaluate("el => el.open"))
        self.assertEqual(page.url, "http://archive.test/costume/test")


class Appearance(unittest.TestCase):
    pods = "http://127.0.0.1:8090/"
    archive = "http://127.0.0.1:8091/"

    def setUp(self):
        self.page = isolated_page(self, color_scheme="dark")
        self.page.set_default_timeout(4000)

        def serve(route):
            service = "archive" if route.request.url == self.archive else "pods"
            route.fulfill(content_type="text/html", body=f"""
                <html data-design="visual" data-service="{service}" data-page="home">
                <head><meta name="color-scheme" content="light dark">
                <script>{(SCRIPTS / "appearance.js").read_text(encoding="utf-8")}</script></head>
                <body><nav class="primary"></nav><main><input></main>
                <script id="visual-words" type="application/json">
                {{"archiveRoot":"bunker-archive:", "theme":"Theme"}}</script>
                <script>{(SCRIPTS / "visual.js").read_text(encoding="utf-8")}</script></body></html>
            """)

        self.page.route(self.pods, serve)
        self.page.route(self.archive, serve)
        self.toggle = self.page.get_by_role("button", name="Theme", exact=True)

    def palette(self, expected):
        self.page.wait_for_function("v => document.documentElement.dataset.theme === v", arg=expected)
        self.assertEqual(self.page.locator('meta[name="color-scheme"]').get_attribute("content"), expected)

    def test_launcher_waits_for_both_the_status_and_fonts(self):
        self.page.goto(self.pods)
        steps = self.page.evaluate("""async () => {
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
        self.assertEqual(steps, ["status", "shown"])

    def test_unavailable_status_cannot_leave_the_launcher_waiting(self):
        self.page.goto(self.pods)
        self.page.evaluate("""() => {
            BunkerAppearance.liveStatus = new Promise(() => {});
            BunkerAppearance.beforeShow().then(() => window.finished = true);
        }""")
        self.page.wait_for_function("window.finished", timeout=2000)

    def test_explicit_pick_survives_back_and_reopening_both_services(self):
        self.page.goto(self.pods)
        self.palette("dark")
        self.toggle.click()
        self.palette("light")
        self.page.goto(self.archive)
        self.palette("light")
        self.toggle.click()
        self.page.go_back()
        self.palette("dark")
        self.page.emulate_media(color_scheme="light")
        self.page.goto(self.archive)
        self.palette("dark")
        self.page.goto(self.pods)
        self.palette("dark")

    def test_system_and_native_restore_do_not_write_a_choice(self):
        self.page.add_init_script("window.events=[]; window.BunkerShell={setTheme: value=>events.push(value)}")
        self.page.goto(self.pods)
        self.palette("dark")
        self.page.emulate_media(color_scheme="light")
        self.palette("light")
        self.page.locator("input").fill("unsaved")
        self.page.evaluate("BunkerAppearance.apply('dark')")
        self.palette("dark")
        self.assertEqual(self.page.locator("input").input_value(), "unsaved")
        self.assertEqual(self.page.evaluate("events"), [])
        self.toggle.click()
        self.assertEqual(self.page.evaluate("events"), ["light"])
        self.assertNotIn("lunar_theme_pick", self.page.evaluate("document.cookie"))
