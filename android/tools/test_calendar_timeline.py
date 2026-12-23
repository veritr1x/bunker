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

    def test_dated_home_summons_match_region_and_art(self):
        template = TABLES["MomBanner"][0]
        rows = [dict(template, MomBannerId=n, DestinationDomainId=gacha, BannerAssetName=asset)
                for n, (gacha, asset) in enumerate([
                    (456, "limited_456"), (80, "limited_80"), (71, "limited_71"),
                    (9000016, "step_up_501001"), (456, "limited_457"),
                ], 1)]
        rows.append(dict(rows[2], EndDatetime=T0))  # parked copy
        rows.append(dict(rows[2], DestinationDomainType=2))
        links = [{"EventQuestLinkId": 7, "DestinationDomainId": 10001, "PossessionId": 11}]
        for region, expected in [([], [456, 71, 9000016]), (links, [80, 71])]:
            with self.subTest(region=region), mock.patch.dict(TABLES, MomBanner=rows, EventQuestLink=region):
                entries = self.of("summon")
                self.assertEqual([e.ref for e in entries], [f"/schedule/summon/{i}" for i in expected])
                self.assertTrue(all((e.start, e.end) == (T0, T0 + 40 * DAY) for e in entries))
                if not region:
                    self.assertEqual(entries[-1].art, cal.summon_art("step_up_501001"))

    def test_jp_calendar_includes_all_dated_offers_without_a_setting(self):
        ids = {194, 415, 456, 457, 486, 494, 506, 534, 554, 576, 586, 587, 595, 596, 600, 601, 602,
               603, 604, 605, 609, 610, 514001, 519001, 522001, 525001, 527001, 533001,
               534001, 539001, 576001}
        rows = [dict(TABLES["MomBanner"][0], DestinationDomainId=i,
                     BannerAssetName=f"step_up_{i}" if i >= 500000 else f"limited_{i}")
                for i in sorted(ids)]
        rows += [dict(rows[0], BannerAssetName="limited_456"), dict(rows[0], EndDatetime=T0),
                 dict(rows[0], StartDatetime=cal.JAPAN.launch - 1), dict(rows[0], EndDatetime=cal.FOREVER)]
        links = [{"EventQuestLinkId": 7, "DestinationDomainId": 10001, "PossessionId": 11}]
        state = {"launch": cal.JAPAN.launch, "loopStart": cal.JAPAN.launch}
        expected = [f"/schedule/summon/{i}" for i in sorted(ids)]
        with mock.patch.dict(TABLES, MomBanner=rows, EventQuestLink=links), mock.patch.object(cal, "peek_state", return_value=state):
            self.assertEqual([e.ref for e in self.of("summon")], expected)
            for old in (False, True):
                for special in (False, True):
                    state.update(extraJpSummons=old, specialJpSummons=special)
                    self.assertEqual([e.ref for e in self.of("summon")], expected)
            state.update(launch=cal.GLOBAL.launch, loopStart=cal.GLOBAL.launch)
            self.assertEqual(self.of("summon"), [])

    def test_newcomer_draw_outlasts_its_home_banner_in_a_later_loop(self):
        shift = 260 * WEEK
        row = dict(TABLES["MomBanner"][0], DestinationDomainId=534, BannerAssetName="limited_534",
                   StartDatetime=1690815600000 + shift, EndDatetime=1691074799000 + shift)
        links = [{"EventQuestLinkId": 7, "DestinationDomainId": 10001, "PossessionId": 11}]
        state = {"launch": cal.JAPAN.launch, "loopStart": cal.JAPAN.launch + shift}
        with mock.patch.dict(TABLES, MomBanner=[row], EventQuestLink=links), mock.patch.object(cal, "peek_state", return_value=state):
            [draw] = self.of("summon")
            self.assertEqual((draw.start, draw.end), (1690815600000 + shift, 1694397599000 + shift))

    def test_home_promotion_with_medal_appears_only_once(self):
        row = dict(TABLES["MomBanner"][0], DestinationDomainId=71, BannerAssetName="limited_71")
        medal = dict(TABLES["GachaMedal"][0], ShopTransitionGachaId=71)
        with mock.patch.dict(TABLES, MomBanner=[row], GachaMedal=[medal]):
            self.assertEqual([e.ref for e in self.of("summon")], ["/schedule/summon/71"])

    def test_shifted_rules_and_regional_aliases(self):
        shift = 260 * WEEK
        projection = cal.calendar_runs.rules()
        self.assertEqual(len(projection["homes"]), 13)
        ads = [dict(TABLES["MomBanner"][0], MomBannerId=home, BannerAssetName=asset,
                    DestinationDomainId=int(ident), StartDatetime=T0 + shift, EndDatetime=T0 + DAY + shift)
               for ident, (home, asset) in projection["homes"].items()]
        for ident in (200001, 200002, 200003):
            ads.append(dict(ads[0], BannerAssetName=f"common_{ident}", DestinationDomainId=ident))
        jp = cal.calendar_runs.schedule({}, ads, True, shift, {})
        for ad in ads:
            self.assertEqual(jp[ad["DestinationDomainId"]],
                             (ad["BannerAssetName"], T0 + shift, T0 + shift + DAY))
        self.assertNotIn(9000011, jp)
        gl = cal.calendar_runs.schedule({510: ("limited_510", 1, 2)}, [], False, shift, {})
        self.assertEqual(gl[510][1:], tuple(ms + shift for ms in projection["notices"]["510"]))
        # Global's box closes 999 ms after its home promotion. JP uses
        # its own home row, including its own opening hour.
        self.assertEqual(gl[200001], ("common_200001", 1692345600000 + shift, 1694419199999 + shift))
        self.assertTrue({42, 411, 491, 492}.issubset(gl))
        self.assertTrue({42, 411, 491, 492}.issubset(jp))

    def test_jp_campaign_placements_replace_inactive_home_and_follow_the_loop(self):
        changeover = 1662688800000
        windows = {
            93: ("limited_93", 1634695200000, changeover),
            9100015: ("limited_15", 1616209200000, 1617159599000),
            9604001: ("step_up_504001", 1639965600000, changeover),
        }
        for offset in (0, 260 * WEEK):
            native = {93: ("limited_93", T0 + offset, T0 + offset)}
            jp = cal.calendar_runs.schedule(native, [], True, offset, {})
            for ident, (asset, start, end) in windows.items():
                self.assertEqual(jp[ident], (asset, start + offset, end + offset))
            # The Lucky Bags have no dated sighting: Everything Open only.
            self.assertFalse({9100125, 9100126, 9100127} & jp.keys())
            gl = cal.calendar_runs.schedule({}, [], False, offset, {})
            self.assertFalse(windows.keys() & gl.keys())

    def test_jp_daily_bridge_only_changes_the_known_october_gap(self):
        import msgpack
        first = [0, 0, 5, 1054, 1633014000000, 1634569199000]
        other = [0, 0, 5, 1055, *first[4:]]
        result = cal.jp_october_daily(msgpack.packb([first, other]))
        self.assertEqual(msgpack.unpackb(result), [[*first[:5], 1635173999000], other])
        self.assertEqual(cal.jp_october_daily(result), result)

    def test_jp_daily_windows_end_at_next_start_and_loop_reset(self):
        import msgpack
        rows = [[2, 1, 5, 2274, 1692284400000, 1708181999000],
                [2, 2, 5, 2284, 1708182000000, 1714456799000],
                [1, 3, 4, 2284, 1708182000000, 1714456799000]]
        data = cal.jp_daily_schedule(msgpack.packb(rows))
        expected = [r[:] for r in rows]
        expected[0][-1] = rows[1][-2]
        expected[1][-1] = cal.JAPAN.launch + cal.JAPAN.weeks * cal.WEEK
        self.assertEqual(msgpack.unpackb(data), expected)
        self.assertEqual(cal.jp_daily_schedule(data), data)

    def test_event_rerun_and_golden_week_titles(self):
        rows = [dict(TABLES["EventQuestChapter"][0], EventQuestChapterId=400015, NameEventQuestTextId=993),
                TABLES["EventQuestChapter"][1]]
        names = lambda kind: {120: "A returning quest", 400015: "Crossover"} if kind == "event_quests" else {}
        with mock.patch.dict(TABLES, EventQuestChapter=rows), mock.patch.object(cal, "names", names):
            self.assertEqual([e.name for e in self.of("event")], ["Golden Week Challenge Quest", "A returning quest"])
        self.assertIn("ui/quest/en/daily_banner/event_daily_banner_1011.assetbundle",
                      cal.banner_paths("ui/quest/en/banner/event_banner_1011.assetbundle"))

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

    def test_golden_week_uses_distinct_posters_when_native_art_is_missing(self):
        import android_runtime
        pattern = "ui/quest/en/banner/event_banner_{}.assetbundle"
        available = cal.available_banners()
        for i in (*range(91101, 91108), 993, 996, 997, 998):
            path = pattern.format(i)
            self.assertTrue(available(path))
            response = cal.calendar_art(path)
            self.assertEqual(response.media_type, "image/png")
            self.assertEqual(response.path.name, f"event_banner_{i}.png")
            self.assertTrue(response.path.read_bytes().startswith(b"\x89PNG"))
        for i in (91100, 91108, 929, 931, 992, 994, 995, 999):
            self.assertFalse(available(pattern.format(i)))
        self.assertFalse(self.calls)
        native = self.dir / "assets/revisions/0/assetbundle" / pattern.format(91101).replace("/en/", "/ja/")
        native.parent.mkdir(parents=True)
        native.write_bytes(b"bundle")
        self.assertEqual(cal.calendar_art(pattern.format(91101)).media_type, "image/png")
        self.assertEqual(len(self.calls), 1)
        with mock.patch.object(android_runtime, "TEXTURE", None):
            self.assertEqual(cal.art_file(pattern.format(91102)).name, "event_banner_91102.png")

    def test_countdown_uses_poster_until_native_art_is_available(self):
        import android_runtime
        from archive.regions import event_campaign
        poster = event_campaign(930)
        path = "ui/quest/en/banner/event_banner_930.assetbundle"
        self.assertTrue(cal.available_banners()(path))
        response = cal.calendar_art(path)
        self.assertEqual((response.path, response.media_type), (poster, "image/png"))
        self.assertTrue(response.path.read_bytes().startswith(b"\x89PNG"))
        self.assertIsNone(cal.campaign_thumb("ui/login_bonus/en/banner/login_bonus_930.assetbundle"))
        with mock.patch.object(android_runtime, "TEXTURE", None):
            self.assertEqual(cal.art_file(path), poster)
        self.assertFalse(self.calls)
        native = self.dir / "assets/revisions/0/assetbundle" / path.replace("/en/", "/ja/")
        native.parent.mkdir(parents=True)
        native.write_bytes(b"bundle")
        self.assertEqual(cal.calendar_art(path).media_type, "image/png")
        self.assertEqual(len(self.calls), 1)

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
        for new_design in (True, False):
            rendered = self.render(calendar, new_design=new_design)
            self.assertNotIn("/patcher/calendar/jp-summons", rendered)
            self.assertIn("/patcher/calendar/view", rendered)
            self.assertIn("/patcher/calendar/speed", rendered)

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
