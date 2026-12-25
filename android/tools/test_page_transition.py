"""How one page gives way to the next (visual.css, appearance.js), in a real browser (headless Chromium).

The pages are documents of their own. The previous one stays whole on screen until the next is painted, and
the next then comes in over it in a fraction of a second. A page with no previous one to come in over, the
first of a visit, arrives the same way. With motion off, pages swap at once as before.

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
  event.viewTransition?.ready.then(() => {{
    window.moves = document.getAnimations().map(a => [a.animationName, a.effect.pseudoElement, a.effect.getTiming().duration]);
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
        # The first page has none before it: its content arrives by itself.
        assert page.evaluate("revealed") == {"transition": False, "arriving": True}
        assert page.evaluate("getComputedStyle(document.querySelector('main')).animationName") == "v-arrive"
        page.click("#next")
        page.wait_for_function("document.querySelector('h1').textContent === 'two' && window.moves")
        assert page.evaluate("revealed") == {"transition": True, "arriving": False}
        # Only the new page moves, for 140 ms; the old one stays as it was underneath.
        assert page.evaluate("moves") == [["v-arrive", "::view-transition-new(root)", 140]]

    def test_motion_off_swaps_at_once(self, site):
        page = site(reduced_motion="reduce")
        assert page.evaluate("revealed") == {"transition": False, "arriving": False}
        page.click("#next")
        page.wait_for_function("document.querySelector('h1').textContent === 'two' && window.moves")
        assert page.evaluate("moves") == []
