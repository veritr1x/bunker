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
