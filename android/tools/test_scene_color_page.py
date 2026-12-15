"""Check the Scene color divider in the real Display template, without game data."""
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse
import sys
import unittest

if __package__:
    from .web_test_browser import isolated_page
else:
    from web_test_browser import isolated_page

try:
    from jinja2 import Environment, FileSystemLoader
except ImportError:
    Environment = None

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"


@unittest.skipIf(Environment is None, "needs the web test requirements")
class SceneColor(unittest.TestCase):
    def preview(self, width, height, theme):
        sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
        self.addCleanup(sys.path.pop, 0)
        import bunker_text
        env = Environment(loader=FileSystemLoader(str(WEB / "templates")))
        bunker_text.install(env)
        request = SimpleNamespace(cookies={"lunar_theme": theme}, state=SimpleNamespace(visual=True),
                                  app=SimpleNamespace(state=SimpleNamespace(desktop_pods=False, served=False)))
        html = env.get_template("display.html").render(
            active="display", request=request, settings={}, fps_options=[("60", "60")],
            scene=defaultdict(lambda: 100), scene_levels=defaultdict(lambda: (100, 0, 200)))

        def respond(route):
            path = urlparse(route.request.url).path
            if path == "/display":
                route.fulfill(content_type="text/html", body=html)
            elif path.startswith("/static/") and ".." not in path:
                route.fulfill(path=WEB / path.lstrip("/"))
            else:
                route.fulfill(status=204)

        page = isolated_page(self, viewport={"width": width, "height": height}, reduced_motion="reduce")
        page.route("**/*", respond)
        page.goto("http://bunker.test/display#color")
        slider = page.locator(".dp-split")
        slider.wait_for(timeout=4000)
        slider.scroll_into_view_if_needed()
        return page, slider, page.locator(".dp-grip")

    def test_split_tracks_the_cursor_even_near_the_edges(self):
        page, slider, grip = self.preview(1440, 810, "dark")
        rect = slider.bounding_box()
        y = rect["y"] + rect["height"] / 2
        page.mouse.move(rect["x"] + rect["width"] / 2, y)
        page.mouse.down()
        for part in (.13, .41, .74, .92):
            x = rect["x"] + rect["width"] * part
            page.mouse.move(x, y)
            box = grip.bounding_box()
            self.assertAlmostEqual(box["x"] + box["width"] / 2, x, delta=1)
            self.assertAlmostEqual(box["y"] + box["height"] / 2, y, delta=1)
        page.mouse.up()

    def test_both_arrows_stay_centered_and_visible_at_keyboard_limits(self):
        _, slider, grip = self.preview(390, 844, "light")
        for key, expected in (("Home", 0), ("ArrowRight", 1), ("End", 100), ("ArrowLeft", 99)):
            slider.press(key)
            self.assertEqual(float(slider.input_value()), expected)
            rect, box = slider.bounding_box(), grip.bounding_box()
            self.assertGreaterEqual(box["x"], rect["x"] - 1)
            self.assertLessEqual(box["x"] + box["width"], rect["x"] + rect["width"] + 1)
            arrows = grip.locator("svg")
            self.assertEqual(arrows.count(), 2)
            left, right = (arrow.bounding_box() for arrow in arrows.all())
            self.assertAlmostEqual(left["x"] - box["x"], box["x"] + box["width"] - right["x"] - right["width"], delta=1)
            for icon in (left, right):
                self.assertAlmostEqual(icon["y"] + icon["height"] / 2, box["y"] + box["height"] / 2, delta=1)


if __name__ == "__main__":
    unittest.main()
