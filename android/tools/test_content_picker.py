"""Exercise Choose content with the real templates and no save or game assets."""
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
import json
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
FAMILIES = ("summons", "record", "variation", "bonus")


@unittest.skipIf(Environment is None, "needs scripts/requirements-web-tests.txt")
class ContentPicker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
        import bunker_text

        def row(n, name, summon=True):
            kind = "summon" if summon else "event"
            return dict(id=n, ref=f"/schedule/{kind}/{n}", art=f"ui/{kind}/{n}.assetbundle", name=name)

        catalogue = {"summons": [row(10, "Paired Summons"), row(11, "Paid Only: Solo Summons")]}
        for i, family in enumerate(FAMILIES[1:]):
            title = "Japanese 1st Anniversary Once per Day Quest" if family == "bonus" else family
            catalogue[family] = [dict(row(20 + i, title, False), quests=3, levels=["Normal"])]
        choices = {f: {"mode": "all", "ids": []} for f in FAMILIES}
        choices["summons"] = {"mode": "choose", "ids": [10]}
        choices["shops"] = {"record": True, "summons": True}
        env = Environment(loader=FileSystemLoader(str(WEB / "templates")))
        bunker_text.install(env)
        app = SimpleNamespace(state=SimpleNamespace(desktop_pods=True))
        request = SimpleNamespace(app=app, state=SimpleNamespace(visual=True), cookies={"lunar_theme": "dark"})
        template = env.get_template("patcher.html")
        model = dict(
            request=request, active="patcher", current="Custom", calendar=None, start={}, new_design=True,
            loop_weeks=1, families=FAMILIES, catalogue=catalogue, choices=choices, choices_known=True,
            configuration="{}", history=[], presets=[], splits=[])
        cls.html = template.render(**model)
        choices["summons"] = {"mode": "all", "ids": []}
        cls.first_run_html = template.render(**model, summons_pending=True)

    def page(self, width=1280, height=720, first_run=False):
        page = isolated_page(self, viewport={"width": width, "height": height})
        page.set_default_timeout(5000)
        self.posts, self.errors = [], []
        page.on("pageerror", lambda error: self.errors.append(str(error)))

        def answer(route):
            url = urlparse(route.request.url)
            if route.request.method == "POST":
                self.posts.append(url.path)
                route.fulfill(status=204)
            elif url.path == "/patcher":
                route.fulfill(body=self.first_run_html if first_run else self.html, content_type="text/html")
            elif url.path.startswith("/static/") and (WEB / url.path[1:]).is_file():
                route.fulfill(path=str(WEB / url.path[1:]))
            elif url.path == "/patcher/content/search":
                route.fulfill(json={"10": {"featured": ["Ada"]}, "11": {"featured": ["Bea"]}})
            elif url.path == "/patcher/content/item":
                family = parse_qs(url.query)["family"][0]
                if family == "summons":
                    route.fulfill(json={"draws": [{"currency": 3, "price": 3000, "n": 10}],
                                        "shared": [{"id": 11, "ref": "/schedule/summon/11", "name": "Solo Summons"}]})
                else:
                    route.fulfill(json={"levels": [{"title": "Normal", "n": 3, "high": 15000, "stamina": 18}]})
            elif route.request.resource_type == "image":
                route.fulfill(content_type="image/svg+xml",
                              body='<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
            else:
                route.fulfill(status=404, body="")

        page.route("**/*", answer)
        page.goto("http://bunker.test/patcher")
        page.locator("[data-mode=custom]").click()
        page.locator(".co-entry").first.wait_for()
        return page

    def tearDown(self):
        self.assertFalse(getattr(self, "posts", []))
        self.assertFalse(getattr(self, "errors", []))

    def test_filtering_inspecting_and_reviewing_never_apply_changes(self):
        page = self.page()
        loc = page.locator
        tabs = loc(".co-status-tabs button")
        for i, expected in ((1, 10), (2, 11)):
            tabs.nth(i).click()
            self.assertEqual(loc(".co-entry").get_attribute("data-entry"), str(expected))
        tabs.first.click()
        for name in ("Ada", "Bea"):
            loc(".co-refine").click()
            loc("dialog[open] select[name=featured]").select_option(label=name)
            loc("dialog[open] .p-foot .p-main").click()
            self.assertEqual(loc(".co-entry").count(), 1)
        loc(".co-inspect").click()
        loc(".co-offer").first.wait_for()
        self.assertFalse(loc(".co-entry input").is_checked())
        self.assertTrue(loc(".co-undo").is_disabled())
        loc(".co-entry input").check()
        loc(".co-work>.co-foot .p-main").click()
        self.assertIn("#11", loc(".co-diff-row").inner_text())
        loc(".co-undo").click()
        self.assertEqual(loc(".co-diff-row").count(), 0)

    def test_restoring_a_first_run_selection_keeps_unlisted_summons_open(self):
        page = self.page(first_run=True)
        loc = page.locator
        loc(".co-entry input").first.uncheck()
        loc(".co-work>.co-foot .p-main").click()
        self.assertIn("summons list is incomplete", loc(".co-work").inner_text())
        loc(".co-revert").click()
        self.assertEqual(loc(".co-diff-row").count(), 0)
        page.get_by_role("button", name="Advanced", exact=True).click()
        draft = json.loads(loc("textarea:visible").first.input_value())
        self.assertEqual(draft["summons"], {"mode": "all", "ids": []})

    def test_art_and_details_fit_all_families(self):
        page = self.page()
        loc = page.locator
        for width, height in ((1280, 720), (960, 540), (844, 390), (667, 375), (390, 844), (320, 568)):
            page.set_viewport_size({"width": width, "height": height})
            for i, family in enumerate(FAMILIES):
                with self.subTest(width=width, family=family):
                    loc(".co-browse-head .p-tab").nth(i).click()
                    if i:
                        grid = loc(".co-picker").bounding_box()
                        card = loc(".co-entry").first.bounding_box()
                        self.assertLessEqual(card["y"] + card["height"], grid["y"] + grid["height"] + 1)
                    loc(".co-inspect").first.click()
                    pane = "dialog[open]" if width <= 760 else ".co-work"
                    loc(pane + (" .co-offer" if i == 0 else " .co-levels")).first.wait_for()
                    for selector in (".co-inspect .co-art", pane + " .co-hero .co-art"):
                        rect = loc(selector).first.bounding_box()
                        self.assertAlmostEqual(rect["width"] / rect["height"], 319 / 162 if i == 0 else 41 / 50, delta=0.03)
                    if width <= 760:
                        page.keyboard.press("Escape")
                        loc("dialog[open]").first.wait_for(state="hidden")
                    self.assertTrue(loc(".co-undo").is_disabled())
                    self.assertLessEqual(loc(".co-work>.co-foot").evaluate("e => e.getBoundingClientRect().bottom"), height + 1)
