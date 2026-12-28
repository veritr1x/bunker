"""Check the sections and the Scene color divider in the real Display template, without game data."""

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import android_display
import bunker_text
import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"


# The desktop players have a template of their own, with panels a phone does not have.
CARDS = """<h2 class="bracket-header" data-toc>Rendering</h2><div class="panel"><div class="setting">
<label for="gpu">Graphics card</label><select id="gpu" name="gpu"><option value="">Automatic</option></select></div></div>"""
HEADING = '<h2 class="bracket-header"'


@pytest.fixture
def display(page_factory, tmp_path):
    def open_page(width, height, theme="dark", section="", extra="", platform="android"):
        env = Environment(loader=FileSystemLoader(str(WEB / "templates")), autoescape=True)
        bunker_text.install(env)
        request_data = SimpleNamespace(
            cookies={"lunar_theme": theme},
            state=SimpleNamespace(visual=True),
            app=SimpleNamespace(state=SimpleNamespace(desktop_pods=False, served=False)),
        )
        html = (
            env.get_template("display.html")
            .render(
                active="display",
                request=request_data,
                settings=android_display.defaults(platform),
                offered=android_display.options(platform),
                **android_display.scene_options(tmp_path / "display.conf", platform),
            )
            .replace(HEADING, extra + HEADING, 1)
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
        page.goto("http://bunker.test/display" + section)
        page.locator(".dp-screen").first.wait_for(state="attached", timeout=4000)
        return page

    return open_page


@pytest.fixture
def preview(display):
    def open_preview(width, height, theme):
        page = display(width, height, theme, "#color")
        slider = page.locator(".dp-split")
        slider.wait_for(timeout=4000)
        slider.scroll_into_view_if_needed()
        return page, slider, page.locator(".dp-grip")

    return open_preview


class TestSections:
    @staticmethod
    def names(page):
        return [name.strip() for name in page.locator(".p-context .p-tab").all_inner_texts()]

    def test_a_phone_keeps_its_few_settings_together(self, display):
        assert self.names(display(1280, 860)) == ["Screen & performance", "Scene color", "3D shadows"]

    def test_switch_uses_the_same_tabs_and_shadow_controls_without_output_grading(self, display):
        page = display(1280, 720, platform="switch")
        assert self.names(page) == ["Screen & performance", "3D shadows"]
        for name in ("hdr", "hdr_color", "screen", "textures", "upscale", "idle", "heat", "supersample", "shadow_detail"):
            assert not page.locator("#" + name).count()
        assert page.locator("#fps").is_visible()
        assert page.locator("#frame_stats").is_visible()
        assert page.locator("#reflections").is_visible()
        page.locator(".p-context .p-tab").last.click()
        page.locator("#improve-shadow").click()
        assert page.locator("#shadow_map").input_value() == "2048"
        assert page.locator("#shadow_strength").input_value() == "120"
        page.locator("#reset-shadow").click()
        assert page.locator("#shadow_map").input_value() == "0"
        assert page.locator("#shadow_strength").input_value() == "100"
        page.locator("#shadows").select_option("off")
        assert not page.locator("#cast-shadow").is_visible()
        page.locator("#shadows").select_option("on")
        assert page.locator("#cast-shadow").is_visible()

    def test_the_graphics_card_gets_a_section_of_its_own(self, display):
        page = display(1280, 860, extra=CARDS)
        assert self.names(page) == ["Screen", "Graphics", "Scene color", "3D shadows"]
        assert page.locator("#fps").is_visible()
        assert not page.locator("#gpu").is_visible()
        page.locator(".p-context .p-tab").nth(1).click()
        assert page.locator("#gpu").is_visible()
        assert page.locator("#reflections").is_visible()
        assert not page.locator("#fps").is_visible()

    def test_links_open_their_section(self, display):
        for section, name in (("#graphics", "Graphics"), ("#color", "Scene color"), ("#shadows", "3D shadows"), ("#gone", "Screen")):
            chosen = display(1280, 860, section=section, extra=CARDS).locator(".p-context .p-tab[aria-pressed=true]")
            assert chosen.inner_text().strip() == name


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
