"""Pod Programs › Content's choices (android_content): All, None or chosen summons and events, turned into the patcher's lists.

Needs the uv environment.
"""

import csv
import json
import sys
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import android_content as content
import android_patcher as ap
import bunker_content as bc
import msgpack
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lunar_base.web import config
from patcher.patch_masterdata import open_premium_shops, parse_id_list, tower_payments
from test_presets import CHAPTERS, CONFIG, MEDAL_TABLES


def lists(arguments):
    """{flag: set of IDs} for the ID-list flags."""
    out = {}
    for flag in ("--event-quests", "--banners", "--exchange-shops", "--premium-shops"):
        out[flag] = set(parse_id_list(arguments[arguments.index(flag) + 1]))
    return out


def at(year, month, day):
    return int(datetime(year, month, day, 10, tzinfo=UTC).timestamp() * 1000)


class TestTables:
    """The game data's tables and the save folder, in a temporary folder."""

    @pytest.fixture(autouse=True)
    def tables_environment(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            (self.dir / "EntityMEventQuestChapterTable.json").write_text(json.dumps(CHAPTERS))
            for name, rows in MEDAL_TABLES.items():
                (self.dir / f"EntityM{name}Table.json").write_text(json.dumps(rows))
            monkeypatch.setattr(config, "MASTERDATA_DIR", self.dir, raising=False)
            self.save = self.dir / "save"
            self.save.mkdir()
            monkeypatch.setattr(config, "GAME_DB_PATH", self.save / "game.db", raising=False)
            yield
        finally:
            self._tmp.cleanup()

    def build(self, choices):
        return lists(content.arguments(content.normal(choices, CONFIG), CONFIG))


class TestChoices(TestTables):
    @pytest.mark.parametrize(("marker", "region"), [(32, "global"), (27, "jp")])
    def test_record_labels_follow_the_title_across_chapters(self, marker, region, monkeypatch):
        monkeypatch.setattr(config, "NAMES_DIR", self.dir, raising=False)
        monkeypatch.setattr(content, "_catalogue_marker", lambda: marker)
        with (Path(__file__).resolve().parents[2] / "docs/record-exchanges.csv").open(encoding="utf-8") as stream:
            records = [row for row in csv.DictReader(stream) if row["Region"] == region]
        titles = {int(row["Chapter"]): "Record: " + row["Record"] for row in records}
        monkeypatch.setattr(content, "_names", lambda kind: titles if kind == "event_quests" else {})
        cfg = {"EVENTS_REC_1": ",".join(map(str, titles))}
        cards = content.catalogue(cfg)["record"]
        assert len(cards) == len({card["id"] for card in cards}) == len(records)
        assert len({card["name"] for card in cards}) == len(records)
        by_shop = {card["editions"][0]["shop"]: card for card in cards}
        assert len(by_shop) == len(records)
        groups = defaultdict(list)
        for row in records:
            groups[row["Record"], row["Selection"]].append(row)
        for group in groups.values():
            assert len({row["Start"] for row in group}) == len(group)
            for number, row in enumerate(sorted(group, key=lambda r: r["Start"]), 1):
                card = by_shop[int(row["Shop"])]
                assert f"#{row['Chapter']}" in card["alias"]
                if len(group) == 1:
                    assert "runLabel" not in card
                    assert card["dateLabel"] == card["editions"][0]["dates"].partition(" – ")[0]
                else:
                    start = card["editions"][0]["dates"].partition(" – ")[0]
                    label = f"Run {number} · {start}"
                    assert card["runLabel"] == label
                    assert card["name"] == f"Record: {row['Record']} · {label}"
                assert bool(card.get("earlier")) == (number < len(group))
                assert (card["id"] in content.optional_ids("record")) == (number < len(group) or row["Selection"] == "optional")

    @pytest.mark.parametrize("marker", [32, 27])
    def test_cage_500_is_a_jp_only_option_on_global_and_an_earlier_run_on_jp(self, marker, monkeypatch):
        monkeypatch.setattr(config, "NAMES_DIR", self.dir, raising=False)
        homes = [{"MomBannerId": marker, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"}]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(homes))
        shops = [{"ShopId": s, "ShopGroupType": 4} for s in (6001, 6008, 6020, 6064)]
        (self.dir / "EntityMShopTable.json").write_text(json.dumps(shops))
        chapters = [
            {
                "EventQuestChapterId": 500,
                "EventQuestType": 1,
                "BannerAssetId": 500,
                "EventQuestLinkId": 1,
                "EventQuestSequenceGroupId": 200001,
                "StartDatetime": 4070937600000 if marker == 32 else 1613617200000,
            },
            {"EventQuestChapterId": 510, "EventQuestType": 1, "BannerAssetId": 559, "StartDatetime": 1680228000000},
        ]
        path = self.dir / "EntityMEventQuestChapterTable.json"
        path.write_text(json.dumps(chapters))
        cfg = ap._record_editions(CONFIG, CONFIG, {s["ShopId"] for s in shops})
        all_records = content.keys(cfg, "record")
        assert 500 in all_records
        for preset in ("Full", "Rec", "Rec_1"):
            args = lists(ap.arguments(preset, cfg))
            assert (500 in args["--event-quests"]) == (marker == 27 and preset != "Full")
            assert (6001 in args["--exchange-shops"]) == (marker == 27)
            assert 510 in args["--event-quests"]
            assert {6008, 6020, 6064} <= args["--exchange-shops"]
            assert args == lists(content.arguments(content.normal(content.from_preset(preset, cfg), cfg), cfg))
        latest = [i for i in all_records if i < 1_000_000]
        assert content.counts(content.everything(), cfg)["record"] == (len(latest) - 1, len(all_records))
        entries = {r["id"]: r for r in content.catalogue(cfg, browse=True)["record"]}
        assert bool(entries[500].get("jpOnly")) == (marker == 32)
        if marker == 32:
            assert entries[500]["start"] == 1613617200000
            assert entries[510]["start"] == 1680228000000
            assert entries[510]["art"].endswith("event_banner_559.assetbundle")
            cage = [entries[key] for key in (1000510, 2000510, 510)]
            assert [row["editions"][0]["shop"] for row in cage] == [6008, 6020, 6064]
            assert [row["editions"][0]["dates"] for row in cage] == [
                "28 Jul 2021 – 7 Sep 2021",
                "22 Feb 2022 – 14 Mar 2022",
                "30 Mar 2023 – 7 May 2023",
            ]
        choices = content.everything()
        choices["record"] = {"mode": "choose", "ids": latest}
        # An already opened #500 no longer has a placeholder date.
        chapters[0]["StartDatetime"] = 1613617200000
        path.write_text(json.dumps(chapters))
        saved = content.normal(choices, cfg)
        assert saved["record"]["mode"] == "choose"
        args = content.arguments(saved, cfg)
        assert "--latest-events" in args
        assert "--all-premium-shops" in args
        assert 500 in lists(args)["--event-quests"] and 6001 in lists(args)["--exchange-shops"]
        choices["record"]["ids"] = [500]
        chosen = lists(content.arguments(content.normal(choices, cfg), cfg))
        assert chosen["--event-quests"] & {500, 510} == {500}
        assert chosen["--exchange-shops"] & {6001, 6008, 6020, 6064} == {6001}
        choices["shops"]["record"] = False
        assert 6001 not in lists(content.arguments(choices, cfg))["--exchange-shops"]

    def test_full_premium_catalogue_is_scoped_to_everything(self):
        assert "--all-premium-shops" in ap.arguments("Full", CONFIG)
        assert "--all-premium-shops" in content.arguments(content.everything(), CONFIG)
        explicit = ap.arguments("Full", dict(CONFIG, SHOP_PREM="1080"))
        assert "--latest-events" in explicit
        assert "--all-premium-shops" not in explicit
        assert lists(explicit)["--premium-shops"] == {1080}
        custom = content.everything()
        custom["shops"]["record"] = False
        for args in (
            ap.arguments("Clear", CONFIG),
            content.arguments(content.story_only(), CONFIG),
            content.arguments(custom, CONFIG),
        ):
            assert "--all-premium-shops" not in args
            assert "--latest-events" not in args
            assert lists(args)["--premium-shops"] == set(content.ids(CONFIG, "SHOP_PREM"))

    def test_premium_shops_use_local_dates_group_and_order(self):
        def shop(key, group, rank, start=1, end=2):
            return [key, group, rank, 0, 0, 0, 0, 0, 0, start, end]

        rows = [
            shop(3, 1, 40),
            shop(1, 1, 10),
            shop(2, 1, 10),
            shop(4, 4, 1),
            shop(5, 1, 1, 4070937600000, 4086576000000),
            shop(6, 1, 1, 3, 3),
        ]
        assert open_premium_shops(rows, [3, 5, 9, 3]) == [3, 1, 2]
        assert open_premium_shops(rows, []) == [1, 2, 3]

    def test_tower_payment_rows_preserve_existing_products(self):
        for prices in (False, True):
            prior = [9001, 1, 1, "10.00"] if prices else [9001, 1, "other"]
            new = tower_payments(msgpack.packb([prior]), prices=prices)
            assert new == tower_payments(new, prices=prices)
            rows = msgpack.unpackb(new, raw=False)
            assert len(rows) == 6
            assert rows[0] == prior
            assert rows[-1] == ([9003, 2, 1, "9000.00"] if prices else [9003, 2, "item9003"])

    def test_record_exchanges_follow_selected_run_and_region(self):
        homes = self.dir / "EntityMMomBannerTable.json"
        shops = [3001, 4001, 5003, 5008, 11001, 8001, 6013, 6025, 6027, 6030]
        (self.dir / "EntityMShopTable.json").write_text(json.dumps([{"ShopId": i, "ShopGroupType": 4} for i in shops]))
        selection = content.everything()
        for home, jp in ((32, False), (27, True)):
            homes.write_text(
                json.dumps([{"MomBannerId": home, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"}])
            )
            selection["record"] = {"mode": "choose", "ids": [501, 508]}
            result = self.build(selection)["--exchange-shops"]
            assert {3001, 4001, 5003, 5008, 11001} <= result
            editions = {8001, 6013, 6025, 6027, 6030, 6076, 6005}
            assert editions & result == {6076, 6025 if jp else 6005}
            selection["record"]["ids"] = [1000501, 1000508] if jp else [1000501]
            assert editions & self.build(selection)["--exchange-shops"] == ({8001, 6005} if jp else {6013})
            selection["record"]["ids"] = [1000501, 501]
            assert editions & self.build(selection)["--exchange-shops"] == {6076, 8001 if jp else 6013}
        selection["shops"]["record"] = False
        assert not ({6013, 8001, 6025, 6076, 6005} & self.build(selection)["--exchange-shops"])

    def test_parked_bonus_quests_require_explicit_selection_on_global(self):
        original = {"MomBannerId": 32, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"}
        homes = self.dir / "EntityMMomBannerTable.json"
        homes.write_text(json.dumps([original]))
        chapters = self.dir / "EntityMEventQuestChapterTable.json"
        rows = [{"EventQuestChapterId": i, "EventQuestType": 9, "StartDatetime": 4070937600000} for i in content.JP_BONUS]
        chapters.write_text(json.dumps(rows))
        assert len(content.optional_bonus()) == 14
        everything = content.everything()
        assert not (content.JP_BONUS & self.build(everything)["--event-quests"])
        all_ids = content.keys(CONFIG, "bonus")
        assert set(all_ids) >= content.JP_BONUS
        everything["bonus"] = {"mode": "choose", "ids": all_ids}
        assert content.normal(everything, CONFIG)["bonus"]["mode"] == "choose"
        assert self.build(everything)["--event-quests"] >= content.JP_BONUS
        rows[0]["StartDatetime"] = 0
        chapters.write_text(json.dumps(rows))
        assert content.optional_bonus() == content.JP_BONUS
        homes.write_text(json.dumps([dict(original, MomBannerId=27)]))
        assert not content.optional_bonus()

    def test_record_editions_keep_exchanges_and_respect_regional_and_edited_slots(self):
        pairs = {ch: shop for group in ap.RECORD_EDITIONS.values() for ch, shop in group}
        rows = [{"EventQuestChapterId": i, "EventQuestType": 1, "StartDatetime": 1620000000000} for i in pairs]
        (self.dir / "EntityMEventQuestChapterTable.json").write_text(json.dumps(rows))
        shops = set(pairs.values())
        cage = next(r for r in rows if r["EventQuestChapterId"] == 500)
        cage.update(BannerAssetId=500, EventQuestLinkId=1, EventQuestSequenceGroupId=200001)
        path = self.dir / "EntityMEventQuestChapterTable.json"
        for start in (4070937600000, 1613617200000):
            cage["StartDatetime"] = start
            path.write_text(json.dumps(rows))
            cfg = ap._record_editions(CONFIG, CONFIG, shops)
            assert ap._record_editions(cfg, CONFIG, shops) == cfg
            for chapter, shop in pairs.items():
                assert content.paired_shops(cfg, "record", "SHOPS_EVENT", [chapter]) == [shop]
            assert content.paired_shops(cfg, "record", "SHOPS_EVENT", [510]) == [6064]
            missing = ap._record_editions(CONFIG, CONFIG, shops - {6001})
            assert 500 not in content.ids(missing, "EVENTS_REC_1")
        cage.update(StartDatetime=4070937600000, EventQuestLinkId=84)
        path.write_text(json.dumps(rows))
        assert 500 not in content.ids(ap._record_editions(CONFIG, CONFIG, shops), "EVENTS_REC_1")
        custom = dict(CONFIG, SHOPS_EVENT_2="6100")
        changed = ap._record_editions(custom, CONFIG, shops)
        assert changed["EVENTS_REC_2"] == CONFIG["EVENTS_REC_2"]
        assert changed["SHOPS_EVENT_2"] == "6100"

    def test_two_unacquired_runs_have_separate_homes_and_choices(self, monkeypatch):
        rows = [
            {
                "MomBannerId": h,
                "DestinationDomainType": 1,
                "DestinationDomainId": g,
                "BannerAssetName": "limited_410",
                "StartDatetime": start,
            }
            for h, g, start in [(470, 410, 1662688800000), (539, 433, 1668132000000)]
        ]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(rows))
        (self.save / content.LIST_FILE).write_text(json.dumps({"homes": [410, 433], "summons": []}))
        assert {470, 539} <= set(content.keys(CONFIG, "summons"))
        with monkeypatch.context() as patch_banners:
            patch_banners.setattr(ap, "original_banners", lambda *args, **kwargs: ({"limited_410": 539}, [470, 891]))
            assert parse_id_list(content.all_home_ids(CONFIG)) == [470, 539]
        choice = {"summons": {"mode": "choose", "ids": [539]}}
        assert content.server_choice(choice, CONFIG)["summons"]["open"] == [433]
        assert self.build(choice)["--banners"] == {539, *content.ids(CONFIG, "GACHA_EVENT")}

    def test_earlier_runs_are_opt_in_before_and_after_the_first_deploy(self, monkeypatch):
        monkeypatch.setattr(content, "_catalogue_marker", lambda: 32)
        monkeypatch.setattr(content, "all_home_ids", lambda cfg: "470,539")
        rows = [
            {"MomBannerId": home, "DestinationDomainType": 1, "DestinationDomainId": gacha, "BannerAssetName": "limited_410"}
            for home, gacha in [(470, 410), (539, 433)]
        ]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(rows))
        cfg = {
            "GACHA_PREM_1": "470,539",
            "GACHA_PREM_ALL": "470,539",
            "EVENTS_REC_1": "542,572,587",
            "EVENTS_REC_ALL": "542,572,587",
            "EVENTS_BONUS_1": "400020,400027,400036",
            "EVENTS_BONUS_ALL": "400020,400027,400036",
        }
        defaults = content.everything()
        assert content.counts(defaults, cfg)["summons"] == (1, 2)
        assert lists(content.arguments(content.normal(defaults, cfg), cfg))["--banners"] == {539}
        server = {"homes": [410, 433], "summons": [{"id": i, "asset": f"limited_{i}"} for i in (10001, 10099)]}
        (self.save / content.LIST_FILE).write_text(json.dumps(server))
        expected = {"record": (1, 4), "bonus": (1, 3), "summons": (2, 4), "variation": (0, 0)}
        assert content.counts(defaults, cfg) == expected
        args = lists(content.arguments(content.normal(defaults, cfg), cfg))
        assert args["--banners"] == {539}
        assert args["--event-quests"] & {542, 572, 587, 400020, 400027, 400036} == {587, 400036}

        manual = content.everything()
        for family in ("record", "bonus", "summons"):
            manual[family] = {"mode": "choose", "ids": sorted(content.keys(cfg, family))}
        assert content.saved_choices(manual, cfg) == manual
        args = lists(content.arguments(content.normal(manual, cfg), cfg))
        assert args["--banners"] == {470, 539}
        assert {542, 572, 587, 400020, 400027, 400036} <= args["--event-quests"]
        assert content.server_choice(manual, cfg)["summons"] == {"mode": "choose", "open": [410, 433, 10001, 10099]}

    def test_jp_stock_uses_the_summon_home_and_keeps_exchanges_aligned(self, monkeypatch):
        rows = [
            (32, 23, 134, "main_quest_vh_mom_banner_916"),
            (27, 1, 34, "limited_34"),
            (35, 1, 36, "limited_36"),
            (38, 1, 38, "limited_38"),
            (56, 1, 44, "limited_44"),
            (59, 1, 47, "limited_47"),
            (62, 1, 40, "limited_40"),
            (20, 1, 31, "limited_31"),
            (152, 1, 91, "limited_91"),
            (428, 1, 530001, "step_up_530001"),
            (52, 1, 45, "limited_45"),
            (6, 1, 8, "limited_08"),
        ]
        table = [
            {"MomBannerId": i, "DestinationDomainType": domain, "DestinationDomainId": gacha, "BannerAssetName": asset}
            for i, domain, gacha, asset in rows
        ]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(table[:2]))
        assert ap._regional_banners(CONFIG) == CONFIG
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(table))
        with monkeypatch.context() as m:
            m.setattr(ap, "folder", lambda: self.dir)
            (self.dir / "config.json").write_text(json.dumps(CONFIG))
            cfg = ap.get_config()
            assert cfg == ap.get_config()
            assert cfg == json.loads((self.dir / "config.json").read_text())
            custom = dict(CONFIG, GACHA_PREM_1="27, 38")
            (self.dir / "config.json").write_text(json.dumps(custom))
            assert ap.get_config() == custom
        keys = [i for i, _, _ in content.members(cfg, "summons")]
        assert len(keys) == len(set(keys))
        assert {i for i, domain, _, _ in rows if domain == 1} <= set(keys)
        assert not {32, 91042, 477} & set(keys)
        assert content.paired_shops(cfg, "summons", "SHOPS_GACHA", [428]) == [8070]
        chosen = content.normal({"summons": {"mode": "choose", "ids": [27, 428]}}, cfg)
        assert {27, 428} <= lists(content.arguments(chosen, cfg))["--banners"]
        assert content.server_choice(chosen, cfg)["summons"]["open"] == [34, 530001]
        extra = {"id": 414, "asset": "limited_414", "medal": 8092}
        (self.save / content.LIST_FILE).write_text(json.dumps({"homes": [34, 530001], "summons": [extra]}))
        assert content.SUMMON_KEY + 414 in content.keys(cfg, "summons")

    def test_stock_is_unchanged_before_the_tables_are_ready_and_on_global(self):
        assert ap._regional_banners(CONFIG) == CONFIG
        global_home = {"MomBannerId": 32, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"}
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps([global_home]))
        assert ap._regional_banners(CONFIG) == CONFIG

    def test_first_deploy_hint_tracks_the_saved_catalogue(self):
        path = self.save / content.LIST_FILE
        assert not content.has_summon_list()
        for invalid in ("{", "null", "{}", '{"summons": "pending"}'):
            path.write_text(invalid)
            assert not content.has_summon_list()
        path.write_text('{"summons": []}')
        assert content.has_summon_list()
        path.unlink()
        assert not content.has_summon_list()

    def test_every_older_preset_builds_the_same_lists(self):
        # A player's saved preset is shown as choices; applying them unchanged must not change the game data.
        for preset, _ in ap.PRESETS + ap.SPLITS:
            assert lists(ap.arguments(preset, CONFIG)) == self.build(content.from_preset(preset, CONFIG)), preset

    def test_none_closes_every_summon_but_the_event_one(self):
        choices = content.everything()
        choices["summons"] = {"mode": "none", "ids": []}
        built = self.build(choices)
        assert built["--banners"] == set(content.ids(CONFIG, "GACHA_EVENT"))
        assert 8170 not in built["--exchange-shops"]  # no summon open: no medal exchanges

    def test_a_chosen_summon_opens_with_its_own_exchange(self):
        first, second = content.members(CONFIG, "summons")[:2]
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [first[0]]}
        built = self.build(choices)
        assert first[0] in built["--banners"]
        assert second[0] not in built["--banners"]
        assert content.ids(CONFIG, f"SHOPS_GACHA_{first[1]}")[first[2]] in built["--exchange-shops"]
        assert content.ids(CONFIG, f"SHOPS_GACHA_{second[1]}")[second[2]] not in built["--exchange-shops"]
        assert 8170 not in built["--exchange-shops"]  # the exchange of a summon that was not chosen

    def test_only_the_chosen_summons_medal_exchanges_open(self, monkeypatch):
        # With 14 of 463 summons chosen the shop listed nearly every summon's exchange: each exchange selling
        # for a summon medal was opened whatever was chosen.
        first, second = content.members(CONFIG, "summons")[:2]
        (self.dir / "EntityMMomBannerTable.json").write_text(
            json.dumps([{"MomBannerId": first[0], "DestinationDomainType": content.GACHA_DOMAIN, "DestinationDomainId": 617}])
        )
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [first[0]]}
        assert 8170 in self.build(choices)["--exchange-shops"]  # its medal's exchange
        choices["summons"] = {"mode": "choose", "ids": [second[0]]}
        assert 8170 not in self.build(choices)["--exchange-shops"]
        # One of the server's own summons, chosen by its key.
        key = content.SUMMON_KEY + 617
        extra = [{"key": key, "id": 617, "asset": "", "medal": 8170, "start": None}]
        with monkeypatch.context() as m:
            m.setattr(content, "extra_summons", lambda cfg: extra)
            assert 8170 in content.summon_exchanges(CONFIG, [key])
            assert content.summon_exchanges(CONFIG, [key + 1]) == []
        choices = content.everything()
        assert 8170 in self.build(choices)["--exchange-shops"]  # All still opens every one

    def test_medal_shops_override_stale_preset_slots_per_home(self):
        first, second, third = content.members(CONFIG, "summons")[:3]
        homes = [
            {"MomBannerId": home, "DestinationDomainId": gacha, "DestinationDomainType": 1, "BannerAssetName": f"limited_{gacha}"}
            for (home, _, _), gacha in zip((first, second, third), (617, 618, 619), strict=True)
        ]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(homes))
        # A second banner shares the first's shard. The third has only an old
        # preset slot and a stale draw snapshot from a different region.
        (self.save / "summon-details.json").write_text(
            json.dumps({"618": {"asset": "limited_618", "medal": 8170}, "619": {"asset": "different", "medal": 8170}})
        )
        slots = content.ids(CONFIG, "SHOPS_GACHA_1")
        choices = content.story_only()
        for chosen in ([first[0]], [second[0]], [first[0], second[0]], [first[0], third[0]]):
            choices["summons"] = {"mode": "choose", "ids": chosen}
            opened = self.build(choices)["--exchange-shops"]
            assert 8170 in opened and not set(slots[:2]) & opened
            assert (slots[2] in opened) == (third[0] in chosen)
        assert slots[0] not in lists(ap.arguments("Gacha_1", CONFIG))["--exchange-shops"]

    def test_the_shop_boxes_close_the_exchanges(self):
        choices = content.everything()
        choices["shops"] = {"summons": False, "record": False}
        built = self.build(choices)
        assert not set(content.ids(CONFIG, "SHOPS_GACHA_ALL")) & built["--exchange-shops"]
        assert not set(content.ids(CONFIG, "SHOPS_EVENT_ALL")) & built["--exchange-shops"]
        assert 8170 not in built["--exchange-shops"]

    def test_a_chosen_record_event_opens_with_its_shop(self):
        event, n, place = content.members(CONFIG, "record")[3]
        choices = content.story_only()
        choices["record"] = {"mode": "choose", "ids": [event]}
        built = self.build(choices)
        assert event in built["--event-quests"]
        assert set(content.ids(CONFIG, "SHOPS_EVENT_ALL")) & built["--exchange-shops"] == {content.ids(CONFIG, f"SHOPS_EVENT_{n}")[place]}

    def test_story_only_keeps_the_permanent_chapters(self):
        built = self.build(content.story_only())
        assert {901, 99001, 300001, 701, 500001, 900001} <= built["--event-quests"]
        assert not set(content.ids(CONFIG, "EVENTS_REC_ALL")) & built["--event-quests"]

    def test_choices_are_cleaned(self):
        summons = [i for i, _, _ in content.members(CONFIG, "summons")]
        cleaned = content.normal(
            {
                "summons": {"mode": "choose", "ids": [summons[0], "x", 999999999]},
                "record": {"mode": "choose", "ids": []},
                "bonus": {"mode": "odd"},
            },
            CONFIG,
        )
        assert cleaned["summons"] == {"mode": "choose", "ids": [summons[0]]}
        assert cleaned["record"]["mode"] == "none"  # nothing chosen
        assert cleaned["bonus"]["mode"] == "all"
        assert content.normal({"summons": {"mode": "choose", "ids": summons}}, CONFIG)["summons"]["mode"] == "all"
        with pytest.raises(TypeError, match="Configuration must be a JSON object"):
            content.normal([], CONFIG)

    def test_labels(self):
        assert content.label(content.normal(content.everything(), CONFIG)) == "everything"
        assert content.label(content.normal(content.story_only(), CONFIG)) == "story_only"
        assert content.label(content.normal(content.from_preset("Gacha_3", CONFIG), CONFIG)) == "custom"


class TestServerSummons(TestTables):
    """Summons beyond the home banners (weekly summons, multi-steps, those recovered from notices).

    The server lists them (summon-list.json), Content lists them after the home banners, and the server closes those the choices leave out (content.json). Summons on None left about 250 of them on the Summons screen.
    """

    @pytest.fixture(autouse=True)
    def server_summons_environment(self, tables_environment):
        homes = content.members(CONFIG, "summons")
        self.home, self.other_home = homes[0][0], homes[1][0]
        # Home banner rows: two configured summons (gacha 34 and 38), the event summon (891: gacha 200003), and
        # a live home the old presets omitted (77), its rerun and a parked placeholder.
        rows = [
            {"MomBannerId": self.home, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"},
            {"MomBannerId": self.other_home, "DestinationDomainType": 1, "DestinationDomainId": 38, "BannerAssetName": "limited_38"},
            {"MomBannerId": 891, "DestinationDomainType": 1, "DestinationDomainId": 200003, "BannerAssetName": "common_200003"},
            {
                "MomBannerId": 99997,
                "DestinationDomainType": 1,
                "DestinationDomainId": 77,
                "BannerAssetName": "limited_77",
                "StartDatetime": 4090788000000,
            },
            {
                "MomBannerId": 99998,
                "DestinationDomainType": 1,
                "DestinationDomainId": 80,
                "BannerAssetName": "limited_77",
                "StartDatetime": 1668132000000,
            },
            {
                "MomBannerId": 99999,
                "DestinationDomainType": 1,
                "DestinationDomainId": 77,
                "BannerAssetName": "limited_77",
                "StartDatetime": 1662688800000,
            },
        ]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(rows))
        listed = [
            {"id": 10001, "asset": "limited_10001", "medal": 8036},  # a weekly summon
            {"id": 35, "asset": "limited_35", "follows": 34},  # the paid-only twin of a home banner's summon
            {"id": 78, "asset": "limited_78", "follows": 77},
            {"id": 9034, "asset": "limited_34"},  # a rerun on a home banner's art
            {"id": 123, "asset": "limited_123"},
        ]  # a summon recovered from its notice
        # The home banners' summons the server can show: 38 starts in 2099 (as 159 and 414 do).
        (self.save / content.LIST_FILE).write_text(json.dumps({"summons": listed, "homes": [34, 77, 80]}))
        self.weekly, self.twin, self.notice = (content.SUMMON_KEY + i for i in (10001, 35, 123))

    def told(self, choices):
        """What content.json tells the server for choices."""
        content.publish(content.normal(choices, CONFIG), CONFIG)
        return json.loads((self.save / content.CHOICE_FILE).read_text())["summons"]

    def test_the_server_summons_are_listed_and_counted(self):
        keys = content.keys(CONFIG, "summons")
        homes = [i for i, _, _ in content.members(CONFIG, "summons") if i != self.other_home]  # one the server never shows
        homes.append(99999)
        assert keys == [*homes, self.weekly, self.twin, content.SUMMON_KEY + 78, self.notice]
        choices = content.everything()
        assert content.counts(content.normal(choices, CONFIG), CONFIG)["summons"] == (len(homes) + 4, len(homes) + 4)
        choices["summons"] = {"mode": "choose", "ids": [self.home, self.notice]}
        assert content.counts(content.normal(choices, CONFIG), CONFIG)["summons"] == (2, len(homes) + 4)
        # Every home banner chosen is not every summon any more.
        choices["summons"] = {"mode": "choose", "ids": homes}
        assert content.normal(choices, CONFIG)["summons"]["mode"] == "choose"
        choices["summons"] = {"mode": "choose", "ids": keys}
        assert content.normal(choices, CONFIG)["summons"]["mode"] == "all"

    def test_none_tells_the_server_to_close_every_other_summon(self):
        choices = content.everything()
        choices["summons"] = {"mode": "none", "ids": []}
        assert self.told(choices) == {"mode": "none", "open": [200003]}  # the event summon stays

    def test_a_chosen_server_summon_stays_open_and_out_of_the_patchers_lists(self):
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [self.home, self.notice, self.twin]}
        built = self.build(choices)
        assert built["--banners"] == {self.home, *content.ids(CONFIG, "GACHA_EVENT")}
        assert self.told(choices) == {"mode": "choose", "open": [34, 35, 123, 200003]}

    def test_all_leaves_the_server_summons_open(self):
        assert self.told(content.everything())["mode"] == "all"
        for before_start in (False, True):
            if before_start:
                (self.save / content.LIST_FILE).unlink()
            for args in (self.build(content.everything()), lists(ap.arguments("Full", CONFIG))):
                assert args["--banners"] & {99997, 99998, 99999} == {99999}

    def test_hiding_one_paid_banner_keeps_unrelated_homes_and_their_twins(self):
        choices = content.everything()
        choices["summons"] = {"mode": "choose", "ids": [k for k in content.keys(CONFIG, "summons") if k != self.twin]}
        assert self.told(choices) == {"mode": "choose", "open": [34, 77, 78, 123, 10001, 200003]}
        assert 99999 in self.build(choices)["--banners"]
        # Restoring before the server has regenerated the list must not silently reopen 35.
        (self.save / content.LIST_FILE).unlink()
        assert self.told(choices) == {"mode": "choose", "open": [34, 77, 78, 123, 10001, 200003]}
        assert 99999 in self.build(choices)["--banners"]

    def test_a_summon_the_server_has_not_listed_yet_stays_chosen(self):
        # After an update the launcher rebuilds the game data before the server starts.
        (self.save / content.LIST_FILE).unlink()
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [self.notice]}
        assert content.normal(choices, CONFIG)["summons"] == {"mode": "choose", "ids": [self.notice]}
        assert self.told(choices)["open"] == [123, 200003]


class TestSummonTiles(TestTables):
    """Summons' names in Choose.

    The game text swaps the two Abstract Ruler summons' titles and names a paid-only twin as its regular summon; the weekly summons and free summon days share one title. Choose showed two "Paid Only: Abstract Ruler Summons" tiles (and dozens of pairs alike), so a player deselecting one still saw the other on the Summons screen.
    """

    @pytest.fixture(autouse=True)
    def summon_tiles_environment(self, tables_environment, monkeypatch):
        homes = content.members(CONFIG, "summons")
        self.ruler, self.witch = homes[0][0], homes[1][0]
        rows = [
            {
                "MomBannerId": self.ruler,
                "DestinationDomainType": 1,
                "DestinationDomainId": 416,
                "BannerAssetName": "limited_416",
                "StartDatetime": at(2022, 9, 30),
            },
            {
                "MomBannerId": self.witch,
                "DestinationDomainType": 1,
                "DestinationDomainId": 99,
                "BannerAssetName": "limited_99",
                "StartDatetime": at(2021, 10, 21),
            },
        ]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(rows))
        names = self.dir / "names"
        names.mkdir()
        # The names as prepare_data extracts them: a home banner by the game text of its art.
        (names / "gacha_banners.json").write_text(
            json.dumps(
                {
                    "records": [
                        {"id": self.ruler, "name": "Paid Only: Abstract Ruler Summons", "name_found": True},
                        {"id": self.witch, "name": "Abstract Witch Summons", "name_found": True},
                    ]
                }
            )
        )
        (names / "consumables.json").write_text(
            json.dumps({"records": [{"id": 8015, "name": "Shard (Abstract Witch)", "name_found": True}]})
        )
        monkeypatch.setattr(config, "NAMES_DIR", names, raising=False)
        game = {
            "limited_416": "Paid Only: Abstract Ruler Summons",
            "limited_417": "Abstract Ruler Summons",
            "limited_99": "Abstract Witch Summons",
            "limited_10001": "Weekly Summons A",
            "limited_10004": "Weekly Summons A",
            "limited_456": "New Year's Celebration Free 10x Summons Daily",
            "limited_457": "New Year's Celebration Free 10x Summons Daily",
            "limited_9001": "Halloween Lucky Summons",
        }
        monkeypatch.setattr(content, "_game_titles", lambda: {"gacha.title." + k: v for k, v in game.items()}, raising=False)
        listed = [
            {"id": 417, "asset": "limited_417", "medal": 8105, "start": at(2022, 9, 30)},  # the paid-only one
            {"id": 100, "asset": "limited_100", "medal": 8015, "start": at(2021, 10, 21)},  # no title: its shard's
            {"id": 10001, "asset": "limited_10001", "medal": 8036, "start": at(2022, 3, 1)},
            {"id": 10004, "asset": "limited_10004", "medal": 8037, "start": at(2022, 4, 5)},
            {"id": 456, "asset": "limited_456", "start": at(2023, 1, 7)},
            {"id": 457, "asset": "limited_457", "start": at(2023, 1, 14)},
            {"id": 9001, "asset": "limited_9001"},
        ]  # no date: a summon the game text alone names
        (self.save / content.LIST_FILE).write_text(json.dumps({"summons": listed, "homes": [416, 99], "paid": [417, 100]}))

    def tiles(self):
        return {tile["id"]: tile["name"] for tile in content.catalogue(CONFIG)["summons"]}

    def test_visual_picker_preserves_choices_and_excludes_placeholder_dates(self):
        classic = content.catalogue(CONFIG)
        visual = content.catalogue(CONFIG, browse=True)
        for family in classic:
            assert [r["id"] for r in classic[family]] == [r["id"] for r in visual[family]]
            assert not any("start" in r or "paid" in r for r in classic[family])
        rows = {r["id"]: r for r in visual["summons"]}
        assert rows[self.ruler]["paid"] is False
        assert rows[content.SUMMON_KEY + 417]["paid"] is True
        assert rows[content.SUMMON_KEY + 417]["start"] == at(2022, 9, 30)
        assert "start" not in rows[content.SUMMON_KEY + 9001]
        (self.save / content.LIST_FILE).unlink()
        assert not any("paid" in r for r in content.catalogue(CONFIG, browse=True)["summons"])

    def test_event_titles_match_the_cover_and_keep_the_game_name_for_search(self):
        item = content.members(CONFIG, "variation")[0][0]
        chapter = {"id": item, "name": "Variation: A. Dynast", "name_found": True}
        (config.NAMES_DIR / "event_quests.json").write_text(json.dumps({"records": [chapter]}))
        row = content.catalogue(CONFIG, browse=True)["variation"][0]
        assert row["name"] == "Variation: Aurora Dynast"
        assert row["alias"] == chapter["name"]
        assert content._level(4) == "EX Hard"

    @pytest.mark.parametrize("browse", [False, True])
    def test_dream_quests_name_the_matching_box_and_keep_the_original_for_search(self, browse):
        original = "Once per Day Mama's Dream Summons Special Quest"
        expected = {400062: "Year-End · Mama's Dream", 400063: "3rd Anniversary · Mama's Dream"}
        records = [{"id": ident, "name": original, "name_found": True} for ident in expected]
        (config.NAMES_DIR / "event_quests.json").write_text(json.dumps({"records": records}))
        rows = {r["id"]: r for r in content.catalogue(CONFIG, browse=browse)["bonus"]}
        for ident, title in expected.items():
            assert rows[ident]["name"] == title
            assert rows[ident]["alias"] == original
            assert rows[ident]["ref"] == f"/schedule/event/{ident}"

    def test_visual_filter_data_joins_sequences_once(self, monkeypatch):
        catalogue = {f: [] for f, _, _ in content.FAMILIES}
        catalogue["record"] = [{"id": 8}]
        catalogue["summons"] = [{"id": 7, "ref": "/schedule/summon/77"}]
        chapters = {8: {"EventQuestSequenceGroupId": 9, "StartDatetime": at(2023, 1, 10)}}
        tables = {
            "EventQuestSequenceGroup": [{"EventQuestSequenceGroupId": 9, "DifficultyType": d, "EventQuestSequenceId": d} for d in [2, 1]],
            "EventQuestSequence": [{"EventQuestSequenceId": i} for i in (1, 1, 2, 3)],
        }
        calls = []

        def load_table(name):
            calls.append(name)
            return tables.get(name)

        with monkeypatch.context() as m:
            m.setattr(content, "_table", load_table)
            bc.browse_info(catalogue, {7: (77, at(2099, 1, 1))}, None, chapters)
        assert len(calls) == 2
        assert catalogue["record"][0]["quests"] == 3
        assert catalogue["record"][0]["levels"] == [content._level(1), content._level(2)]
        assert catalogue["summons"] == [{"id": 7, "ref": "/schedule/summon/77"}]

    def test_prices_and_character_filters_follow_the_banner_not_its_shared_shard(self, monkeypatch):
        data = {
            "416": {
                "asset": "limited_416",
                "medal": 8109,
                "costumes": [10],
                "only": True,
                "draws": [{"currency": 3, "n": 10, "price": 3000, "stars": 3, "fixed": 1, "limit": 5}, {"currency": 3, "n": 10}, None],
            },
            "99": {"asset": "limited_99", "medal": 8109, "costumes": [11], "draws": [{"currency": 2, "n": 10, "price": 0, "step": 1}]},
            "417": {"asset": "wrong_region", "medal": 8109, "costumes": [10], "draws": [{"currency": 2, "n": 10, "price": 0}]},
        }
        (self.save / "summon-details.json").write_text(json.dumps(data))
        (self.dir / "EntityMCostumeTable.json").write_text(
            json.dumps([{"CostumeId": 10, "CharacterId": 3}, {"CostumeId": 11, "CharacterId": 4}])
        )
        rows = content.catalogue(CONFIG)["summons"]
        by_id = {r["id"]: r for r in rows}
        with monkeypatch.context() as m:
            m.setattr(content, "_cards", lambda ids: ids)
            m.setattr("bunker_ui.names", lambda *args, **kwargs: {})
            info = bc.summon_info(by_id[self.ruler], rows)
            assert info["featured"] == [(content.COSTUME, 10)]
            assert info["draws"] == [{**data["416"]["draws"][0], "bonuses": [], "ticket": ""}]
            assert [r["id"] for r in info["shared"]] == [self.witch]
            assert bc.summon_info(by_id[content.SUMMON_KEY + 417], rows) == {}
        with monkeypatch.context() as m:
            m.setattr(content, "_names", lambda name: {3: "A", 4: "B"} if name == "characters" else {})
            index = bc.search_index(CONFIG, facets=True)
        assert index[self.ruler]["featured"] == ["A"]
        assert not index[self.ruler]["free"]
        assert index[self.witch]["featured"] == ["B"]
        assert index[self.witch]["free"] and index[self.witch]["steps"]
        assert "featured" not in index[content.SUMMON_KEY + 417]
        (self.save / "summon-details.json").unlink()
        assert bc.summon_info(by_id[self.ruler], rows) == {}

    def test_summon_details_keep_rerun_pools_and_step_guarantees_separate(self, monkeypatch):
        asset = "limited_410"
        data = {
            "410": {"asset": asset, "pool": [10, False, "invalid", -1]},
            "433": {"asset": asset, "pool": [10, 11]},
            "900": {
                "asset": "step_up_900",
                "costumes": [10],
                "draws": [
                    {"currency": 2, "n": 10, "price": 3000, "step": 1},
                    {"currency": 2, "n": 10, "price": 3000, "step": 2, "selection": [11, 11], "weapons": [20]},
                ],
            },
        }
        (self.save / "summon-details.json").write_text(json.dumps(data))

        def cards(ids):
            return [{"kind": "costume" if kind == content.COSTUME else "weapon", "id": pid} for kind, pid in ids]

        def details(key):
            row = {"ref": "/schedule/summon/" + key, "art": "/banner/" + data[key]["asset"] + "/image"}
            return bc.summon_info(row, [])

        monkeypatch.setattr(content, "_cards", cards)
        monkeypatch.setattr("bunker_ui.names", lambda *args, **kwargs: {})
        assert details("410")["only"]
        assert [item["id"] for item in details("410")["featured"]] == [10]
        assert [item["id"] for item in details("433")["featured"]] == [10, 11]
        info = details("900")
        assert not info["only"]
        assert info["featured"] == cards([(content.COSTUME, 10)])
        assert "selection" not in info["draws"][0]
        assert info["draws"][1]["selection"] == cards([(content.COSTUME, 11), (content.WEAPON, 20)])

    def test_the_page_gets_the_search_words_from_its_own_address(self, monkeypatch):
        """content.js asks for them the first time someone looks at the summons."""
        monkeypatch.setattr(ap, "get_config", lambda: CONFIG)
        app = FastAPI()
        app.include_router(ap.router)
        answer = TestClient(app).get("/patcher/content/search?facets=true")
        assert answer.status_code == 200
        assert answer.json() == json.loads(json.dumps(bc.search_index(CONFIG, facets=True)))
        assert str(self.ruler) in answer.json()

    def test_quest_detail_uses_peak_force_and_stamina_for_one_clear_of_each_quest(self, monkeypatch):
        tables = {
            "EventQuestChapter": [{"EventQuestChapterId": 8, "EventQuestSequenceGroupId": 9}],
            "EventQuestSequenceGroup": [{"EventQuestSequenceGroupId": 9, "EventQuestSequenceId": i, "DifficultyType": i} for i in (1, 2)],
            "EventQuestSequence": [
                {"EventQuestSequenceId": 1, "QuestId": 3},
                {"EventQuestSequenceId": 1, "QuestId": 4},
                {"EventQuestSequenceId": 2, "QuestId": 5},
            ],
            "Quest": [
                {"QuestId": 3, "Stamina": 8, "RecommendedDeckPower": 10000},
                {"QuestId": 4, "Stamina": 10, "RecommendedDeckPower": 15000},
                {"QuestId": 5},
            ],
        }
        with monkeypatch.context() as m:
            m.setattr(content, "catalogue", lambda *args, **kwargs: {"variation": [{"id": 8}]})
            m.setattr(content, "_table", lambda name: tables.get(name, []))
            levels = content.details(CONFIG, "variation", 8)["levels"]
        assert levels == [
            {"title": content._level(1), "n": 2, "low": 10000, "high": 15000, "stamina": 18},
            {"title": content._level(2), "n": 1},
        ]

    def test_abstract_rulers_two_tiles_have_their_own_names(self):
        tiles = self.tiles()
        assert tiles[self.ruler] == "Abstract Ruler Summons"  # the regular one (summon 416)
        assert tiles[content.SUMMON_KEY + 417] == "Paid Only: Abstract Ruler Summons"

    def test_paid_abyssal_twins_are_named_by_art_not_their_shared_shard(self, monkeypatch):
        path = self.save / content.LIST_FILE
        listed = json.loads(path.read_text())
        listed["summons"].extend({"id": i, "asset": f"limited_{i}", "medal": 8109} for i in (423, 424, 425))
        listed["paid"].extend([424, 425])
        path.write_text(json.dumps(listed))
        shared = "Abyssal Weapon/Prisoner Summons"
        with monkeypatch.context() as m:
            m.setattr(content, "_game_titles", lambda *args, **kwargs: {f"gacha.title.limited_{i}": shared for i in (423, 424, 425)})
            tiles = {r["id"] - content.SUMMON_KEY: r for r in content.catalogue(CONFIG, browse=True)["summons"]}
        for i, title in [(423, shared), (424, "Paid Only: Abyssal Weapon Summons"), (425, "Paid Only: Abyssal Prisoner Summons")]:
            assert tiles[i]["name"] == title
            assert tiles[i]["ref"] == f"/schedule/summon/{i}"
            assert f"/limited_{i}/" in tiles[i]["art"]
            assert tiles[i]["paid"] == (i != 423)

    def test_summons_of_one_name_are_told_apart(self, monkeypatch):
        # Exercise the shard fallback explicitly. The current archive has
        # a paid title for #100, which otherwise bypasses this branch.
        titles = content._summon_titles()
        titles = dict(titles, art={k: v for k, v in titles["art"].items() if k != "limited_100"})
        with monkeypatch.context() as patch_titles:
            patch_titles.setattr(content, "_summon_titles", lambda: titles)
            tiles, key = self.tiles(), content.SUMMON_KEY
        assert tiles[self.witch] == "Abstract Witch Summons"
        assert tiles[key + 100] == "Abstract Witch Summons · Paid gems"  # a paid-only twin of the same month
        assert (tiles[key + 10001], tiles[key + 10004]) == (
            "Weekly Summons A · Run 1 · 1 Mar 2022",
            "Weekly Summons A · Run 2 · 5 Apr 2022",
        )
        assert (tiles[key + 456], tiles[key + 457]) == (
            "New Year's Celebration Free 10x Summons Daily · Run 1 · 7 Jan 2023",
            "New Year's Celebration Free 10x Summons Daily · Run 2 · 14 Jan 2023",
        )
        assert tiles[key + 9001] == "Halloween Lucky Summons"
        names = list(tiles.values())
        assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]

    def test_picker_numbers_by_release_without_changing_order_or_selection(self, monkeypatch):
        monkeypatch.setattr(content, "_catalogue_marker", lambda: 32)
        monkeypatch.setattr(content, "_original_starts", lambda: {"/schedule/summon/10004": 1641002400000})
        cards = content.catalogue(CONFIG, browse=True)["summons"]
        weekly = [r for r in cards if r["name"].startswith("Weekly Summons A")]
        assert [r["runLabel"] for r in weekly] == ["Run 2 · 1 Mar 2022", "Run 1 · 31 Dec 2021"]
        # Both real IDs precede later weekly summons missing from this partial list.
        assert all(r["earlier"] for r in weekly)
        assert weekly[1]["start"] == 1641002400000
        undated = next(r for r in cards if r["id"] == content.SUMMON_KEY + 9001)
        assert not {"dateLabel", "runLabel", "start"}.intersection(undated)

    def test_bonus_labels_separate_simultaneous_quests_and_use_jp_dates(self, monkeypatch):
        monkeypatch.setattr(content, "_catalogue_marker", lambda: 32)
        monkeypatch.setattr(content, "optional_bonus", lambda: content.JP_BONUS)
        rows = content.catalogue({}, browse=True)["bonus"]
        assert len(rows) == len({r["name"] for r in rows}) == 14
        by_id = {r["id"]: r for r in rows}
        assert by_id[400003]["runLabel"] == "#400003 · 28 Apr 2021"
        assert by_id[400009]["runLabel"] == "#400009 · 28 Apr 2021"
        assert [by_id[i]["runLabel"] for i in (400014, 400016, 400015, 400017)] == [
            "Run 1 · 29 Apr 2022",
            "Run 2 · 1 May 2022",
            "Run 3 · 3 May 2022",
            "Run 4 · 5 May 2022",
        ]
        assert all(r["jpBonus"] and r["start"] == content.JP_BONUS_STARTS[r["id"]] for r in rows)

    def test_without_the_game_text_the_fixed_titles_still_name_them(self, monkeypatch):
        with monkeypatch.context() as m:
            m.setattr(content, "_game_titles", dict, raising=False)
            tiles = self.tiles()
        assert tiles[self.ruler] == "Abstract Ruler Summons"
        assert tiles[content.SUMMON_KEY + 417] == "Paid Only: Abstract Ruler Summons"
        names = list(tiles.values())
        assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]


class TestInstallTiles(TestTables):
    """Choose on an install: the game text's summon titles are the ones prepare_data kept beside the names (names/gacha_titles.json).

    That holds whatever process reads them. A check with the install's prepared data left 11 summons as "Summons #N": seven the game text names (the Recollections of Dusk Barrier-Guaranteed summons, a New Chapter Witch summon, the Re[in]carnation Appreciation Gala free summons) and four it does not.
    """

    @pytest.fixture(autouse=True)
    def install_tiles_environment(self, tables_environment, monkeypatch):
        names = self.dir / "names"
        names.mkdir()
        gala = "Re[in]carnation Appreciation Gala Up to 280 Free Summons Campaign"
        (names / "gacha_titles.json").write_text(
            json.dumps(
                {
                    "gacha.title.limited_469": "Recollections of Dusk Conquest Barrier-Guaranteed Summons Vol. 2",
                    "gacha.title.limited_525": "Paid Only New Chapter Unacquired ★★★★ Witch Guaranteed Summons",
                    "gacha.title.limited_528": gala,
                    "gacha.title.limited_529": gala,
                }
            )
        )
        (self.dir / "EntityMMomBannerTable.json").write_text("[]")
        for name, value in (("NAMES_DIR", names), ("REVISIONS_DIR", self.dir / "no-assets")):
            monkeypatch.setattr(config, name, value, raising=False)
        day = 86_400_000
        listed = [
            {"id": i, "asset": f"limited_{i}", "start": 1_690_106_400_000 + n * 7 * day} for n, i in enumerate((528, 529, 536, 537, 538))
        ]
        listed += [
            {"id": 469, "asset": "limited_469"},
            {"id": 525, "asset": "limited_525"},
            {"id": 124, "asset": "limited_124", "start": 1_641_002_400_000},
        ]
        (self.save / content.LIST_FILE).write_text(json.dumps({"summons": listed, "homes": []}))

    def test_every_summon_has_a_name(self):
        tiles = {
            tile["id"] - content.SUMMON_KEY: tile["name"]
            for tile in content.catalogue(CONFIG)["summons"]
            if tile["id"] >= content.SUMMON_KEY
        }
        assert [n for n in tiles.values() if n.startswith("Summons #")] == []
        assert tiles[469] == "Recollections of Dusk Conquest Barrier-Guaranteed Summons Vol. 2"
        assert tiles[124] == "New Year's Holidays Guaranteed Free Summons"
        assert tiles[538] == "Re[in]carnation Appreciation Gala Up to 280 Free Summons Campaign · Run 5 · 20 Aug 2023"
        names = list(tiles.values())
        assert len(names) == len(set(names)), names

    def test_every_summon_has_a_name_without_the_game_text(self):
        # Data an earlier Bunker prepared (no gacha_titles.json), read where the game's text is not: the fixed
        # titles name them all until prepare_data runs again.
        (config.NAMES_DIR / "gacha_titles.json").unlink()
        tiles = [tile["name"] for tile in content.catalogue(CONFIG)["summons"] if tile["id"] >= content.SUMMON_KEY]
        assert [n for n in tiles if n.startswith("Summons #")] == []
        assert len(tiles) == len(set(tiles)), tiles


class TestActive:
    """active.json keeps the choices, also when Mods or Gift rebuild the game data under the same label.

    The server's content.json beside the save follows them.
    """

    def test_saved_grouped_choices_restore_only_previously_open_copies(self, monkeypatch):
        tables = {"MomBanner": [{"MomBannerId": 32, "BannerAssetName": "limited_34"}]}
        monkeypatch.setattr(content, "_table", lambda name: tables.get(name, []))
        choices = content.everything()
        choices["record"] = {"mode": "choose", "ids": [510]}
        choices["variation"] = {"mode": "choose", "ids": [317]}
        assert content.saved_choices(choices, CONFIG) == choices
        tables["EventQuestChapter"] = [
            {"EventQuestChapterId": key, "EndDatetime": content.TARGET_END_MS} for key in (510, 10000510, 20000510, 317, 10000317)
        ]
        migrated = content.saved_choices(choices, CONFIG)
        assert migrated["record"]["ids"] == [510, 1000510, 2000510]
        assert migrated["variation"]["ids"] == [317, 1000317]
        assert content.saved_choices(migrated, CONFIG) == migrated
        assert content.saved_choices(content.everything(), CONFIG) == content.everything()

    def test_activate_keeps_the_choices(self, tmp_path, monkeypatch):
        folder = tmp_path
        master = folder / "master.bin.e"
        master.write_bytes(b"x")
        candidate = folder / "candidate.bin.e"
        save = folder / "save"
        save.mkdir()
        told = save / content.CHOICE_FILE
        challenges = SimpleNamespace(
            unchallenged=lambda path: path,
            on_activate=lambda *args, **kwargs: None,
            after_activate=lambda *args, **kwargs: None,
            finish=lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(ap, "folder", lambda: folder)
        monkeypatch.setattr(ap, "validate_master", lambda path: None)
        monkeypatch.setattr(config, "find_master_data_bin", lambda: master, raising=False)
        monkeypatch.setattr(config, "MASTERDATA_DIR", folder / "tables", raising=False)
        monkeypatch.setattr(config, "GAME_DB_PATH", save / "game.db", raising=False)
        monkeypatch.setattr(ap.runtime, "prepare_data", lambda: None)
        monkeypatch.setitem(sys.modules, "android_challenges", challenges)
        choices = content.story_only()
        candidate.write_bytes(b"y")
        ap.activate(candidate, ap.CUSTOM, choices)
        assert json.loads((folder / "active.json").read_text())["choices"] == choices
        assert json.loads(told.read_text())["summons"]["mode"] == "none"
        candidate.write_bytes(b"z")
        ap.activate(candidate, ap.CUSTOM)  # as Mods and Gift do
        assert json.loads((folder / "active.json").read_text())["choices"] == choices
        assert json.loads(told.read_text())["summons"]["mode"] == "none"
        candidate.write_bytes(b"w")
        ap.activate(candidate, "Full")
        assert "choices" not in json.loads((folder / "active.json").read_text())
        assert not told.exists()  # a preset (or the calendar, a restored copy) is not Content's
