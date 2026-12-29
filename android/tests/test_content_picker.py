"""Exercise Choose content with the real templates and no save or game assets."""

import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import bunker_text
import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"
FAMILIES = ("summons", "record", "variation", "bonus")


@pytest.fixture(scope="module")
def content_picker_templates():
    def row(n, name, summon=True):
        kind = "summon" if summon else "event"
        return {"id": n, "ref": f"/schedule/{kind}/{n}", "art": f"ui/{kind}/{n}.assetbundle", "name": name}

    catalogue = {"summons": [row(10, "Paired Summons"), row(11, "Paid Only: Solo Summons")]}
    for i, family in enumerate(FAMILIES[1:]):
        title = "Japanese 1st Anniversary Once per Day Quest" if family == "bonus" else family
        catalogue[family] = [dict(row(20 + i, title, False), quests=3, levels=["Normal"])]
    choices = {f: {"mode": "all", "ids": []} for f in FAMILIES}
    choices["summons"] = {"mode": "choose", "ids": [10]}
    choices["shops"] = {"record": True, "summons": True}
    env = Environment(loader=FileSystemLoader(str(WEB / "templates")), autoescape=True)
    bunker_text.install(env)
    app = SimpleNamespace(state=SimpleNamespace(desktop_pods=True))
    request_data = SimpleNamespace(app=app, state=SimpleNamespace(visual=True), cookies={"lunar_theme": "dark"})
    template = env.get_template("patcher.html")
    model = {
        "request": request_data,
        "active": "patcher",
        "current": "Custom",
        "calendar": None,
        "start": {},
        "new_design": True,
        "loop_weeks": 1,
        "families": FAMILIES,
        "catalogue": catalogue,
        "choices": choices,
        "choices_known": True,
        "welcome": {
            "user": "7",
            "name": "Test player",
            "active": False,
            "since": 0,
            "end": 1800000000000,
            "manual": False,
            "stamps": 2,
            "packages": [
                {
                    "name": "Fund",
                    "claimed": False,
                    "tiers": [
                        {"name": "30 days", "items": [["Gems", 3000]], "value": "3-30"},
                        {"name": "90 days", "items": [["Gems", 4000]], "value": "3-90"},
                    ],
                },
                {
                    "name": "Gala",
                    "claimed": True,
                    "tiers": [{"name": "280 days", "items": [["Gems", 28000]], "value": "7-280", "selected": True}],
                },
            ],
        },
        "campaigns": [
            {
                "key": "stamina",
                "kind": "stamina",
                "group": "quests",
                "name": "Half stamina",
                "icon": "010301",
                "info": "Half cost",
                "rates": [0, 500],
                "labels": ["Off", "Half cost"],
                "current": 500,
                "default": 500,
            },
            {
                "key": "memoir",
                "kind": "memoir",
                "group": "general",
                "name": "Memoir success",
                "icon": "020203",
                "info": "Memoir bonus",
                "rates": [0, 300, 800],
                "labels": ["Off", "+30 pts", "+80 pts"],
                "current": 0,
                "default": 0,
            },
            {
                "key": "main",
                "kind": "drop",
                "group": "quests",
                "name": "Main Quest drops",
                "icon": "010102",
                "info": "Eligible items",
                "rates": [0, 500, 1000, 1500, 2000],
                "labels": ["Off", "×1.5", "×2", "×2.5", "×3"],
                "current": 500,
                "default": 500,
            },
            {
                "key": "dream",
                "kind": "items",
                "group": "items",
                "name": "Mama's Dream Summons Ticket",
                "icon": "010501",
                "art": [["consumable", 6064]],
                "info": "Karma Stone quest · #6064",
                "rates": [0, 1000],
                "labels": ["Off", "On"],
                "current": 0,
                "default": 0,
            },
        ],
        "configuration": "{}",
        "history": [],
        "presets": [],
        "splits": [],
    }
    html = template.render(**model)
    choices["summons"] = {"mode": "all", "ids": []}
    first_run_html = template.render(**model, summons_pending=True)
    catalogue["summons"].append(
        dict(
            row(12, "Weekly Summons A · Run 2 · 31 Dec 2021"), runLabel="Run 2 · 31 Dec 2021", start=1641002400000, localStart=1640973600000
        )
    )
    catalogue["summons"].append(dict(row(13, "Weekly Summons A · Run 1 · 24 Dec 2021"), earlier=True, runLabel="Run 1 · 24 Dec 2021"))
    catalogue["bonus"][0]["dateLabel"] = "17 Feb 2022"
    catalogue["bonus"].extend(
        [
            dict(row(400020, "Enhancement Quests · Run 1", False), earlier=True, runLabel="Run 1"),
            dict(row(400036, "Enhancement Quests · Run 3", False), runLabel="Run 3"),
        ]
    )
    catalogue["bonus"].append(dict(row(400010, "Countdown Quest", False), jpBonus=True))
    catalogue["record"] = [
        dict(
            row(key, f"Record: The Cage of Reincarnation · Run {number}", False),
            chapter=510,
            earlier=number < 3,
            runLabel=f"Run {number}",
            editions=[{"art": f"ui/{art}.assetbundle", "dates": str(year), "exchange": f"Exchange #{shop}"}],
        )
        for key, number, art, year, shop in ((510, 3, 559, 2023, 6064), (2000510, 2, 982, 2022, 6020), (1000510, 1, 510, 2021, 6008))
    ]
    catalogue["record"].append(dict(row(500, "JP only · Record: The Cage of Reincarnation · #500", False), jpOnly=True))
    catalogue["variation"] = [
        dict(
            row(1000317, "Variation: Puppets Parrah-Noya · Run 1", False),
            chapter=317,
            earlier=True,
            runLabel="Run 1",
            editions=[
                {
                    "art": "ui/317.assetbundle",
                    "dates": "10 Nov 2022 – 11 Dec 2022",
                    "summons": [
                        {
                            "art": f"ui/{i}.assetbundle",
                            "dates": f"{day} Nov 2022 – 13 Dec 2022",
                            "id": i,
                            "ticket": 6029,
                            "name": "Parrah-Noya Bronze Summons Ticket",
                        }
                        for i, day in ((317001, 10), (319001, 17))
                    ],
                }
            ],
        ),
        dict(
            row(317, "Variation: Puppets Parrah-Noya · Run 2", False),
            chapter=317,
            runLabel="Run 2",
            editions=[
                {
                    "art": "ui/324.assetbundle",
                    "dates": "2023",
                    "summons": [{"art": "ui/324001.assetbundle", "dates": "2023", "id": 324001, "name": "Second ticket"}],
                }
            ],
        ),
    ]
    bonus_html = template.render(**model)
    return SimpleNamespace(html=html, first_run_html=first_run_html, bonus_html=bonus_html)


@pytest.fixture
def picker(page_factory, content_picker_templates):
    state = SimpleNamespace(posts=[], errors=[])

    def open_picker(width=1280, height=720, first_run=False, bonus=False, home=False):
        page = page_factory(viewport={"width": width, "height": height})
        page.set_default_timeout(5000)
        state.posts, state.errors = [], []
        page.on("pageerror", lambda error: state.errors.append(str(error)))

        def answer(route):
            url = urlparse(route.request.url)
            if route.request.method == "POST":
                state.posts.append(url.path)
                route.fulfill(status=204)
            elif url.path == "/patcher":
                body = (
                    content_picker_templates.bonus_html
                    if bonus
                    else content_picker_templates.first_run_html
                    if first_run
                    else content_picker_templates.html
                )
                route.fulfill(body=body, content_type="text/html")
            elif url.path.startswith("/static/") and (WEB / url.path[1:]).is_file():
                route.fulfill(path=str(WEB / url.path[1:]))
            elif url.path == "/patcher/content/search":
                route.fulfill(json={"10": {"featured": ["Ada"]}, "11": {"featured": ["Bea"]}})
            elif url.path == "/patcher/content/item":
                family = parse_qs(url.query)["family"][0]
                if family == "summons":
                    route.fulfill(
                        json={
                            "draws": [{"currency": 3, "price": 3000, "n": 10}],
                            "shared": [{"id": 11, "ref": "/schedule/summon/11", "name": "Solo Summons"}],
                        }
                    )
                else:
                    route.fulfill(json={"levels": [{"title": "Normal", "n": 3, "high": 15000, "stamina": 18}]})
            elif route.request.resource_type == "image":
                route.fulfill(content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
            else:
                route.fulfill(status=404, body="")

        page.route("**/*", answer)
        page.goto("http://bunker.test/patcher")
        if home:
            return page
        page.locator("[data-mode=custom]").click()
        page.locator(".co-entry").first.wait_for()
        return page

    state.open = open_picker
    yield state
    assert not getattr(state, "posts", [])
    assert not getattr(state, "errors", [])


class TestContentPicker:
    @pytest.mark.parametrize(("width", "height"), [(1280, 720), (320, 568), (844, 390)])
    def test_welcome_back_confirmation(self, picker, width, height):
        page = picker.open(width, height, home=True)
        loc = page.locator
        loc(".cc-tabs button").last.click()
        loc(".cc-toggle input").first.click()
        loc(".cc-sections button").last.click()
        assert loc(".cc-welcome .p-main").is_disabled()
        loc(".cc-sections button").first.click()
        loc(".co-foot .p-outline").click()
        loc(".cc-sections button").last.click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        loc(".cc-welcome .p-main").click()
        assert "Test player" in loc("dialog[open]").inner_text()
        page.keyboard.press("Escape")
        assert loc(".cc-package").last.is_disabled()
        loc(".cc-package").first.click()
        loc("dialog[open] select").select_option("1")
        assert "4,000" in loc(".cc-rewards").inner_text()
        assert not picker.posts
        page.route("**/patcher/welcome", lambda route: route.fulfill(content_type="text/html", body="<p>Sent</p>"))
        with page.expect_request("**/patcher/welcome") as sending:
            loc("dialog[open] .p-main").click()
        assert parse_qs(sending.value.post_data) == {"user": ["7"], "choice": ["3-90"], "since": ["0"]}

    @pytest.mark.parametrize(("width", "height"), [(1280, 720), (844, 390), (390, 844), (320, 568)])
    def test_campaigns_review_and_submit_separately(self, picker, content_picker_templates, width, height):
        page = picker.open(width, height, home=True)
        loc = page.locator
        loc(".cc-tabs button").last.click()
        loc(".cc-sections button").nth(1).click()
        assert loc(".cc-inspector").evaluate("e => e.parentElement.matches('.cc-list')") == (width <= 760)
        assert loc(".co-foot .p-main").is_disabled()
        loc(".cc-amount button").nth(1).click()
        assert loc(".cc-after strong").inner_text() == "70%"
        loc(".cc-amount button").last.click()
        assert loc(".cc-after strong").inner_text() == "100%"
        loc(".cc-presets button").nth(1).click()
        assert loc(".cc-toggle input:checked").count() == 0
        loc(".cc-presets button").first.click()
        assert loc(".co-foot .p-main").is_disabled()
        loc(".cc-presets button").last.click()
        loc(".cc-tabs button").first.click()
        loc(".cc-tabs button").last.click()
        assert loc(".cc-after strong").inner_text() == "100%"
        loc(".co-foot .p-outline").click()
        assert loc(".co-foot .p-main").is_disabled()
        loc(".cc-sections button").first.click()
        loc(".cc-toggle input").first.click()
        assert loc(".cc-after strong").inner_text() == "15"
        loc(".cc-pick").last.click()
        loc(".cc-amount button").last.click()
        assert loc(".cc-after strong").inner_text() == "×3"
        loc(".cc-controls select").select_option("items")
        loc(".cc-controls input").fill("6064")
        ticket = page.get_by_role("switch", name="Mama's Dream Summons Ticket")
        assert not ticket.is_checked()
        ticket.click()
        assert loc(".cc-value").inner_text() == "On"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        loc(".co-foot .p-main").click()
        assert "Main Quest drops" in loc("dialog[open]").inner_text()
        assert "Mama's Dream Summons Ticket" in loc("dialog[open]").inner_text()
        assert not picker.posts
        page.keyboard.press("Escape")
        loc(".co-foot .p-main").click()
        sent = []

        def applied(route):
            sent.append(parse_qs(route.request.post_data))
            route.fulfill(content_type="text/html", body=content_picker_templates.html)

        page.route("**/patcher/campaigns", applied)
        loc("dialog[open] .p-main").click()
        assert sent == [{"rates": ["stamina=0", "memoir=0", "main=2000", "dream=1000"]}]
        page.goto("http://bunker.test/patcher?message=Applied#campaigns")
        loc(".cc-presets").wait_for()

    @pytest.mark.parametrize(("width", "height"), [(1280, 720), (390, 844), (845, 395)])
    def test_variation_summon_images_and_dates(self, picker, width, height):
        page = picker.open(width=width, height=height, bonus=True)
        page.locator(".co-browse-head .p-tab").nth(2).click()
        page.locator('.co-entry[data-run="1000317"] .co-inspect').click()
        boxes = page.locator(".co-preview-head:visible .co-box")
        assert boxes.count() == 2
        assert "10 Nov 2022" in boxes.first.inner_text()
        assert "319001" in boxes.last.inner_text()
        assert "17 Nov 2022" in boxes.last.inner_text()
        boxes.last.click()
        artwork = page.locator("dialog[open]").last
        assert "Parrah-Noya Bronze Summons Ticket #6029 · #319001 · 17 Nov 2022 – 13 Dec 2022" in artwork.text_content()
        artwork.locator(".co-large.summon img").wait_for()

    def test_release_labels_and_year_filter_use_the_regional_date(self, picker):
        page = picker.open(bonus=True)
        card = page.locator('.co-entry[data-entry="12"] .co-inspect')
        assert card.inner_text().count("Run 2 · 31 Dec 2021") == 1
        page.locator(".co-refine").click()
        page.locator("dialog[open] select[name=year]").select_option("2021")
        page.locator("dialog[open] .p-foot .p-main").click()
        assert page.locator(".co-entry").count() == 1
        assert card.is_visible()
        page.locator(".co-browse-head .p-tab").nth(3).click()
        assert page.locator('.co-entry[data-entry="22"] .co-note').inner_text() == "17 Feb 2022"

    @pytest.mark.parametrize(("tab", "older", "latest"), [(0, 13, 12), (1, 1000510, 510), (2, 1000317, 317), (3, 400020, 400036)])
    def test_only_latest_runs_open_by_default_and_older_runs_stay_selectable(self, picker, tab, older, latest):
        page = picker.open(bonus=True)
        tabs = page.locator(".co-browse-head .p-tab")
        tabs.nth(tab).click()
        old = page.locator(f'.co-entry[data-run="{older}"] input')
        new = page.locator(f'.co-entry[data-run="{latest}"] input')
        assert new.is_checked() and not old.is_checked()
        old.check()
        assert new.is_checked() and old.is_checked()
        new.uncheck()
        tabs.nth((tab + 1) % 4).click()
        tabs.nth(tab).click()
        assert old.is_checked() and not new.is_checked()

    def test_global_record_open_all_excludes_the_japanese_cage(self, picker):
        page = picker.open(bonus=True)
        tabs = page.locator(".co-browse-head .p-tab")
        tabs.nth(1).click()
        option = page.locator('.co-entry[data-entry="500"]')
        assert "JP only" in option.inner_text()
        check = option.locator("input")
        assert not check.is_checked()
        assert page.locator('.co-entry[data-entry="510"]').count() == 3
        first = page.locator('.co-entry[data-run="1000510"]')
        first.locator(".co-inspect").click()
        assert "Exchange #6008" in page.locator(".co-preview-head .co-interval").inner_text()
        assert not first.locator("input").is_checked()
        first.locator("input").check()
        page.locator('.co-entry[data-run="510"] input').uncheck()
        tabs.nth(2).click()
        assert not page.locator('.co-entry[data-run="1000317"] input').is_checked()
        assert page.locator('.co-entry[data-run="317"] input').is_checked()
        page.locator('.co-entry[data-run="1000317"] input').check()
        tabs.nth(1).click()
        assert first.locator("input").is_checked()
        assert not page.locator('.co-entry[data-run="510"] input').is_checked()
        page.locator(".co-direct button").last.click()
        page.locator(".co-direct button").first.click()
        assert page.locator('.co-entry[data-run="510"] input').is_checked()
        assert not first.locator("input").is_checked()
        assert not check.is_checked()
        check.check()
        tabs.first.click()
        tabs.nth(1).click()
        assert check.is_checked()
        page.locator(".co-refine").click()
        page.locator("dialog[open] select[name=japanese]").select_option("only")
        page.locator("dialog[open] .p-foot .p-main").click()
        assert page.locator(".co-entry").get_attribute("data-entry") == "500"

    def test_global_bonus_requires_opt_in_and_survives_navigation(self, picker):
        page = picker.open(bonus=True)
        tabs = page.locator(".co-browse-head .p-tab")
        tabs.nth(3).click()
        option = page.locator(".co-entry").filter(has_text="Countdown Quest")
        assert "JP only" in option.inner_text()
        check = option.locator("input")
        assert not check.is_checked()
        check.check()
        tabs.first.click()
        tabs.nth(3).click()
        assert check.is_checked()
        check.uncheck()
        assert not check.is_checked()

    def test_only_the_dial_keeps_moving_and_honours_pause(self, picker):
        page = picker.open()
        dial = page.locator(".v-ambient > .v-dial-ring")
        motion = page.locator(".v-motion")
        page.locator(".co-back").first.click()
        page.locator(".co-mini").wait_for()
        page.wait_for_function("document.documentElement.classList.contains('v-rest')")
        assert page.locator("html").get_attribute("data-motion") == "on"
        assert page.evaluate("""document.getAnimations().filter(a =>
            a.playState === "running" && a.effect.getTiming().iterations === Infinity)
            .map(a => a.effect.target.classList.contains('v-dial-ring'))""") == [True]
        angle = dial.evaluate("el => getComputedStyle(el).transform")
        page.wait_for_function("m => getComputedStyle(document.querySelector('.v-dial-ring')).transform !== m", arg=angle)
        page.locator("[data-mode=custom]").click()
        page.locator(".co-status-tabs button").nth(1).click()
        assert dial.evaluate("el => getComputedStyle(el).animationPlayState") == "running"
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
        assert page.locator("html").get_attribute("data-motion") == "off"
        assert dial.evaluate("el => getComputedStyle(el).animationPlayState") == "paused"
        offset = page.evaluate("() => -parseFloat(document.documentElement.style.getPropertyValue('--ambient-delay'))")
        assert offset == pytest.approx(phase, abs=1)
        motion.click()
        assert dial.evaluate("el => getComputedStyle(el).animationPlayState") == "running"
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_function("document.querySelector('.v-motion').disabled")
        assert dial.evaluate("el => getComputedStyle(el).animationPlayState") == "paused"
        page.emulate_media(reduced_motion="no-preference")
        page.wait_for_function("!document.querySelector('.v-motion').disabled")
        assert dial.evaluate("el => getComputedStyle(el).animationPlayState") == "running"

    def test_covering_a_webview_pauses_the_dial_independently_of_user_settings(self, picker):
        page = picker.open()
        page.add_init_script("""window.chrome ??= {};
            window.chrome.webview = new EventTarget();
            window.showWebView = visible => chrome.webview.dispatchEvent(new MessageEvent(
                'message', {data:{type:'bunker-visibility', visible}}));""")
        page.reload()
        ring = page.locator(".v-dial-ring")
        play_state = "el => getComputedStyle(el).animationPlayState"
        assert not ring.evaluate("el => {showWebView(false);return el.getAnimations()[0].pending}")
        assert ring.evaluate(play_state) == "paused"
        assert page.locator("html").get_attribute("data-motion") == "on"
        page.evaluate("showWebView(true)")
        assert ring.evaluate(play_state) == "running"
        page.locator(".v-motion").click()
        page.evaluate("showWebView(false);showWebView(true)")
        assert ring.evaluate(play_state) == "paused"

    def test_switching_tabs_keeps_controls_still_and_reuses_art(self, picker):
        page = picker.open()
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
            assert result[0] == result[1]
            assert result[2] and result[3]
        assert first.evaluate("e => e.isConnected")
        assert bar.evaluate("e => e.isConnected")
        tabs.first.press("ArrowRight")
        assert tabs.nth(1).evaluate("b => b === document.activeElement")
        tabs.nth(1).press("Home")
        assert tabs.first.get_attribute("aria-pressed") == "true"

    @pytest.mark.parametrize(
        ("width", "height"),
        [(1280, 720), (845, 395), (390, 844)],
        ids=["1280x720", "845x395", "390x844"],
    )
    def test_card_art_opens_details_with_one_archive_link(self, picker, width, height):
        page = picker.open(width, height)
        loc = page.locator
        for tab, entry in ((0, "11"), (0, "10"), (1, "20"), (2, "21"), (3, "22")):
            loc(".co-browse-head .p-tab").nth(tab).click()
            assert loc(".co-entry .v-archive").count() == 0
            tile = loc(f'.co-entry[data-entry="{entry}"]')
            tick = tile.locator("input")
            initial = tick.is_checked()
            tile.locator(".co-inspect").click()
            link = loc(".co-stamps a.v-archive:visible")
            link.first.wait_for()
            assert link.count() == 1
            kind = "event" if tab else "summon"
            assert f"/schedule/{kind}/{entry}" in link.get_attribute("href")
            assert initial == tick.is_checked()
            if width == 390:
                page.keyboard.press("Escape")
                loc(".co-inspector[open]").wait_for(state="hidden")

    def test_event_table_fits_beside_a_windows_scrollbar(self, picker):
        page = picker.open(854, 480)
        # Headless Chromium normally gives scrollbars no layout width.
        page.add_style_tag(content=".co-work .co-detail {padding-right:16px}")
        page.locator(".co-browse-head .p-tab").nth(1).click()
        table = page.locator(".co-work .co-levels")
        table.wait_for()
        page.evaluate("document.fonts.ready")
        assert table.evaluate("""el => {
            const row = el.rows[1];
            row.cells[0].textContent = "Very hard";
            row.cells[2].textContent = "250,000";
            return el.offsetWidth <= el.parentElement.clientWidth + 1;
        }""")

    def test_landscape_status_tabs_stay_put_when_action_labels_change(self, picker):
        page = picker.open(845, 395)
        page.evaluate("document.fonts.ready")
        tabs = page.locator(".co-status-tabs .p-tab")
        before = tabs.evaluate_all("buttons => buttons.map(b => b.getBoundingClientRect().x)")
        for i in (1, 2, 0):
            tabs.nth(i).click()
            assert before == tabs.evaluate_all("buttons => buttons.map(b => b.getBoundingClientRect().x)")
            assert tabs.nth(i).evaluate("""b => {
              const s = getComputedStyle(b), p = b.parentElement;
              return s.color !== s.backgroundColor && s.transform === 'none' &&
                p.scrollWidth === p.clientWidth && p.scrollHeight === p.clientHeight;
            }""")

    def test_filtered_actions_share_history_and_shop_choices_across_tabs(self, picker):
        page = picker.open()
        loc = page.locator
        tabs = loc(".co-browse-head .p-tab")
        shops = loc(".co-inline-shops input")
        shops.first.uncheck()
        loc(".co-status-tabs .p-tab").nth(2).click()
        loc(".co-direct button").first.click()
        assert loc(".co-entry").count() == 0
        tabs.nth(1).click()
        assert not shops.first.is_checked()
        loc(".co-undo").click()
        tabs.first.click()
        assert loc(".co-entry").get_attribute("data-entry") == "11"
        assert not shops.first.is_checked()
        loc(".co-undo").click()
        tabs.nth(1).click()
        assert shops.first.is_checked()

    def test_filtering_inspecting_and_reviewing_never_apply_changes(self, picker):
        page = picker.open()
        loc = page.locator
        tabs = loc(".co-status-tabs button")
        for i, expected in ((1, 10), (2, 11)):
            tabs.nth(i).click()
            assert loc(".co-entry").get_attribute("data-entry") == str(expected)
        tabs.first.click()
        for name in ("Ada", "Bea"):
            loc(".co-refine").click()
            loc("dialog[open] select[name=featured]").select_option(label=name)
            loc("dialog[open] .p-foot .p-main").click()
            assert loc(".co-entry").count() == 1
        loc(".co-inspect").click()
        loc(".co-offer").first.wait_for()
        assert not loc(".co-entry input").is_checked()
        assert loc(".co-undo").is_disabled()
        loc(".co-entry input").check()
        loc(".co-work>.co-foot .p-main").click()
        assert "#11" in loc(".co-diff-row").inner_text()
        loc(".co-undo").click()
        assert loc(".co-diff-row").count() == 0

    def test_restoring_a_first_run_selection_keeps_unlisted_summons_open(self, picker):
        page = picker.open(first_run=True)
        loc = page.locator
        loc(".co-entry input").first.uncheck()
        loc(".co-work>.co-foot .p-main").click()
        assert "summons list is incomplete" in loc(".co-work").inner_text()
        loc(".co-revert").click()
        assert loc(".co-diff-row").count() == 0
        page.get_by_role("button", name="Advanced", exact=True).click()
        draft = json.loads(loc("textarea:visible").first.input_value())
        assert draft["summons"] == {"mode": "all", "ids": []}

    @pytest.mark.parametrize(
        ("width", "height"),
        [(1280, 720), (960, 540), (844, 390), (667, 375), (390, 844), (320, 568)],
        ids=["1280x720", "960x540", "844x390", "667x375", "390x844", "320x568"],
    )
    def test_art_and_details_fit_all_families(self, picker, width, height):
        page = picker.open()
        loc = page.locator
        page.set_viewport_size({"width": width, "height": height})
        for i in range(len(FAMILIES)):
            loc(".co-browse-head .p-tab").nth(i).click()
            if i:
                grid = loc(".co-picker").bounding_box()
                card = loc(".co-entry").first.bounding_box()
                assert card["y"] + card["height"] <= grid["y"] + grid["height"] + 1
            loc(".co-inspect").first.click()
            pane = "dialog[open]" if width <= 760 else ".co-work"
            loc(pane + (" .co-offer" if i == 0 else " .co-levels")).first.wait_for()
            for selector in (".co-inspect .co-art", pane + " .co-hero .co-art"):
                rect = loc(selector).first.bounding_box()
                assert rect["width"] / rect["height"] == pytest.approx(319 / 162 if i == 0 else 41 / 50, abs=0.03)
            if width <= 760:
                page.keyboard.press("Escape")
                loc("dialog[open]").first.wait_for(state="hidden")
            assert loc(".co-undo").is_disabled()
            assert loc(".co-work>.co-foot").evaluate("e => e.getBoundingClientRect().bottom") <= height + 1
