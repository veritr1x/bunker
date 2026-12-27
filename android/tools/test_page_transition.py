"""How one page gives way to the next (visual.css, appearance.js), in a real browser (headless Chromium).

The pages are documents of their own. The previous one stays whole on screen until the next is painted, and
what the next holds under its header then comes in, in a fraction of a second: from the right, or from the
left when it is the page gone back to. The first page of a visit arrives the same way. The page moves
itself and can be used at once: a view transition that moved it took every click until it ended. With
motion off, pages swap at once as before.

Needs a browser; skipped without one.
"""

from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "overlays/python/web/static"
SITE = "http://bunker.test"
PAGE = """<!doctype html><html data-design="new"><head><meta name="color-scheme" content="dark">
<script>{appearance}</script>
<script>
addEventListener("pagereveal", event => {{
  window.revealed = {{transition: !!event.viewTransition, arriving: document.documentElement.classList.contains("v-arriving")}};
  requestAnimationFrame(() => {{
    window.moves = document.getAnimations().map(a => [
      a.animationName, a.effect.target.localName, a.effect.pseudoElement, a.effect.getTiming().duration, a.effect.getKeyframes()[0].translate]);
  }});
}});
</script>
<style>{css}</style></head>
<body><main><h1>{name}</h1><a id="next" href="/{other}">next</a></main></body></html>"""


class TestPageTransition:
    @pytest.fixture
    def site(self, page_factory):
        css = (STATIC / "css/visual.css").read_text(encoding="utf-8")
        appearance = (STATIC / "js/appearance.js").read_text(encoding="utf-8")

        def open_site(**options):
            page = page_factory(viewport={"width": 1280, "height": 720}, **options)

            def serve(route):
                name = route.request.url.rsplit("/", 1)[1] or "one"
                other = "two" if name == "one" else "one"
                body = PAGE.format(appearance=appearance, css=css, name=name, other=other)
                route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)

            page.route(SITE + "/**", serve)
            page.goto(SITE + "/one")
            page.wait_for_function("window.revealed")
            return page

        return open_site

    def test_next_page_comes_in_over_the_previous_one(self, site):
        page = site()
        # The first page has none before it, and arrives as the others do.
        assert page.evaluate("revealed") == {"transition": False, "arriving": True}
        assert page.evaluate("getComputedStyle(document.querySelector('main')).animationName") == "v-arrive"
        page.click("#next")
        page.wait_for_function("document.querySelector('h1').textContent === 'two' && window.moves")
        # The previous page was held until this one was painted; nothing of the transition itself moves.
        assert page.evaluate("revealed") == {"transition": True, "arriving": True}
        # Only what the new page holds moves, for 220 ms and from the right.
        assert page.evaluate("moves") == [["v-arrive", "main", None, 220, "16px"]]
        assert page.evaluate("document.documentElement.dataset.arrive || ''") == ""

    def test_page_gone_back_to_comes_in_from_the_left(self, site):
        page = site()
        page.click("#next")
        page.wait_for_function("document.querySelector('h1').textContent === 'two' && window.moves")
        page.evaluate("history.back()")
        page.wait_for_function("document.querySelector('h1').textContent === 'one' && window.moves")
        assert page.evaluate("[moves[0][4], document.documentElement.dataset.arrive]") == ["-16px", "back"]
        # A link up to the page this one is under goes back too, as a program's Back to the list does.
        page.goto(SITE + "/one/deeper")
        page.wait_for_function("window.revealed")
        page.evaluate("location.assign('/one')")
        page.wait_for_function("document.querySelector('h1').textContent === 'one' && window.moves")
        assert page.evaluate("[moves[0][4], document.documentElement.dataset.arrive]") == ["-16px", "back"]

    def test_page_takes_a_click_while_it_arrives(self, site):
        # Back pressed as soon as a page appeared did nothing: the transition's picture of the page took the click.
        page = site()
        page.click("#next")
        page.wait_for_function("document.querySelector('h1').textContent === 'two' && window.moves")
        assert page.evaluate("document.querySelector('main').getAnimations().length") == 1  # still arriving
        box = page.locator("#next").bounding_box()
        assert page.evaluate("([x, y]) => document.elementFromPoint(x, y).id", [box["x"] + 2, box["y"] + 2]) == "next"
        page.mouse.click(box["x"] + 2, box["y"] + 2)
        page.wait_for_function("document.querySelector('h1').textContent === 'one'")

    def test_motion_off_swaps_at_once(self, site):
        page = site(reduced_motion="reduce")
        assert page.evaluate("revealed") == {"transition": False, "arriving": False}
        page.click("#next")
        page.wait_for_function("document.querySelector('h1').textContent === 'two' && window.moves")
        assert page.evaluate("moves") == []
