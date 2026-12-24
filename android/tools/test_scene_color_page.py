"""Check the Scene color divider in the real Display template, without game data."""

from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import bunker_text
import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"


@pytest.fixture
def preview(page_factory):
    def open_preview(width, height, theme):
        env = Environment(loader=FileSystemLoader(str(WEB / "templates")), autoescape=True)
        bunker_text.install(env)
        request_data = SimpleNamespace(
            cookies={"lunar_theme": theme},
            state=SimpleNamespace(visual=True),
            app=SimpleNamespace(state=SimpleNamespace(desktop_pods=False, served=False)),
        )
        html = env.get_template("display.html").render(
            active="display",
            request=request_data,
            settings={},
            fps_options=[("60", "60")],
            scene=defaultdict(lambda: 100),
            scene_levels=defaultdict(lambda: (100, 0, 200)),
        )

        def respond(route):
            path = urlparse(route.request.url).path
            if path == "/display":
                route.fulfill(content_type="text/html", body=html)
            elif path.startswith("/static/") and ".." not in path:
                route.fulfill(path=WEB / path.lstrip("/"))
            else:
                route.fulfill(status=204)

        page = page_factory(viewport={"width": width, "height": height}, reduced_motion="reduce")
        page.route("**/*", respond)
        page.goto("http://bunker.test/display#color")
        slider = page.locator(".dp-split")
        slider.wait_for(timeout=4000)
        slider.scroll_into_view_if_needed()
        return page, slider, page.locator(".dp-grip")

    return open_preview


class TestSceneColor:
    def test_split_tracks_the_cursor_even_near_the_edges(self, preview):
        page, slider, grip = preview(1440, 810, "dark")
        rect = slider.bounding_box()
        y = rect["y"] + rect["height"] / 2
        page.mouse.move(rect["x"] + rect["width"] / 2, y)
        page.mouse.down()
        for part in (0.13, 0.41, 0.74, 0.92):
            x = rect["x"] + rect["width"] * part
            page.mouse.move(x, y)
            box = grip.bounding_box()
            assert box["x"] + box["width"] / 2 == pytest.approx(x, abs=1)
            assert box["y"] + box["height"] / 2 == pytest.approx(y, abs=1)
        page.mouse.up()

    def test_both_arrows_stay_centered_and_visible_at_keyboard_limits(self, preview):
        _, slider, grip = preview(390, 844, "light")
        for key, expected in (("Home", 0), ("ArrowRight", 1), ("End", 100), ("ArrowLeft", 99)):
            slider.press(key)
            assert float(slider.input_value()) == expected
            rect, box = slider.bounding_box(), grip.bounding_box()
            assert box["x"] >= rect["x"] - 1
            assert box["x"] + box["width"] <= rect["x"] + rect["width"] + 1
            arrows = grip.locator("svg")
            assert arrows.count() == 2
            left, right = (arrow.bounding_box() for arrow in arrows.all())
            assert left["x"] - box["x"] == pytest.approx(box["x"] + box["width"] - right["x"] - right["width"], abs=1)
            for icon in (left, right):
                assert icon["y"] + icon["height"] / 2 == pytest.approx(box["y"] + box["height"] / 2, abs=1)
