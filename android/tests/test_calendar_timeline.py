"""The Schedule page's timeline (android_calendar.py): what each entry links to and shows, with small game tables.

Needs the uv environment.
"""

import json
import re
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import android_calendar as cal
import android_content as content
import android_runtime
import bunker_text
import jinja2
import msgpack
import pytest
from android_patcher import new_design
from archive.regions import event_campaign
from fastapi import HTTPException
from lunar_base.web import config
from starlette.requests import Request

DAY, WEEK = cal.DAY, cal.WEEK
T0 = cal.LAUNCH + 10 * WEEK  # a date inside the service

TABLES = {
    "EventQuestChapter": [
        {"EventQuestChapterId": 120, "StartDatetime": T0, "EndDatetime": T0 + 14 * DAY, "BannerAssetId": 5},
        {"EventQuestChapterId": 120 + cal.COPY_STEP, "StartDatetime": T0 + 30 * DAY, "EndDatetime": T0 + 44 * DAY, "BannerAssetId": 5},
        {"EventQuestChapterId": 130, "StartDatetime": T0, "EndDatetime": T0 + 7 * DAY, "BannerAssetId": 0},
    ],
    "GachaMedal": [{"ShopTransitionGachaId": 46, "ConsumableItemId": 9001, "AutoConvertDatetime": T0 + 60 * DAY}],
    "MomBanner": [
        {
            "MomBannerId": 1,
            "DestinationDomainType": 1,
            "DestinationDomainId": 46,
            "BannerAssetName": "limited_46",
            "StartDatetime": T0,
            "EndDatetime": T0 + 40 * DAY,
        }
    ],
    "Shop": [{"ShopId": 7, "ShopGroupType": 4, "StartDatetime": T0, "EndDatetime": T0 + 90 * DAY}],
    "PvpSeason": [{"PvpSeasonId": 202001, "SeasonStartDatetime": T0, "SeasonEndDatetime": T0 + 28 * DAY}],
}


class TestEntries:
    @pytest.fixture(autouse=True)
    def entries_environment(self, monkeypatch):
        monkeypatch.setattr(cal, "table", lambda name: TABLES.get(name, []))
        monkeypatch.setattr(cal, "names", lambda kind: {})
        monkeypatch.setattr(cal, "history", dict)
        monkeypatch.setattr(cal, "shop_opens_by_price", lambda table: {})

    def of(self, kind):
        return [e for e in cal.entries() if e.kind == kind]

    def test_summon_links_to_its_archive_page_with_its_banner(self):
        [summon] = self.of("summon")
        assert (summon.ref, summon.art) == ("/schedule/summon/46", "ui/gacha/en/limited_46/mom_banner.assetbundle")

    def test_dated_home_summons_match_region_and_art(self, monkeypatch):
        template = TABLES["MomBanner"][0]
        rows = [
            dict(template, MomBannerId=n, DestinationDomainId=gacha, BannerAssetName=asset)
            for n, (gacha, asset) in enumerate(
                [
                    (456, "limited_456"),
                    (80, "limited_80"),
                    (71, "limited_71"),
                    (9000016, "step_up_501001"),
                    (456, "limited_457"),
                ],
                1,
            )
        ]
        rows.append(dict(rows[2], EndDatetime=T0))  # parked copy
        rows.append(dict(rows[2], DestinationDomainType=2))
        links = [{"EventQuestLinkId": 7, "DestinationDomainId": 10001, "PossessionId": 11}]
        for region, expected in [([], [456, 71, 9000016]), (links, [80, 71])]:
            with monkeypatch.context() as patch_tables:
                patch_tables.setitem(TABLES, "MomBanner", rows)
                patch_tables.setitem(TABLES, "EventQuestLink", region)
                entries = self.of("summon")
                assert [e.ref for e in entries] == [f"/schedule/summon/{i}" for i in expected]
                assert all((e.start, e.end) == (T0, T0 + 40 * DAY) for e in entries)
                if not region:
                    assert entries[-1].art == cal.summon_art("step_up_501001")

    def test_jp_calendar_includes_all_dated_offers_without_a_setting(self, monkeypatch):
        ids = {
            194,
            415,
            456,
            457,
            486,
            494,
            506,
            534,
            554,
            576,
            586,
            587,
            595,
            596,
            600,
            601,
            602,
            603,
            604,
            605,
            609,
            610,
            514001,
            519001,
            522001,
            525001,
            527001,
            533001,
            534001,
            539001,
            576001,
        }
        rows = [
            dict(TABLES["MomBanner"][0], DestinationDomainId=i, BannerAssetName=f"step_up_{i}" if i >= 500000 else f"limited_{i}")
            for i in sorted(ids)
        ]
        rows += [
            dict(rows[0], BannerAssetName="limited_456"),
            dict(rows[0], EndDatetime=T0),
            dict(rows[0], StartDatetime=cal.JAPAN.launch - 1),
            dict(rows[0], EndDatetime=cal.FOREVER),
        ]
        links = [{"EventQuestLinkId": 7, "DestinationDomainId": 10001, "PossessionId": 11}]
        state = {"launch": cal.JAPAN.launch, "loopStart": cal.JAPAN.launch}
        expected = [f"/schedule/summon/{i}" for i in sorted(ids)]
        with monkeypatch.context() as patch_cal:
            patch_cal.setitem(TABLES, "MomBanner", rows)
            patch_cal.setitem(TABLES, "EventQuestLink", links)
            patch_cal.setattr(cal, "peek_state", lambda: state)
            assert [e.ref for e in self.of("summon")] == expected
            for old in (False, True):
                for special in (False, True):
                    state.update(extraJpSummons=old, specialJpSummons=special)
                    assert [e.ref for e in self.of("summon")] == expected
            state.update(launch=cal.GLOBAL.launch, loopStart=cal.GLOBAL.launch)
            assert self.of("summon") == []

    def test_newcomer_draw_outlasts_its_home_banner_in_a_later_loop(self, monkeypatch):
        shift = 260 * WEEK
        row = dict(
            TABLES["MomBanner"][0],
            DestinationDomainId=534,
            BannerAssetName="limited_534",
            StartDatetime=1690815600000 + shift,
            EndDatetime=1691074799000 + shift,
        )
        links = [{"EventQuestLinkId": 7, "DestinationDomainId": 10001, "PossessionId": 11}]
        state = {"launch": cal.JAPAN.launch, "loopStart": cal.JAPAN.launch + shift}
        with monkeypatch.context() as patch_cal:
            patch_cal.setitem(TABLES, "MomBanner", [row])
            patch_cal.setitem(TABLES, "EventQuestLink", links)
            patch_cal.setattr(cal, "peek_state", lambda: state)
            [draw] = self.of("summon")
            assert (draw.start, draw.end) == (1690815600000 + shift, 1694397599000 + shift)

    def test_home_promotion_with_medal_appears_only_once(self, monkeypatch):
        row = dict(TABLES["MomBanner"][0], DestinationDomainId=71, BannerAssetName="limited_71")
        medal = dict(TABLES["GachaMedal"][0], ShopTransitionGachaId=71)
        with monkeypatch.context() as patch_tables:
            patch_tables.setitem(TABLES, "MomBanner", [row])
            patch_tables.setitem(TABLES, "GachaMedal", [medal])
            assert [e.ref for e in self.of("summon")] == ["/schedule/summon/71"]

    def test_shifted_rules_and_regional_aliases(self):
        shift = 260 * WEEK
        projection = cal.calendar_runs.rules()
        assert len(projection["homes"]) == 13
        ads = [
            dict(
                TABLES["MomBanner"][0],
                MomBannerId=home,
                BannerAssetName=asset,
                DestinationDomainId=int(ident),
                StartDatetime=T0 + shift,
                EndDatetime=T0 + DAY + shift,
            )
            for ident, (home, asset) in projection["homes"].items()
        ]
        for ident in (200001, 200002, 200003):
            ads.append(dict(ads[0], BannerAssetName=f"common_{ident}", DestinationDomainId=ident))
        jp = cal.calendar_runs.schedule({}, ads, True, shift, {})
        for ad in ads:
            assert jp[ad["DestinationDomainId"]] == (ad["BannerAssetName"], T0 + shift, T0 + shift + DAY)
        assert 9000011 not in jp
        gl = cal.calendar_runs.schedule({510: ("limited_510", 1, 2)}, [], False, shift, {})
        assert gl[510][1:] == tuple(ms + shift for ms in projection["notices"]["510"])
        # Global's box closes 999 ms after its home promotion. JP uses
        # its own home row, including its own opening hour.
        assert gl[200001] == ("common_200001", 1692345600000 + shift, 1694419199999 + shift)
        assert {42, 411, 491, 492}.issubset(gl)
        assert {42, 411, 491, 492}.issubset(jp)

    def test_mamas_choice_runs_follow_both_calendars(self):
        for jp in (False, True):
            for shift in (0, 260 * WEEK):
                runs = cal.calendar_runs.schedule({}, [], jp, shift, {})
                assert runs[970010] == ("confirm_weapon", 1660788000000 + shift, 1662861599000 + shift)
                assert runs[970011] == ("confirm_weapon", 1666058400000 + shift, 1668736799000 + shift)
                assert 970009 not in runs  # permanent ticket draw
        assert cal.calendar_runs.run_title(970010, cal.t).startswith("Happy Home · ")
        assert cal.calendar_runs.run_title(970011, cal.t).startswith("The Sun and the Moon · ")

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
                assert jp[ident] == (asset, start + offset, end + offset)
            # The Grab Bags have no dated sighting: Everything Open only.
            assert not ({9100125, 9100126, 9100127} & jp.keys())
            gl = cal.calendar_runs.schedule({}, [], False, offset, {})
            assert not (windows.keys() & gl.keys())

    def test_jp_daily_bridge_only_changes_the_known_october_gap(self):
        first = [0, 0, 5, 1054, 1633014000000, 1634569199000]
        other = [0, 0, 5, 1055, *first[4:]]
        result = cal.jp_october_daily(msgpack.packb([first, other]))
        assert msgpack.unpackb(result) == [[*first[:5], 1635173999000], other]
        assert cal.jp_october_daily(result) == result

    def test_jp_daily_windows_end_at_next_start_and_loop_reset(self):
        rows = [
            [2, 1, 5, 2274, 1692284400000, 1708181999000],
            [2, 2, 5, 2284, 1708182000000, 1714456799000],
            [1, 3, 4, 2284, 1708182000000, 1714456799000],
        ]
        data = cal.jp_daily_schedule(msgpack.packb(rows))
        expected = [r[:] for r in rows]
        expected[0][-1] = rows[1][-2]
        expected[1][-1] = cal.JAPAN.launch + cal.JAPAN.weeks * cal.WEEK
        assert msgpack.unpackb(data) == expected
        assert cal.jp_daily_schedule(data) == data

    def test_event_rerun_and_golden_week_titles(self, monkeypatch):
        rows = [dict(TABLES["EventQuestChapter"][0], EventQuestChapterId=400015, NameEventQuestTextId=993), TABLES["EventQuestChapter"][1]]
        names = lambda kind: {120: "A returning quest", 400015: "Crossover"} if kind == "event_quests" else {}
        with monkeypatch.context() as patch_cal:
            patch_cal.setitem(TABLES, "EventQuestChapter", rows)
            patch_cal.setattr(cal, "names", names)
            assert [e.name for e in self.of("event")] == ["Golden Week Challenge Quest", "A returning quest"]
        assert "ui/quest/en/daily_banner/event_daily_banner_1011.assetbundle" in cal.banner_paths(
            "ui/quest/en/banner/event_banner_1011.assetbundle"
        )

    def test_event_rerun_links_to_the_original_chapter(self):
        runs = [e for e in self.of("event") if e.ref == "/schedule/event/120"]
        assert len(runs) == 2
        assert all(e.art == "ui/quest/en/banner/event_banner_005.assetbundle" for e in runs)

    def test_event_without_banner_has_no_art(self):
        [event] = [e for e in self.of("event") if e.ref == "/schedule/event/130"]
        assert event.art == ""

    def test_shops_and_arena_link_to_their_archive_pages_without_inventing_art(self):
        (shop,) = self.of("shop")
        (arena,) = self.of("arena")
        assert (shop.ref, shop.art) == ("/schedule/shop/7", "")
        assert (arena.ref, arena.art) == ("/schedule?tab=other&group=arena", "")

    def test_event_dates_come_from_the_loop_data_not_the_history(self, monkeypatch):
        # The loop's game data already holds every restored run (moved into the loop);
        # the history file's original dates (2023 here) must not come back.
        lost = {"m_event_quest_chapter": {"rows": {"120": [[cal.LAUNCH + 85 * WEEK, cal.LAUNCH + 87 * WEEK]]}}}
        monkeypatch.setattr(cal, "history", lambda: lost)
        runs = sorted((e.start, e.end) for e in self.of("event") if e.ref == "/schedule/event/120")
        assert runs == [(T0, T0 + 14 * DAY), (T0 + 30 * DAY, T0 + 44 * DAY)]

    def test_entries_still_unpack_as_four_fields_first(self):
        kind, _name, start, end, *_ = self.of("arena")[0]
        assert (kind, start, end) == ("arena", T0, T0 + 28 * DAY)


E = cal.Entry
ART = "ui/gacha/en/limited_46/mom_banner.assetbundle"


class TestTimeline:
    @pytest.fixture(autouse=True)
    def timeline_state(self):
        self.state = {"loop": 1, "loopStart": cal.LAUNCH + 200 * WEEK}
        self.now = self.state["loopStart"] + 20 * WEEK

    def items(self):
        n = self.now
        return [
            E("arena", "Season 1", n - 3 * DAY, n + 20 * DAY),
            E("summon", "Vol. 2", n - 5 * DAY, n + 25 * DAY, "/schedule/summon/46", ART),
            E("summon", "Gone", n - 30 * DAY, n - 8 * DAY, "/schedule/summon/45"),
            E("summon", None, n + 10 * DAY, n + 40 * DAY, "/schedule/summon/50"),
            E("event", "Far off", n + 93 * DAY, n + 100 * DAY),
            E("shop", "Medal Exchange", n - 400 * DAY, n + 600 * DAY),
            E("event", "Cage", n - 2 * DAY, n + 2 * DAY, "/schedule/event/120"),
            E("pass", "Mission pass, month 1", n - DAY, n + DAY),
            E("hunt", "Subjugation Battle 1", n - DAY, n + DAY),
        ]

    def test_window_is_a_week_back_and_three_months_ahead(self):
        t = cal.timeline(self.state, [], self.now)
        assert (t["now"], t["from"], t["to"]) == (self.now, self.now - 7 * DAY, self.now + 92 * DAY)

    def test_window_stops_at_loop_end(self):
        now = cal.loop_end(self.state) - 10 * DAY
        assert cal.timeline(self.state, [], now)["to"] == cal.loop_end(self.state)

    def test_only_items_in_the_window_and_kinds_in_order(self):
        rows = cal.timeline(self.state, self.items(), self.now)["rows"]
        assert [(r["kind"], r["label"]) for r in rows] == [
            ("summon", "Summons"),
            ("event", "Events"),
            ("shop", "Shops"),
            ("arena", "Arena"),
        ]
        names = [i["name"] for r in rows for i in r["items"]]
        assert sorted(names) == sorted(["Vol. 2", "Summon", "Cage", "Medal Exchange", "Season 1"])

    def test_long_bar_keeps_its_dates(self):
        [shop] = cal.timeline(self.state, self.items(), self.now)["rows"][2]["items"]
        assert (shop["start"], shop["end"]) == (self.now - 400 * DAY, self.now + 600 * DAY)

    def test_soon_is_open_items_ending_within_a_week_soonest_first(self):
        n = self.now
        items = [
            E("event", "B", n - DAY, n + 7 * DAY - 1),
            E("event", "A", n - DAY, n + 2 * DAY),
            E("event", "Later", n - DAY, n + 8 * DAY),
            E("event", "Upcoming", n + DAY, n + 3 * DAY),
        ]
        assert [i["name"] for i in cal.timeline(self.state, items, n)["soon"]] == ["A", "B"]

    def test_original_dates_move_everything(self):
        plain = cal.timeline(self.state, self.items(), self.now)
        shift = self.state["loopStart"] - cal.LAUNCH
        moved = cal.timeline(dict(self.state, originalDates=True), self.items(), self.now)
        assert (moved["now"], moved["from"], moved["to"]) == (plain["now"] - shift, plain["from"] - shift, plain["to"] - shift)
        plain_items = [i for r in plain["rows"] for i in r["items"]] + plain["soon"]
        moved_items = [i for r in moved["rows"] for i in r["items"]] + moved["soon"]
        for a, b in zip(plain_items, moved_items, strict=False):
            assert (b["start"], b["end"]) == (a["start"] - shift, a["end"] - shift)

    def test_no_end_after_the_loop(self):
        # Content the game data never closes (a 2099 placeholder) has no end, not "26388d left".
        tower = E("event", "Abyss Tower", self.now - 400 * DAY, cal.loop_end(self.state) + DAY)
        [item] = cal.timeline(self.state, [tower], self.now)["rows"][1]["items"]
        assert item["end"] is None
        assert cal.timeline(self.state, [tower], self.now)["soon"] == []

    def test_unnamed_items_take_their_kind(self):
        summons = cal.timeline(self.state, self.items(), self.now)["rows"][0]["items"]
        assert "Summon" in [i["name"] for i in summons]

    def test_art_is_a_pod_programs_url(self):
        summons = cal.timeline(self.state, self.items(), self.now)["rows"][0]["items"]
        vol2 = next(i for i in summons if i["name"] == "Vol. 2")
        assert vol2["kind"] == "summon"
        assert (vol2["art"], vol2["ref"]) == ("/patcher/calendar/art?path=" + ART, "/schedule/summon/46")
        assert next(i for i in summons if i["name"] == "Summon")["art"] == ""


class TestArt:
    @pytest.fixture(autouse=True)
    def art_environment(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        bundle = self.dir / "assets/revisions/0/assetbundle" / ART
        bundle.parent.mkdir(parents=True)
        bundle.write_bytes(b"bundle")
        (self.dir / "saves").mkdir()
        self.calls = []

        def decode(source, target, size):
            self.calls.append((source, size))
            Path(target).write_bytes(b"\x89PNG")
            return ""

        monkeypatch.setattr(config, "ASSETS_DIR", self.dir / "assets")
        monkeypatch.setattr(config, "DATA_DIR", self.dir / "tools")
        monkeypatch.setattr(android_runtime, "TEXTURE", decode)
        try:
            yield
        finally:
            self._tmp.cleanup()

    def test_art_is_decoded_once_into_pod_programs_cache(self):
        first, second = cal.art_file(ART), cal.art_file(ART)
        assert first == second
        assert first.read_bytes() == b"\x89PNG"
        assert self.dir / "tools" / "art" in first.parents
        assert len(self.calls) == 1
        assert self.calls[0][1] == 360

    def test_missing_campaign_uses_only_its_notice_thumbnail(self, monkeypatch):
        path = ART.replace("limited_46", "limited_30")
        notices = self.dir / "notices"
        notices.mkdir()
        apk = self.dir / "game.apk"
        (notices / "source.txt").write_text(f"{apk}\nassets/notices/\n", encoding="utf-8")
        thumb = "b" * 64
        embedded = self.dir / "romfs" / "notices.zip"
        embedded.parent.mkdir()
        for pack, prefix in ((apk, "assets/notices/"), (notices / "notices.zip", ""), (embedded, "")):
            payload = b"RIFF0000WEBP" + pack.name.encode()
            if pack == embedded:
                monkeypatch.setattr(config, "NOTICE_PACK", embedded, raising=False)
                payload += b"-embedded"
            with zipfile.ZipFile(pack, "w") as z:
                z.writestr(
                    prefix + "notices.json",
                    json.dumps({"jpOnly": [{"asset": "limited_30", "thumb": thumb}, {"asset": "limited_70", "thumb": "c" * 64}]}),
                )
                z.writestr(prefix + f"img/{thumb}.webp", payload)
            assert cal.campaign_thumb(path) == payload
            assert cal.campaign_thumb(path.replace("limited_30", "limited_70")) is None
            assert cal.campaign_thumb(path.replace("limited_30", "../limited_30")) is None
            for art in (path, path.replace("mom_banner", "banner")):
                response = cal.calendar_art(art)
                assert (response.media_type, response.body) == ("image/webp", payload)
            assert self.calls == []

    @pytest.mark.parametrize(("rerun", "original"), [(518, 503), (529, 508), (533, 513)])
    def test_record_rerun_poster_precedes_first_run_but_not_native_art(self, rerun, original, monkeypatch):
        root = self.dir / "assets/revisions/0/assetbundle"
        path = cal.event_poster_path(rerun)
        assert path == f"ui/quest/ja/banner/event_banner_{rerun}.assetbundle"
        for lang in ("en", "ja"):
            first = root / f"ui/quest/{lang}/banner/event_banner_{original}.assetbundle"
            first.parent.mkdir(parents=True)
            first.write_bytes(b"first run")
        assert cal.available_banners()(path)
        for route in (path, path.replace("/ja/", "/en/")):
            assert cal.calendar_art(route).path == cal.event_campaign(rerun)
        with monkeypatch.context() as no_decoder:
            no_decoder.setattr(android_runtime, "TEXTURE", None)
            assert cal.art_file(path) == cal.event_campaign(rerun)
        assert not self.calls
        (root / path).write_bytes(b"original rerun")
        assert cal.art_file(path) != cal.event_campaign(rerun)
        assert len(self.calls) == 1

    def test_golden_week_uses_distinct_posters_when_native_art_is_missing(self, monkeypatch):
        pattern = "ui/quest/en/banner/event_banner_{}.assetbundle"
        available = cal.available_banners()
        for i in (*range(91101, 91108), 993, 996, 997, 998):
            path = pattern.format(i)
            assert available(path)
            response = cal.calendar_art(path)
            assert response.media_type == "image/png"
            assert response.path.name == f"event_banner_{i}.png"
            assert response.path.read_bytes().startswith(b"\x89PNG")
        for i in (91100, 91108, 929, 931, 992, 994, 995, 999):
            assert not available(pattern.format(i))
        assert not self.calls
        native = self.dir / "assets/revisions/0/assetbundle" / pattern.format(91101).replace("/en/", "/ja/")
        native.parent.mkdir(parents=True)
        native.write_bytes(b"bundle")
        assert cal.calendar_art(pattern.format(91101)).media_type == "image/png"
        assert len(self.calls) == 1
        with monkeypatch.context() as patch_texture:
            patch_texture.setattr(android_runtime, "TEXTURE", None)
            assert cal.art_file(pattern.format(91102)).name == "event_banner_91102.png"

    def test_countdown_uses_poster_until_native_art_is_available(self, monkeypatch):
        poster = event_campaign(930)
        path = "ui/quest/en/banner/event_banner_930.assetbundle"
        assert cal.available_banners()(path)
        response = cal.calendar_art(path)
        assert (response.path, response.media_type) == (poster, "image/png")
        assert response.path.read_bytes().startswith(b"\x89PNG")
        assert cal.campaign_thumb("ui/login_bonus/en/banner/login_bonus_930.assetbundle") is None
        with monkeypatch.context() as patch_texture:
            patch_texture.setattr(android_runtime, "TEXTURE", None)
            assert cal.art_file(path) == poster
        assert not self.calls
        native = self.dir / "assets/revisions/0/assetbundle" / path.replace("/en/", "/ja/")
        native.parent.mkdir(parents=True)
        native.write_bytes(b"bundle")
        assert cal.calendar_art(path).media_type == "image/png"
        assert len(self.calls) == 1

    def test_no_decoder_means_no_art(self, monkeypatch):
        monkeypatch.setattr(android_runtime, "TEXTURE", None)
        with pytest.raises(FileNotFoundError):
            cal.art_file(ART)

    def test_paths_outside_the_game_files_are_refused(self):
        for path in ("../../saves/game.db", "ui/x.png", "ui/gacha/en/missing/mom_banner.assetbundle"):
            with pytest.raises(FileNotFoundError):
                cal.art_file(path)
        assert self.calls == []

    def test_route_answers_404_without_art(self):
        route = next(r for r in cal.router.routes if r.path == "/patcher/calendar/art")
        assert route.methods == {"GET"}
        ok = route.endpoint(ART)
        assert (ok.media_type, Path(ok.path).read_bytes()) == ("image/png", b"\x89PNG")
        with pytest.raises(HTTPException) as refused:
            route.endpoint("../../saves/game.db")
        assert refused.value.status_code == 404


class TestPage:
    TEMPLATES = Path(__file__).resolve().parents[2] / "overlays/python/web/templates"

    @pytest.fixture
    def render_page(self):
        def render(calendar, new_design=False):
            env = jinja2.Environment(loader=jinja2.FileSystemLoader(self.TEMPLATES), autoescape=True)
            bunker_text.install(env)
            return env.get_template("patcher.html").render(
                request=None,
                active="patcher",
                current="x",
                presets=[],
                splits=[],
                new_design=new_design,
                choices=content.everything(),
                choices_known=True,
                loop_weeks=cal.LOOP_WEEKS,
                catalogue={k: [] for k, _, _ in content.FAMILIES},
                configuration="",
                history=[],
                calendar=calendar,
                start={"day": "d", "original": "o", "ends": "e"},
            )

        return render

    def test_the_schedule_shows_the_timeline_instead_of_open_now(self, render_page):
        state = {"loop": 1, "loopStart": cal.LAUNCH + 200 * WEEK}
        now = state["loopStart"] + 20 * WEEK
        data = cal.timeline(state, TestTimeline.items(type("T", (), {"now": now})()), now)
        calendar = {
            "loop": 1,
            "week": 21,
            "weeks": 144,
            "today": "t",
            "original": "o",
            "ends": "e",
            "progress": 10,
            "speed": "1",
            "originalDates": False,
            "timeline": data,
        }
        html = render_page(calendar)
        visual = render_page(calendar, new_design=True)
        attrs = f' data-week="{calendar["week"]}" data-weeks="{calendar["weeks"]}" data-loop="{calendar["loop"]}"'
        assert attrs in visual
        # The visual picker keeps its catalogue available while the calendar
        # runs. Both layouts must still receive the very same timeline.
        meta = re.search(r'<script type="application/json" id="content-meta">(.*?)</script>\n', visual, re.DOTALL)
        assert meta is not None
        assert json.loads(meta.group(1))["weeks"] == cal.LOOP_WEEKS
        shared = visual.replace(attrs, "", 1).replace(meta.group(0), "", 1)
        assert re.sub(r"\n+", "\n", shared) == re.sub(r"\n+", "\n", html)
        assert 'action="/patcher/new-day"' not in html
        found = re.search(r'<script type="application/json" id="timeline-data">(.*?)</script>', html, re.DOTALL)
        assert found is not None
        assert json.loads(found.group(1)) == data
        assert "Open now" not in html
        for design in (True, False):
            rendered = render_page(calendar, new_design=design)
            assert "/patcher/calendar/jp-summons" not in rendered
            assert "/patcher/calendar/view" in rendered
            assert "/patcher/calendar/speed" in rendered

    def test_calendar_off_has_no_timeline(self, render_page):
        assert "timeline-data" not in render_page(None)

    def test_choosing_the_calendar_hides_the_presets(self, render_page):
        html = render_page(None)
        assert 'id="content-modes"' not in html
        assert 'id="custom-content"' not in html
        assert html.index('action="/patcher/new-day"') < html.index('name="schedule"')
        radios = re.findall(r'<input type="radio" name="schedule"[^>]*>', html)
        assert len(radios) == 2
        assert 'onchange="schedule(false)"' in radios[0]
        assert 'onchange="schedule(true)"' in radios[1]
        assert "document.getElementById('presets').hidden = calendar" in html
        assert "document.getElementById('turn-on').hidden = !calendar" in html

    def test_new_design_by_default_with_classic_opt_out(self):
        state = SimpleNamespace()

        def visit(cookie):
            return new_design(Request({"type": "http", "app": SimpleNamespace(state=state), "headers": [(b"cookie", cookie)]}))

        assert visit(b"")
        assert not visit(b"lunar_design=classic")
        assert not visit(b"lunar_design=unknown")
        assert visit(b"lunar_design=new")
        # Desktop sessions can span a change in the launcher. The current
        # host preference wins over any cookies left by another view.
        state.new_design = lambda: True
        assert visit(b"")
        state.new_design = lambda: False
        assert not visit(b"lunar_design=new")

    def test_new_design_starts_with_three_content_modes(self, render_page):
        html = render_page(None, new_design=True)
        assert html.index('id="content-modes"') < html.index('id="presets"')
        assert html.index('id="content-modes"') < html.index('action="/patcher/new-day"')
        modes = re.findall(r'<input type="radio" name="schedule" value="(\w+)"', html)
        assert modes == ["all", "custom", "calendar"]
        assert 'document.getElementById("presets").hidden = calendar' in html
        assert 'document.getElementById("turn-on").hidden = !calendar' in html
        assert 'action="/patcher/calendar/on"' in html
        assert 'action="/patcher/apply"' in html
        assert html.count("<i></i>") == cal.LOOP_WEEKS


class TestFilters:
    """Hidden rows are kept beside Pod Programs' other settings: iOS keeps no page storage between sessions."""

    @pytest.fixture(autouse=True)
    def filters_environment(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        monkeypatch.setattr(config, "DATA_DIR", self.dir)
        try:
            yield
        finally:
            self._tmp.cleanup()

    def test_nothing_hidden_at_first(self):
        assert cal.timeline_hidden() == []

    def test_hidden_rows_are_remembered(self):
        cal.set_timeline_hidden(["shop", "arena"])
        assert cal.timeline_hidden() == ["shop", "arena"]

    def test_unknown_kinds_and_a_broken_file_are_ignored(self):
        cal.set_timeline_hidden(["shop", "pass", "nonsense"])
        assert cal.timeline_hidden() == ["shop"]
        (self.dir / "timeline.json").write_text("{not json")
        assert cal.timeline_hidden() == []

    def test_route_saves_the_choice(self):
        route = next(r for r in cal.router.routes if r.path == "/patcher/calendar/timeline")
        assert route.methods == {"POST"}
        assert route.endpoint("event,arena").status_code == 204
        assert cal.timeline_hidden() == ["event", "arena"]

    def test_the_page_gets_the_hidden_rows(self, monkeypatch):
        cal.set_timeline_hidden(["arena"])
        state = {"loop": 1, "loopStart": cal.LAUNCH + 200 * WEEK}
        now = state["loopStart"] + WEEK
        monkeypatch.setattr(cal, "game_now", lambda s, real=None: now)
        monkeypatch.setattr(cal, "entries", list)
        assert cal.context(state)["timeline"]["hidden"] == ["arena"]
