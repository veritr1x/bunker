"""Exercise inventory filters against the rendered editor without touching a save."""

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import bunker_text
import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"


@pytest.fixture
def inventory(page_factory):
    env = Environment(loader=FileSystemLoader(str(WEB / "templates")), autoescape=True)
    bunker_text.install(env)
    items = [
        {"id": 10, "name": "Amber", "owned": True, "rarity": 40},
        {"id": 11, "name": "Green", "owned": False, "rarity": 40},
        {"id": 12, "name": "Blue", "owned": False, "rarity": 20},
    ]
    metadata = {
        10: {"WeaponType": 1, "AttributeType": 2},
        11: {"WeaponType": 1, "AttributeType": 3},
        12: {"WeaponType": 3, "AttributeType": 3},
    }
    app = SimpleNamespace(state=SimpleNamespace(weapon_catalogue=lambda: metadata))
    request_data = SimpleNamespace(app=app, state=SimpleNamespace(visual=True), cookies={"lunar_theme": "light"})
    html = env.get_template("user_weapons.html").render(
        request=request_data,
        active="weapons",
        user_id=1,
        user_name="Test",
        total_owned=1,
        total_count=3,
        missing_count=2,
        inventory_count=1,
        inventory_cap=20,
        groups=[
            {"key": "other_r40", "owned_count": 1, "total_count": 2, "rows": items[:2]},
            {"key": "r20", "owned_count": 0, "total_count": 1, "rows": items[2:]},
        ],
    )
    state = SimpleNamespace(html=html, errors=[], posts=[])

    def open_editor(width, height, gifts=0, *, costumes=False, unlocked=True):
        path_editor = "/users/1/edit/costumes" if costumes else "/users/1/edit/weapons"
        page_html = state.html
        if costumes:
            request = SimpleNamespace(
                app=SimpleNamespace(state=SimpleNamespace(costume_series={})),
                state=SimpleNamespace(visual=True),
                cookies={"lunar_theme": "dark"},
            )
            item = {"id": 10, "name": "Amber", "character_name": "Fio", "owned": True, "rarity": 40}
            page_html = env.get_template("user_costumes.html").render(
                request=request,
                active="costumes",
                user_id=1,
                user_name="Test",
                total_owned=1,
                total_count=1,
                missing_count=0,
                unlocked_karma_costume_count=int(unlocked),
                groups=[{"key": "other_r40", "owned_count": 1, "total_count": 1, "rows": [item]}],
                karma_pools_json={
                    1: [
                        {"odds_number": i, "value": str(i), "rarity": 40, "label": label}
                        for i, label in enumerate(("Attack", "Defense"), 1)
                    ]
                },
                karma_costume_slots_json={10: {1: 1, 2: 1}},
                karma_state_json={10: {1: 1}} if unlocked else {},
            )
        page = page_factory(viewport={"width": width, "height": height})
        page.on("pageerror", lambda error: state.errors.append(str(error)))

        def respond(route):
            path = urlparse(route.request.url).path
            if path.endswith("/update_karma_batch") and route.request.method == "POST":
                state.posts.append(route.request.post_data_json)
                route.fulfill(json={"ok": True, "applied": 1})
            elif route.request.method != "GET":
                state.posts.append(path)
                route.fulfill(status=204)
            elif path == path_editor:
                route.fulfill(body=page_html, content_type="text/html")
            elif path.startswith("/static/") and (WEB / path[1:]).is_file():
                route.fulfill(path=str(WEB / path[1:]))
            elif path in ("/program-catalog/weapon", "/program-catalog/costume"):
                route.fulfill(json={"rows": {}, "collections": {}})
            elif path == "/gift/waiting-count":
                route.fulfill(json={"count": gifts})
            elif route.request.resource_type == "image":
                route.fulfill(content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
            else:
                route.fulfill(json=[])

        page.set_default_timeout(4000)
        page.route("**/*", respond)
        page.goto("http://bunker.test" + path_editor)
        page.locator(".v-ownership .p-tab").first.wait_for()
        return page

    state.editor = open_editor
    yield state
    assert not state.errors
    assert not state.posts


class TestInventoryFilters:
    def test_locked_karma_explains_how_to_unlock_it(self, inventory):
        page = inventory.editor(1280, 720, costumes=True, unlocked=False)
        page.locator("#update-karma-btn").click()
        dialog = page.locator("dialog[open]")
        assert "no unlocked Karma slots" in dialog.inner_text()
        assert dialog.locator(".p-main").count() == 0

    def test_karma_guides_then_reviews_and_only_saves_after_confirmation(self, inventory):
        for size in ((1280, 720), (390, 844)):
            page = inventory.editor(*size, costumes=True)
            review = page.locator("#update-karma-btn")
            dialog = page.locator("dialog[open]")
            review.click()
            assert "Choose a new effect" in dialog.inner_text()
            dialog.locator(".p-main").click()
            slot = page.locator("select[data-karma-select]:enabled")
            slot.wait_for()
            slot.select_option("2")
            review.click()
            assert "Attack → [R40] Defense" in dialog.inner_text()
            dialog.locator(".p-outline").click()
            assert not inventory.posts
            review.click()
            dialog.locator(".p-main").click()
            page.wait_for_selector('[data-karma-select][data-baseline="2"]')
            assert inventory.posts.pop() == {"costumes": [{"costume_id": 10, "karma": {"1": "2"}}]}
            review.click()
            assert "Choose a new effect" in dialog.inner_text()

    @pytest.mark.parametrize(
        ("theme", "width"),
        [("light", 1228), ("light", 390), ("dark", 1228), ("dark", 390)],
        ids=["light-1228", "light-390", "dark-1228", "dark-390"],
    )
    def test_gift_shortcut_stays_readable_while_hovered_and_pressed(self, inventory, theme, width):
        page = inventory.editor(1228, 744, gifts=3)
        link = page.locator(".p-inbox a")
        link.wait_for()
        assert link.locator("b").text_content() == "3"
        page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
        page.set_viewport_size({"width": width, "height": 744})
        link.hover()
        for pressed in (False, True):
            if pressed:
                page.mouse.down()
            link.evaluate("""e => Promise.all(e.getAnimations().filter(
                a => a instanceof CSSTransition).map(a => a.finished))""")
            assert link.evaluate("""e => {
                const bg = getComputedStyle(e).backgroundColor;
                return [...e.querySelectorAll("svg,span,b")].every(el =>
                    !el.getClientRects().length || getComputedStyle(el).color !== bg);
            }""")
        page.mouse.move(0, 0)
        page.mouse.up()

    def test_starter_rarity_can_be_selected(self, inventory):
        page = inventory.editor(1228, 744)
        page.locator(".v-filter-more").click()
        page.locator(".v-filter-drawer select").last.select_option("★★")
        assert page.locator(".v-tile:not([hidden])").count() == 1
        assert "Blue" in page.locator(".v-tile:not([hidden])").inner_text()

    def test_ownership_and_type_filters_are_independent(self, inventory):
        page = inventory.editor(1228, 744)
        tabs = page.locator(".p-tabs.v-ownership .p-tab")
        assert tabs.count() == 3
        groups = page.locator(".v-gear-filters select")
        assert groups.locator("optgroup").count() == 2
        groups.select_option("type:1")
        assert tabs.locator("small").all_text_contents() == ["2", "1", "1"]
        tabs.first.press("ArrowRight")
        assert tabs.nth(1).get_attribute("aria-pressed") == "true"
        assert page.locator(".v-tile:not([hidden])").count() == 1
        page.locator(".v-filter-more").click()
        page.locator(".v-filter-drawer select").first.select_option("3")
        assert tabs.locator("small").all_text_contents() == ["1", "0", "1"]
        assert page.locator(".v-tile:not([hidden])").count() == 0
        page.locator(".v-filter-drawer button").click()
        assert tabs.first.get_attribute("aria-pressed") == "true"
        assert page.locator(".v-tile:not([hidden])").count() == 3

    def test_compact_filters_survive_rotation(self, inventory):
        page = inventory.editor(610, 345)
        page.locator(".v-filter-more").click()
        sheet = page.locator("dialog[open]")
        choices = sheet.locator(".pc-filter-form select")
        assert choices.count() == 3
        assert sheet.locator(".p-dialog-body").evaluate("e => e.scrollHeight <= e.clientHeight + 1")
        for i, value in enumerate(("type:1", "3", "★★★★")):
            choices.nth(i).select_option(value)
        sheet.locator(".p-foot .p-main").click()
        assert page.locator(".pc-refine button").count() == 3
        for width, height in [(390, 844), (854, 480), (1280, 720)]:
            page.set_viewport_size({"width": width, "height": height})
            assert page.locator(".v-tile:not([hidden])").count() == 1
            assert page.locator(".v-gear-tools select").evaluate_all("fields => fields.map(s => s.value)") == ["type:1", "3", "★★★★"]
            assert page.locator(".v-ownership").evaluate("e => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight")
