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

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"
FAMILIES = ("summons", "record", "variation", "bonus")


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
        catalogue["bonus"].append(dict(row(400010, "Countdown Quest", False), jpBonus=True))
        cls.bonus_html = template.render(**model)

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

    def test_global_bonus_requires_opt_in_and_survives_navigation(self):
        self.html = self.bonus_html
        page = self.page()
        tabs = page.locator(".co-browse-head .p-tab")
        tabs.nth(3).click()
        option = page.locator(".co-entry").filter(has_text="Countdown Quest")
        self.assertIn("JP only", option.inner_text())
        check = option.locator("input")
        self.assertFalse(check.is_checked())
        check.check()
        tabs.first.click()
        tabs.nth(3).click()
        self.assertTrue(check.is_checked())
        check.uncheck()
        self.assertFalse(check.is_checked())

    def test_only_the_dial_keeps_moving_and_honours_pause(self):
        page = self.page()
        dial = page.locator(".v-ambient > .v-dial-ring")
        motion = page.locator(".v-motion")
        page.locator(".co-back").first.click()
        page.locator(".co-mini").wait_for()
        page.wait_for_function("document.documentElement.classList.contains('v-rest')")
        self.assertEqual(page.locator("html").get_attribute("data-motion"), "on")
        self.assertEqual(page.evaluate("""document.getAnimations().filter(a =>
            a.playState === "running" && a.effect.getTiming().iterations === Infinity)
            .map(a => a.effect.target.classList.contains('v-dial-ring'))"""), [True])
        angle = dial.evaluate("el => getComputedStyle(el).transform")
        page.wait_for_function("m => getComputedStyle(document.querySelector('.v-dial-ring')).transform !== m", arg=angle)
        page.locator("[data-mode=custom]").click()
        page.locator(".co-status-tabs button").nth(1).click()
        self.assertEqual(dial.evaluate("el => getComputedStyle(el).animationPlayState"), "running")
        motion.click()
        page.wait_for_function("document.querySelector('.v-dial-ring').getAnimations()[0].playState === 'paused'")
        phase = dial.evaluate("""async el => {
            const ring = el.getAnimations()[0];
            await ring.ready;
            return (ring.currentTime - ring.effect.getTiming().delay) % 136000;
        }""")
        # Pause keeps the angle across a fresh document, including the first frame.
        page.reload()
        page.locator(".co-mini").wait_for()
        self.assertEqual(page.locator("html").get_attribute("data-motion"), "off")
        self.assertEqual(dial.evaluate("el => getComputedStyle(el).animationPlayState"), "paused")
        offset = page.evaluate("() => -parseFloat(document.documentElement.style.getPropertyValue('--ambient-delay'))")
        self.assertAlmostEqual(offset, phase, delta=1)
        motion.click()
        self.assertEqual(dial.evaluate("el => getComputedStyle(el).animationPlayState"), "running")
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_function("document.querySelector('.v-motion').disabled")
        self.assertEqual(dial.evaluate("el => getComputedStyle(el).animationPlayState"), "paused")
        page.emulate_media(reduced_motion="no-preference")
        page.wait_for_function("!document.querySelector('.v-motion').disabled")
        self.assertEqual(dial.evaluate("el => getComputedStyle(el).animationPlayState"), "running")

    def test_covering_a_webview_pauses_the_dial_independently_of_user_settings(self):
        page = self.page()
        page.add_init_script("""window.chrome ??= {};
            window.chrome.webview = new EventTarget();
            window.showWebView = visible => chrome.webview.dispatchEvent(new MessageEvent(
                'message', {data:{type:'bunker-visibility', visible}}));""")
        page.reload()
        ring = page.locator(".v-dial-ring")
        play_state = "el => getComputedStyle(el).animationPlayState"
        self.assertFalse(ring.evaluate("el => {showWebView(false);return el.getAnimations()[0].pending}"))
        self.assertEqual(ring.evaluate(play_state), "paused")
        self.assertEqual(page.locator("html").get_attribute("data-motion"), "on")
        page.evaluate("showWebView(true)")
        self.assertEqual(ring.evaluate(play_state), "running")
        page.locator(".v-motion").click()
        page.evaluate("showWebView(false);showWebView(true)")
        self.assertEqual(ring.evaluate(play_state), "paused")

    def test_switching_tabs_keeps_controls_still_and_reuses_art(self):
        page = self.page()
        page.evaluate("document.documentElement.dataset.theme='light'")
        page.evaluate("document.fonts.ready")
        selector = ".co-browse-head .p-tab"
        tabs = page.locator(selector)
        first = page.locator(".co-entry img").first.element_handle()
        bar = page.locator(".co-browse-head").element_handle()
        for i in (1, 2, 3, 0):
            result = tabs.nth(i).evaluate("""async button => {
              const rect = b => {
                const {x,y,width,height} = b.getBoundingClientRect();
                return [x,y,width,height];
              };
              const before = rect(button);
              button.click();
              await new Promise(requestAnimationFrame);
              const selected = document.querySelector('.co-browse-head .p-tab[aria-pressed=true]');
              const progress = getComputedStyle(selected, '::before');
              const line = getComputedStyle(selected, '::after');
              return [before,rect(selected),button===selected,
                parseFloat(progress.bottom)>=parseFloat(line.bottom)+parseFloat(line.height)];
            }""")
            self.assertEqual(result[0], result[1])
            self.assertTrue(result[2] and result[3])
        self.assertTrue(first.evaluate("e => e.isConnected"))
        self.assertTrue(bar.evaluate("e => e.isConnected"))
        tabs.first.press("ArrowRight")
        self.assertTrue(tabs.nth(1).evaluate("b => b === document.activeElement"))
        tabs.nth(1).press("Home")
        self.assertEqual(tabs.first.get_attribute("aria-pressed"), "true")

    def test_card_art_opens_details_with_one_archive_link(self):
        for width, height in ((1280, 720), (845, 395), (390, 844)):
            with self.subTest(width=width):
                page = self.page(width, height)
                loc = page.locator
                for tab, entry in ((0, "11"), (0, "10"), (1, "20"), (2, "21"), (3, "22")):
                    loc(".co-browse-head .p-tab").nth(tab).click()
                    self.assertEqual(loc(".co-entry .v-archive").count(), 0)
                    tile = loc(f'.co-entry[data-entry="{entry}"]')
                    tick = tile.locator("input")
                    initial = tick.is_checked()
                    tile.locator(".co-inspect").click()
                    link = loc(".co-stamps a.v-archive:visible")
                    link.first.wait_for()
                    self.assertEqual(link.count(), 1)
                    kind = "event" if tab else "summon"
                    self.assertIn(f"/schedule/{kind}/{entry}", link.get_attribute("href"))
                    self.assertEqual(initial, tick.is_checked())
                    if width == 390:
                        page.keyboard.press("Escape")
                        loc(".co-inspector[open]").wait_for(state="hidden")

    def test_event_table_fits_beside_a_windows_scrollbar(self):
        page = self.page(854, 480)
        # Headless Chromium normally gives scrollbars no layout width.
        page.add_style_tag(content=".co-work .co-detail {padding-right:16px}")
        page.locator(".co-browse-head .p-tab").nth(1).click()
        table = page.locator(".co-work .co-levels")
        table.wait_for()
        page.evaluate("document.fonts.ready")
        self.assertTrue(table.evaluate("""el => {
            const row = el.rows[1];
            row.cells[0].textContent = "Very hard";
            row.cells[2].textContent = "250,000";
            return el.offsetWidth <= el.parentElement.clientWidth + 1;
        }"""))

    def test_landscape_status_tabs_stay_put_when_action_labels_change(self):
        page = self.page(845, 395)
        page.evaluate("document.fonts.ready")
        tabs = page.locator(".co-status-tabs .p-tab")
        before = tabs.evaluate_all("buttons => buttons.map(b => b.getBoundingClientRect().x)")
        for i in (1, 2, 0):
            tabs.nth(i).click()
            self.assertEqual(before, tabs.evaluate_all("buttons => buttons.map(b => b.getBoundingClientRect().x)"))
            self.assertTrue(tabs.nth(i).evaluate("""b => {
              const s = getComputedStyle(b), p = b.parentElement;
              return s.color !== s.backgroundColor && s.transform === 'none' &&
                p.scrollWidth === p.clientWidth && p.scrollHeight === p.clientHeight;
            }"""))

    def test_filtered_actions_share_history_and_shop_choices_across_tabs(self):
        page = self.page()
        loc = page.locator
        tabs = loc(".co-browse-head .p-tab")
        shops = loc(".co-inline-shops input")
        shops.first.uncheck()
        loc(".co-status-tabs .p-tab").nth(2).click()
        loc(".co-direct button").first.click()
        self.assertEqual(loc(".co-entry").count(), 0)
        tabs.nth(1).click()
        self.assertFalse(shops.first.is_checked())
        loc(".co-undo").click()
        tabs.first.click()
        self.assertEqual(loc(".co-entry").get_attribute("data-entry"), "11")
        self.assertFalse(shops.first.is_checked())
        loc(".co-undo").click()
        tabs.nth(1).click()
        self.assertTrue(shops.first.is_checked())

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
