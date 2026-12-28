"""Pod Programs › Deck Builder in a real browser (headless Chromium, via Playwright).

The page is rendered from overlays/python/web/templates with stand-in answers to its
requests, so neither the server nor game files are needed. Needs a browser:
Playwright's Chromium (uv run python -m playwright install chromium), or Google Chrome.
Skipped without one.
"""

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import bunker_text
import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "overlays/python/web/templates"
DECKS = 30
# A 1x1 PNG, served with no-store: a portrait loaded again would be asked for again.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def deck(i):
    tile = lambda n: {"element": ("light", "water", "fire")[n - 1], "new": False, "name": f"C{n}", "id": n, "slot": n}
    return {
        "key": f"k{i}",
        "rank": i + 1,
        "title": f"Deck {i + 1}",
        "strategy": "Burst",
        "win_pct": 50,
        "force": 100000,
        "to_add": 0,
        "variants": 0,
        "tiles": [tile(1), tile(2), tile(3)],
    }


COSTUMES = [{"id": 100 + i, "name": f"Name{i} Costume", "character": f"Name{i}", "element": "fire"} for i in range(12)]


@pytest.fixture(scope="module")
def deck_builder_template():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)))  # noqa: S701
    # Bunker's own words (t, t_count, text_language...), as Pod Programs gives every page (bunker_text.install).
    bunker_text.install(env)
    return env.get_template("deck_builder.html")


@pytest.fixture(scope="module")
def deck_builder_html(deck_builder_template):
    return deck_builder_template.render(players=[(1, "P")], user=1, preparing=False, bosses=[], opponents=[], slots=[], request=None)


@pytest.fixture
def portrait_requests():
    return []


@pytest.fixture
def open_deck_builder_page(page_factory, deck_builder_html, portrait_requests):
    def open_page(width, height, html=None):
        portrait_requests.clear()
        page = page_factory(viewport={"width": width, "height": height})

        def answer(route):
            url = urlparse(route.request.url)
            if url.path.startswith("/static/"):
                route.fulfill(path=str(TEMPLATES.parent / url.path.lstrip("/")))
            elif url.path == "/program-catalog/costume":
                route.fulfill(json={"rows": {str(n): {"character": f"C{n}", "link": f"/costume/{n}"} for n in range(1, 4)}})
            elif url.path in ("/decks/visual/profile", "/decks/detail", "/decks/visual/insight"):
                route.fulfill(json={})
            elif url.path.startswith("/bunker/archive/"):
                route.fulfill(content_type="text/html", body='<button onclick="history.back()">Deck Builder</button>')
            elif url.path == "/decks/results":
                q = parse_qs(url.query)
                offset, limit = int(q["offset"][0]), int(q["limit"][0])
                route.fulfill(
                    json={
                        "total": DECKS,
                        "items": [deck(i) for i in range(offset, min(offset + limit, DECKS))],
                        "exhausted": offset + limit >= DECKS,
                    }
                )
            elif url.path == "/decks/costumes":
                route.fulfill(json=COSTUMES)
            elif url.path.startswith("/decks/portrait"):
                portrait_requests.append(url.path)
                route.fulfill(body=PNG, content_type="image/png", headers={"Cache-Control": "no-store"})
            elif url.path == "/":
                route.fulfill(body=html or deck_builder_html, content_type="text/html")
            else:
                route.fulfill(status=404, body="")

        page.route("**/*", answer)
        page.goto("http://bunker.test/")
        return page

    return open_page


@pytest.fixture
def visual_decks(open_deck_builder_page, deck_builder_template):
    html = deck_builder_template.render(
        active="decks",
        players=[(1, "Player")],
        user=1,
        preparing=False,
        bosses=[],
        opponents=[],
        slots=[],
        request={"state": {"visual": True}, "cookies": {}, "app": {"state": {"desktop_pods": True}}},
    )
    page = open_deck_builder_page(2560, 1440, html=html)
    page.set_default_timeout(5000)
    page.locator(".rk-pick").first.wait_for()
    return page


class TestDeckBuilderPage:
    def decks(self, page):
        return page.locator("#cards .rc").count()

    def test_setup_previews_fit_the_gap_and_open_the_matching_result(self, visual_decks):
        page = visual_decks
        assert page.locator(".rk-pick .rk-no").all_text_contents() == ["#1", "#2", "#3"]
        assert page.locator(".rk-leaders").evaluate("""el => {
            const r = el.getBoundingClientRect();
            return r.top >= document.querySelector('.db-controls').getBoundingClientRect().bottom &&
                   r.bottom <= document.querySelector('.rk-setup-foot').getBoundingClientRect().top &&
                   document.documentElement.scrollHeight <= innerHeight;
        }""")
        page.set_viewport_size({"width": 1280, "height": 720})
        assert not page.locator(".rk-pick").first.is_visible()
        page.set_viewport_size({"width": 2560, "height": 1440})
        page.locator(".rk-pick").nth(1).click()
        assert page.locator('.rc[aria-pressed="true"] .rk-no').inner_text() == "#2"
        backgrounds = "els => els.map(el => getComputedStyle(el).backgroundColor)"
        colors = page.locator(".rk-right .rk-tag").evaluate_all(backgrounds)
        assert len(set(colors)) == 3
        page.locator(".rk-layout-toggle").click()
        page.locator("#cards .rk-team").first.wait_for()
        assert page.locator("#cards .rc").nth(1).locator(".rk-color").evaluate_all(backgrounds) == colors
        assert page.locator("#cards").evaluate("""el => {
            const gap = document.querySelector('.rk-more').getBoundingClientRect().top - el.getBoundingClientRect().bottom;
            return gap > 0 && Math.abs(gap - parseFloat(getComputedStyle(el).rowGap)) < 1;
        }""")

    def test_changing_selection_removes_stale_previews(self, visual_decks):
        page = visual_decks

        def results(route):
            query = parse_qs(urlparse(route.request.url).query)
            items = [deck(0), deck(1)] if query["deck_for"] == ["defense"] else []
            route.fulfill(json={"items": items, "total": len(items), "exhausted": True})

        page.route("**/decks/results?*", results)
        page.locator('[data-name="deck_for"] [data-v="defense"]').click()
        page.locator(".rk-pick").first.wait_for()
        assert page.locator(".rk-pick .rk-no").all_text_contents() == ["#1", "#2"]
        page.locator('[data-name="mode"] [data-v="owned"]').click()
        page.locator('[data-name="deck_for"] [data-v="attack"]').click()
        page.wait_for_function("document.querySelector('#cards').deckUI.done")
        assert page.locator(".rk-pick").count() == 0
        assert "No matches" in page.locator(".rk-enemy").inner_text()

    def test_archive_return_restores_later_page_and_criteria(self, visual_decks):
        page = visual_decks
        page.locator('[data-name="deck_for"] [data-v="defense"]').click()
        page.locator(".rk-find").click()
        page.select_option("#sort", "force")
        page.locator(".rk-more").click()
        page.locator("#cards .rc").nth(17).click()
        page.locator(".rk-pin").nth(17).click()
        scroll = page.locator(".rk-scroll").evaluate("el => el.scrollTop")
        assert scroll > 0
        page.locator(".rk-right .v-archive").last.click()
        page.get_by_role("button", name="Deck Builder").click()
        page.locator('.rk-rank[data-layout="details"] .rc[data-key="k17"][aria-pressed="true"]').wait_for()
        assert page.locator(".rk-scroll").evaluate("el => el.scrollTop") == scroll
        assert page.locator(".rk-pin").nth(17).get_attribute("aria-pressed") == "true"
        assert page.locator("#sort").input_value() == "force"
        assert page.locator('.rk-top .p-tab[aria-pressed="true"]').inner_text() == "Defense"
        page.locator(".rk-layout-toggle").click()
        page.locator(".rk-rank[data-layout=cards]").wait_for()
        assert self.decks(page) == 24

    def test_owned_decks_default_to_a_match_and_respect_manual_choice(self, open_deck_builder_page, deck_builder_template):
        html = deck_builder_template.render(
            players=[(1, "P")],
            user=1,
            preparing=False,
            bosses=[],
            slots=[],
            request=None,
            opponents=[{"id": 42, "name": "Rival", "points": 8000, "names": []}],
        )
        page = open_deck_builder_page(960, 640, html=html)
        page.wait_for_selector("#cards .rc", state="attached")
        target = page.locator("#against")
        assert target.input_value() == "general"
        with page.expect_request("**/decks/results?*") as request:
            page.locator('[data-name="mode"] [data-v="owned"]').click()
        assert parse_qs(urlparse(request.value.url).query)["against"] == ["42"]
        target.select_option("general")
        page.locator('[data-name="mode"] [data-v="best"]').click()
        page.locator('[data-name="mode"] [data-v="owned"]').click()
        assert target.input_value() == "general"

    def scroll_to_the_end(self, page):
        for _ in range(12):
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(250)

    def test_close_across_desktop_and_phone_layouts(self, open_deck_builder_page):
        env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
        bunker_text.install(env)
        template = env.get_template("base.html")
        css = (TEMPLATES.parent / "static/css/automata.css").read_text(encoding="utf-8")
        page = open_deck_builder_page(820, 599)
        for desktop in (False, True):
            request_data = {"cookies": {}, "app": {"state": {"desktop_pods": True} if desktop else {}}}
            html = template.render(request=request_data)
            page.set_content(html)
            page.add_style_tag(content=css)
            close = page.locator('nav a[href="/bunker/close"]')
            for width, height in ((820, 420), (820, 599), (820, 600), (820, 660), (440, 600), (1280, 720)):
                page.set_viewport_size({"width": width, "height": height})
                compact = width >= 560 and width > height and height <= 599
                assert close.is_visible() == (desktop or compact)
                assert page.locator(".shell-head b").is_visible() == compact
                if desktop or compact:
                    close.click(trial=True)
        with page.expect_request("**/bunker/close") as clicked:
            close.click()
        assert urlparse(clicked.value.url).path == "/bunker/close"

    def test_a_tall_screen_keeps_loading_decks(self, open_deck_builder_page):
        # On a TV the first six fit with room to spare: the list stopped at six, with nothing to scroll.
        page = open_deck_builder_page(3008, 1692)
        page.wait_for_function("document.querySelectorAll('#cards .rc').length > 6", timeout=10_000)
        self.scroll_to_the_end(page)
        page.wait_for_function(f"document.querySelectorAll('#cards .rc').length === {DECKS}", timeout=10_000)

    def test_a_phone_loads_six_then_more_on_scrolling(self, open_deck_builder_page):
        page = open_deck_builder_page(390, 844)
        page.wait_for_function("document.querySelectorAll('#cards .rc').length === 6", timeout=10_000)
        page.wait_for_timeout(500)
        assert self.decks(page) == 6
        self.scroll_to_the_end(page)
        page.wait_for_function(f"document.querySelectorAll('#cards .rc').length === {DECKS}", timeout=10_000)

    def test_tapping_a_character_keeps_the_portraits(self, open_deck_builder_page, portrait_requests):
        page = open_deck_builder_page(1210, 834)
        page.click(".open-filters")
        page.wait_for_function(f"document.querySelectorAll('#f-chars .fc img').length === {len(COSTUMES)}", timeout=10_000)
        page.evaluate("document.querySelectorAll('#f-chars img').forEach(i => i.dataset.same = '1')")
        tile = page.locator("#f-chars .fc").nth(2)
        for mark, state in (("✓", "inc"), ("✕", "exc"), ("✓", None)):
            tile.click()
            classes = tile.get_attribute("class").split()
            assert tile.locator(".mark").inner_text() == mark
            assert [c for c in classes if c in ("inc", "exc")] == ([state] if state else [])
        assert page.evaluate("[...document.querySelectorAll('#f-chars img')].every(i => i.dataset.same === '1')")
        page.wait_for_timeout(500)
        # Portraits load lazily, so some first loads come late; none may be asked for twice.
        assert sorted(portrait_requests) == sorted(set(portrait_requests))
