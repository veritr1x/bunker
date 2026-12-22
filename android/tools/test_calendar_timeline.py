#!/usr/bin/env python3
"""The Schedule page's timeline (android_calendar.py): what each entry links to
and shows, with small game tables. Needs the uv environment."""
from pathlib import Path
import sys, unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
import android_calendar as cal  # noqa: E402

DAY, WEEK = cal.DAY, cal.WEEK
T0 = cal.LAUNCH + 10 * WEEK  # a date inside the service

TABLES = {
    "EventQuestChapter": [
        {"EventQuestChapterId": 120, "StartDatetime": T0, "EndDatetime": T0 + 14 * DAY, "BannerAssetId": 5},
        {"EventQuestChapterId": 120 + cal.COPY_STEP, "StartDatetime": T0 + 30 * DAY, "EndDatetime": T0 + 44 * DAY, "BannerAssetId": 5},
        {"EventQuestChapterId": 130, "StartDatetime": T0, "EndDatetime": T0 + 7 * DAY, "BannerAssetId": 0},
    ],
    "GachaMedal": [{"ShopTransitionGachaId": 46, "ConsumableItemId": 9001, "AutoConvertDatetime": T0 + 60 * DAY}],
    "MomBanner": [{"MomBannerId": 1, "DestinationDomainType": 1, "DestinationDomainId": 46, "BannerAssetName": "limited_46",
                   "StartDatetime": T0, "EndDatetime": T0 + 40 * DAY}],
    "Shop": [{"ShopId": 7, "ShopGroupType": 4, "StartDatetime": T0, "EndDatetime": T0 + 90 * DAY}],
    "PvpSeason": [{"PvpSeasonId": 202001, "SeasonStartDatetime": T0, "SeasonEndDatetime": T0 + 28 * DAY}],
}


class Entries(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(cal, "table", lambda name: TABLES.get(name, [])),
                        mock.patch.object(cal, "names", lambda kind: {}),
                        mock.patch.object(cal, "history", lambda: {}),
                        mock.patch.object(cal, "shop_opens_by_price", lambda table: {})]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def of(self, kind):
        return [e for e in cal.entries() if e.kind == kind]

    def test_summon_links_to_its_archive_page_with_its_banner(self):
        [summon] = self.of("summon")
        self.assertEqual((summon.ref, summon.art), ("/schedule/summon/46", "ui/gacha/en/limited_46/mom_banner.assetbundle"))

    def test_event_rerun_links_to_the_original_chapter(self):
        runs = [e for e in self.of("event") if e.ref == "/schedule/event/120"]
        self.assertEqual(len(runs), 2)
        self.assertTrue(all(e.art == "ui/quest/en/banner/event_banner_005.assetbundle" for e in runs))

    def test_event_without_banner_has_no_art(self):
        [event] = [e for e in self.of("event") if e.ref == "/schedule/event/130"]
        self.assertEqual(event.art, "")

    def test_shops_and_arena_link_to_their_archive_pages_without_inventing_art(self):
        shop, = self.of("shop")
        arena, = self.of("arena")
        self.assertEqual((shop.ref, shop.art), ("/schedule/shop/7", ""))
        self.assertEqual((arena.ref, arena.art), ("/schedule?tab=other&group=arena", ""))

    def test_event_dates_come_from_the_loop_data_not_the_history(self):
        # The loop's game data already holds every restored run (moved into the loop);
        # the history file's original dates (2023 here) must not come back.
        lost = {"m_event_quest_chapter": {"rows": {"120": [[cal.LAUNCH + 85 * WEEK, cal.LAUNCH + 87 * WEEK]]}}}
        with mock.patch.object(cal, "history", lambda: lost):
            runs = sorted((e.start, e.end) for e in self.of("event") if e.ref == "/schedule/event/120")
        self.assertEqual(runs, [(T0, T0 + 14 * DAY), (T0 + 30 * DAY, T0 + 44 * DAY)])

    def test_entries_still_unpack_as_four_fields_first(self):
        kind, name, start, end, *_ = self.of("arena")[0]
        self.assertEqual((kind, start, end), ("arena", T0, T0 + 28 * DAY))


E = cal.Entry
ART = "ui/gacha/en/limited_46/mom_banner.assetbundle"


class Timeline(unittest.TestCase):
    def setUp(self):
        self.state = {"loop": 1, "loopStart": cal.LAUNCH + 200 * WEEK}
        self.now = self.state["loopStart"] + 20 * WEEK

    def items(self):
        n = self.now
        return [E("arena", "Season 1", n - 3 * DAY, n + 20 * DAY),
                E("summon", "Vol. 2", n - 5 * DAY, n + 25 * DAY, "/schedule/summon/46", ART),
                E("summon", "Gone", n - 30 * DAY, n - 8 * DAY, "/schedule/summon/45"),
                E("summon", None, n + 10 * DAY, n + 40 * DAY, "/schedule/summon/50"),
                E("event", "Far off", n + 93 * DAY, n + 100 * DAY),
                E("shop", "Medal Exchange", n - 400 * DAY, n + 600 * DAY),
                E("event", "Cage", n - 2 * DAY, n + 2 * DAY, "/schedule/event/120"),
                E("pass", "Mission pass, month 1", n - DAY, n + DAY),
                E("hunt", "Subjugation Battle 1", n - DAY, n + DAY)]

    def test_window_is_a_week_back_and_three_months_ahead(self):
        t = cal.timeline(self.state, [], self.now)
        self.assertEqual((t["now"], t["from"], t["to"]), (self.now, self.now - 7 * DAY, self.now + 92 * DAY))

    def test_window_stops_at_loop_end(self):
        now = cal.loop_end(self.state) - 10 * DAY
        self.assertEqual(cal.timeline(self.state, [], now)["to"], cal.loop_end(self.state))

    def test_only_items_in_the_window_and_kinds_in_order(self):
        rows = cal.timeline(self.state, self.items(), self.now)["rows"]
        self.assertEqual([(r["kind"], r["label"]) for r in rows],
                         [("summon", "Summons"), ("event", "Events"), ("shop", "Shops"), ("arena", "Arena")])
        names = [i["name"] for r in rows for i in r["items"]]
        self.assertEqual(sorted(names), sorted(["Vol. 2", "Summon", "Cage", "Medal Exchange", "Season 1"]))

    def test_long_bar_keeps_its_dates(self):
        [shop] = cal.timeline(self.state, self.items(), self.now)["rows"][2]["items"]
        self.assertEqual((shop["start"], shop["end"]), (self.now - 400 * DAY, self.now + 600 * DAY))

    def test_soon_is_open_items_ending_within_a_week_soonest_first(self):
        n = self.now
        items = [E("event", "B", n - DAY, n + 7 * DAY - 1), E("event", "A", n - DAY, n + 2 * DAY),
                 E("event", "Later", n - DAY, n + 8 * DAY), E("event", "Upcoming", n + DAY, n + 3 * DAY)]
        self.assertEqual([i["name"] for i in cal.timeline(self.state, items, n)["soon"]], ["A", "B"])

    def test_original_dates_move_everything(self):
        plain = cal.timeline(self.state, self.items(), self.now)
        shift = self.state["loopStart"] - cal.LAUNCH
        moved = cal.timeline(dict(self.state, originalDates=True), self.items(), self.now)
        self.assertEqual((moved["now"], moved["from"], moved["to"]), (plain["now"] - shift, plain["from"] - shift, plain["to"] - shift))
        for a, b in zip([i for r in plain["rows"] for i in r["items"]] + plain["soon"],
                        [i for r in moved["rows"] for i in r["items"]] + moved["soon"]):
            self.assertEqual((b["start"], b["end"]), (a["start"] - shift, a["end"] - shift))

    def test_no_end_after_the_loop(self):
        # Content the game data never closes (a 2099 placeholder) has no end, not "26388d left".
        tower = E("event", "Abyss Tower", self.now - 400 * DAY, cal.loop_end(self.state) + DAY)
        [item] = cal.timeline(self.state, [tower], self.now)["rows"][1]["items"]
        self.assertIsNone(item["end"])
        self.assertEqual(cal.timeline(self.state, [tower], self.now)["soon"], [])

    def test_unnamed_items_take_their_kind(self):
        summons = cal.timeline(self.state, self.items(), self.now)["rows"][0]["items"]
        self.assertIn("Summon", [i["name"] for i in summons])

    def test_art_is_a_pod_programs_url(self):
        summons = cal.timeline(self.state, self.items(), self.now)["rows"][0]["items"]
        vol2 = next(i for i in summons if i["name"] == "Vol. 2")
        self.assertEqual(vol2["kind"], "summon")
        self.assertEqual((vol2["art"], vol2["ref"]), ("/patcher/calendar/art?path=" + ART, "/schedule/summon/46"))
        self.assertEqual(next(i for i in summons if i["name"] == "Summon")["art"], "")


class Art(unittest.TestCase):
    def setUp(self):
        import tempfile
        import android_runtime
        from web import config
        self.dir = Path(tempfile.mkdtemp())
        bundle = self.dir / "assets/revisions/0/assetbundle" / ART
        bundle.parent.mkdir(parents=True)
        bundle.write_bytes(b"bundle")
        (self.dir / "saves").mkdir()
        self.calls = []

        def decode(source, target, size):
            self.calls.append((source, size))
            Path(target).write_bytes(b"\x89PNG")
            return ""
        self.patches = [mock.patch.object(config, "ASSETS_DIR", self.dir / "assets"),
                        mock.patch.object(config, "DATA_DIR", self.dir / "tools"),
                        mock.patch.object(android_runtime, "TEXTURE", decode)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def test_art_is_decoded_once_into_pod_programs_cache(self):
        first, second = cal.art_file(ART), cal.art_file(ART)
        self.assertEqual(first, second)
        self.assertEqual(first.read_bytes(), b"\x89PNG")
        self.assertIn(self.dir / "tools" / "art", first.parents)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][1], 360)

    def test_missing_campaign_uses_only_its_notice_thumbnail(self):
        import json
        import zipfile
        path = ART.replace("limited_46", "limited_30")
        notices = self.dir / "notices"
        notices.mkdir()
        apk = self.dir / "game.apk"
        (notices / "source.txt").write_text(f"{apk}\nassets/notices/\n", encoding="utf-8")
        thumb = "b" * 64
        for pack, prefix in ((apk, "assets/notices/"), (notices / "notices.zip", "")):
            payload = b"RIFF0000WEBP" + pack.name.encode()
            with zipfile.ZipFile(pack, "w") as z:
                z.writestr(prefix + "notices.json", json.dumps({"jpOnly": [
                    {"asset": "limited_30", "thumb": thumb}, {"asset": "limited_70", "thumb": "c" * 64}]}))
                z.writestr(prefix + f"img/{thumb}.webp", payload)
            self.assertEqual(cal.campaign_thumb(path), payload)
            self.assertIsNone(cal.campaign_thumb(path.replace("limited_30", "limited_70")))
            self.assertIsNone(cal.campaign_thumb(path.replace("limited_30", "../limited_30")))
            for art in (path, path.replace("mom_banner", "banner")):
                response = cal.calendar_art(art)
                self.assertEqual((response.media_type, response.body), ("image/webp", payload))
            self.assertEqual(self.calls, [])

    def test_no_decoder_means_no_art(self):
        import android_runtime
        with mock.patch.object(android_runtime, "TEXTURE", None):
            with self.assertRaises(FileNotFoundError):
                cal.art_file(ART)

    def test_paths_outside_the_game_files_are_refused(self):
        for path in ("../../saves/game.db", "ui/x.png", "ui/gacha/en/missing/mom_banner.assetbundle"):
            with self.assertRaises(FileNotFoundError):
                cal.art_file(path)
        self.assertEqual(self.calls, [])

    def test_route_answers_404_without_art(self):
        from fastapi import HTTPException
        route = next(r for r in cal.router.routes if r.path == "/patcher/calendar/art")
        self.assertEqual(route.methods, {"GET"})
        ok = route.endpoint(ART)
        self.assertEqual((ok.media_type, Path(ok.path).read_bytes()), ("image/png", b"\x89PNG"))
        with self.assertRaises(HTTPException) as refused:
            route.endpoint("../../saves/game.db")
        self.assertEqual(refused.exception.status_code, 404)


class Page(unittest.TestCase):
    TEMPLATES = Path(__file__).resolve().parents[2] / "overlays/python/web/templates"

    def render(self, calendar, new_design=False):
        import jinja2
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(self.TEMPLATES), autoescape=True)
        import bunker_text
        bunker_text.install(env)
        import android_content as content
        return env.get_template("patcher.html").render(request=None, active="patcher", current="x", presets=[], splits=[], new_design=new_design,
                                                       choices=content.everything(), choices_known=True, loop_weeks=cal.LOOP_WEEKS,
                                                       catalogue={k: [] for k, _, _ in content.FAMILIES},
                                                       configuration="", history=[], calendar=calendar,
                                                       start={"day": "d", "original": "o", "ends": "e"})

    def test_the_schedule_shows_the_timeline_instead_of_open_now(self):
        import json, re
        state = {"loop": 1, "loopStart": cal.LAUNCH + 200 * WEEK}
        now = state["loopStart"] + 20 * WEEK
        data = cal.timeline(state, Timeline.items(type("T", (), {"now": now})()), now)
        calendar = {"loop": 1, "week": 21, "weeks": 144, "today": "t", "original": "o", "ends": "e", "progress": 10,
                    "speed": "1", "originalDates": False, "timeline": data}
        html = self.render(calendar)
        visual = self.render(calendar, new_design=True)
        attrs = f' data-week="{calendar["week"]}" data-weeks="{calendar["weeks"]}" data-loop="{calendar["loop"]}"'
        self.assertIn(attrs, visual)
        # The visual picker keeps its catalogue available while the calendar
        # runs. Both layouts must still receive the very same timeline.
        meta = re.search(r'<script type="application/json" id="content-meta">(.*?)</script>\n', visual, re.S)
        self.assertIsNotNone(meta)
        self.assertEqual(json.loads(meta.group(1))["weeks"], cal.LOOP_WEEKS)
        shared = visual.replace(attrs, "", 1).replace(meta.group(0), "", 1)
        self.assertEqual(re.sub(r"\n+", "\n", shared), re.sub(r"\n+", "\n", html))
        self.assertNotIn('action="/patcher/new-day"', html)
        found = re.search(r'<script type="application/json" id="timeline-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(found)
        self.assertEqual(json.loads(found.group(1)), data)
        self.assertNotIn("Open now", html)

    def test_calendar_off_has_no_timeline(self):
        self.assertNotIn("timeline-data", self.render(None))

    def test_choosing_the_calendar_hides_the_presets(self):
        import re
        html = self.render(None)
        self.assertNotIn('id="content-modes"', html)
        self.assertNotIn('id="custom-content"', html)
        self.assertLess(html.index('action="/patcher/new-day"'), html.index('name="schedule"'))
        radios = re.findall(r'<input type="radio" name="schedule"[^>]*>', html)
        self.assertEqual(len(radios), 2)
        self.assertIn('onchange="schedule(false)"', radios[0])
        self.assertIn('onchange="schedule(true)"', radios[1])
        self.assertIn("document.getElementById('presets').hidden = calendar", html)
        self.assertIn("document.getElementById('turn-on').hidden = !calendar", html)

    def test_new_design_by_default_with_classic_opt_out(self):
        from types import SimpleNamespace
        from starlette.requests import Request
        from android_patcher import new_design
        state = SimpleNamespace()
        def visit(cookie):
            return new_design(Request({"type": "http", "app": SimpleNamespace(state=state),
                                       "headers": [(b"cookie", cookie)]}))
        self.assertTrue(visit(b""))
        self.assertFalse(visit(b"lunar_design=classic"))
        self.assertFalse(visit(b"lunar_design=unknown"))
        self.assertTrue(visit(b"lunar_design=new"))
        # Desktop sessions can span a change in the launcher. The current
        # host preference wins over any cookies left by another view.
        state.new_design = lambda: True
        self.assertTrue(visit(b""))
        state.new_design = lambda: False
        self.assertFalse(visit(b"lunar_design=new"))

    def test_new_design_starts_with_three_content_modes(self):
        import re
        html = self.render(None, new_design=True)
        self.assertLess(html.index('id="content-modes"'), html.index('id="presets"'))
        self.assertLess(html.index('id="content-modes"'), html.index('action="/patcher/new-day"'))
        modes = re.findall(r'<input type="radio" name="schedule" value="(\w+)"', html)
        self.assertEqual(modes, ["all", "custom", "calendar"])
        self.assertIn('document.getElementById("presets").hidden = calendar', html)
        self.assertIn('document.getElementById("turn-on").hidden = !calendar', html)
        self.assertIn('action="/patcher/calendar/on"', html)
        self.assertIn('action="/patcher/apply"', html)
        self.assertEqual(html.count("<i></i>"), cal.LOOP_WEEKS)


class Filters(unittest.TestCase):
    """Hidden rows are kept beside Pod Programs' other settings: iOS keeps no page storage between sessions."""
    def setUp(self):
        import tempfile
        from web import config
        self.dir = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(config, "DATA_DIR", self.dir)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_nothing_hidden_at_first(self):
        self.assertEqual(cal.timeline_hidden(), [])

    def test_hidden_rows_are_remembered(self):
        cal.set_timeline_hidden(["shop", "arena"])
        self.assertEqual(cal.timeline_hidden(), ["shop", "arena"])

    def test_unknown_kinds_and_a_broken_file_are_ignored(self):
        cal.set_timeline_hidden(["shop", "pass", "nonsense"])
        self.assertEqual(cal.timeline_hidden(), ["shop"])
        (self.dir / "timeline.json").write_text("{not json")
        self.assertEqual(cal.timeline_hidden(), [])

    def test_route_saves_the_choice(self):
        route = next(r for r in cal.router.routes if r.path == "/patcher/calendar/timeline")
        self.assertEqual(route.methods, {"POST"})
        self.assertEqual(route.endpoint("event,arena").status_code, 204)
        self.assertEqual(cal.timeline_hidden(), ["event", "arena"])

    def test_the_page_gets_the_hidden_rows(self):
        cal.set_timeline_hidden(["arena"])
        state = {"loop": 1, "loopStart": cal.LAUNCH + 200 * WEEK}
        now = state["loopStart"] + WEEK
        with mock.patch.object(cal, "game_now", lambda s, real=None: now), mock.patch.object(cal, "entries", lambda: []):
            self.assertEqual(cal.context(state)["timeline"]["hidden"], ["arena"])


if __name__ == "__main__":
    unittest.main()
