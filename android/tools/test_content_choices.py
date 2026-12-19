#!/usr/bin/env python3
"""Pod Programs › Content's choices (android_content): All, None or chosen
summons and events, turned into the patcher's lists. Needs the Android Python
requirements."""
from pathlib import Path
import json, sys, tempfile, unittest
from unittest import mock

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import android_content as content  # noqa: E402
import android_patcher as ap  # noqa: E402
from web import config  # noqa: E402
from patcher.patch_masterdata import parse_id_list  # noqa: E402
from test_presets import CHAPTERS, CONFIG, MEDAL_TABLES  # noqa: E402


def lists(arguments):
    """{flag: set of IDs} for the ID-list flags."""
    out = {}
    for flag in ("--event-quests", "--banners", "--exchange-shops", "--premium-shops"):
        out[flag] = set(parse_id_list(arguments[arguments.index(flag) + 1]))
    return out


class Tables(unittest.TestCase):
    """The game data's tables and the save folder, in a temporary folder."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "EntityMEventQuestChapterTable.json").write_text(json.dumps(CHAPTERS))
        for name, rows in MEDAL_TABLES.items():
            (self.dir / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        patch = mock.patch.object(config, "MASTERDATA_DIR", self.dir, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.save = self.dir / "save"
        self.save.mkdir()
        patch = mock.patch.object(config, "GAME_DB_PATH", self.save / "game.db", create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def build(self, choices):
        return lists(content.arguments(content.normal(choices, CONFIG), CONFIG))


class Choices(Tables):
    def test_jp_stock_uses_the_summon_home_and_keeps_exchanges_aligned(self):
        rows = [
            (32, 23, 134, "main_quest_vh_mom_banner_916"),
            (27, 1, 34, "limited_34"), (35, 1, 36, "limited_36"),
            (38, 1, 38, "limited_38"), (56, 1, 44, "limited_44"),
            (59, 1, 47, "limited_47"), (62, 1, 40, "limited_40"),
            (20, 1, 31, "limited_31"), (152, 1, 91, "limited_91"),
            (428, 1, 530001, "step_up_530001"), (52, 1, 45, "limited_45"), (6, 1, 8, "limited_08"),
        ]
        table = [dict(MomBannerId=i, DestinationDomainType=domain, DestinationDomainId=gacha,
                      BannerAssetName=asset) for i, domain, gacha, asset in rows]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(table[:2]))
        self.assertEqual(ap._regional_banners(CONFIG), CONFIG)
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(table))
        with mock.patch.object(ap, "folder", return_value=self.dir):
            (self.dir / "config.json").write_text(json.dumps(CONFIG))
            cfg = ap.get_config()
            self.assertEqual(cfg, ap.get_config())
            self.assertEqual(cfg, json.loads((self.dir / "config.json").read_text()))
            custom = dict(CONFIG, GACHA_PREM_1="27, 38")
            (self.dir / "config.json").write_text(json.dumps(custom))
            self.assertEqual(ap.get_config(), custom)
        keys = [i for i, _, _ in content.members(cfg, "summons")]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue({i for i, domain, _, _ in rows if domain == 1} <= set(keys))
        self.assertFalse({32, 91042, 477} & set(keys))
        self.assertEqual(content.paired_shops(cfg, "summons", "SHOPS_GACHA", [428]), [8070])
        chosen = content.normal({"summons": {"mode": "choose", "ids": [27, 428]}}, cfg)
        self.assertTrue({27, 428} <= lists(content.arguments(chosen, cfg))["--banners"])
        self.assertEqual(content.server_choice(chosen, cfg)["summons"]["open"], [34, 530001])
        extra = {"id": 414, "asset": "limited_414", "medal": 8092}
        (self.save / content.LIST_FILE).write_text(json.dumps({"homes": [34, 530001], "summons": [extra]}))
        self.assertIn(content.SUMMON_KEY + 414, content.keys(cfg, "summons"))

    def test_stock_is_unchanged_before_the_tables_are_ready_and_on_global(self):
        self.assertEqual(ap._regional_banners(CONFIG), CONFIG)
        global_home = dict(MomBannerId=32, DestinationDomainType=1, DestinationDomainId=34, BannerAssetName="limited_34")
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps([global_home]))
        self.assertEqual(ap._regional_banners(CONFIG), CONFIG)

    def test_first_deploy_hint_tracks_the_saved_catalogue(self):
        path = self.save / content.LIST_FILE
        self.assertFalse(content.has_summon_list())
        for invalid in ("{", "null", "{}", '{"summons": "pending"}'):
            path.write_text(invalid)
            self.assertFalse(content.has_summon_list())
        path.write_text('{"summons": []}')
        self.assertTrue(content.has_summon_list())
        path.unlink()
        self.assertFalse(content.has_summon_list())

    def test_every_older_preset_builds_the_same_lists(self):
        # A player's saved preset is shown as choices; applying them unchanged must not change the game data.
        for preset, _ in ap.PRESETS + ap.SPLITS:
            self.assertEqual(lists(ap.arguments(preset, CONFIG)), self.build(content.from_preset(preset, CONFIG)), preset)

    def test_none_closes_every_summon_but_the_event_one(self):
        choices = content.everything()
        choices["summons"] = {"mode": "none", "ids": []}
        built = self.build(choices)
        self.assertEqual(built["--banners"], set(content.ids(CONFIG, "GACHA_EVENT")))
        self.assertNotIn(8170, built["--exchange-shops"])  # no summon open: no medal exchanges

    def test_a_chosen_summon_opens_with_its_own_exchange(self):
        first, second = content.members(CONFIG, "summons")[:2]
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [first[0]]}
        built = self.build(choices)
        self.assertIn(first[0], built["--banners"])
        self.assertNotIn(second[0], built["--banners"])
        self.assertIn(content.ids(CONFIG, f"SHOPS_GACHA_{first[1]}")[first[2]], built["--exchange-shops"])
        self.assertNotIn(content.ids(CONFIG, f"SHOPS_GACHA_{second[1]}")[second[2]], built["--exchange-shops"])
        self.assertNotIn(8170, built["--exchange-shops"])  # the exchange of a summon that was not chosen

    def test_only_the_chosen_summons_medal_exchanges_open(self):
        # With 14 of 463 summons chosen the shop listed nearly every summon's exchange: each exchange selling
        # for a summon medal was opened whatever was chosen.
        first, second = content.members(CONFIG, "summons")[:2]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(
            [{"MomBannerId": first[0], "DestinationDomainType": content.GACHA_DOMAIN, "DestinationDomainId": 617}]))
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [first[0]]}
        self.assertIn(8170, self.build(choices)["--exchange-shops"])  # its medal's exchange
        choices["summons"] = {"mode": "choose", "ids": [second[0]]}
        self.assertNotIn(8170, self.build(choices)["--exchange-shops"])
        # One of the server's own summons, chosen by its key.
        key = content.SUMMON_KEY + 617
        extra = [{"key": key, "id": 617, "asset": "", "medal": 8170, "start": None}]
        with mock.patch.object(content, "extra_summons", return_value=extra):
            self.assertIn(8170, content.summon_exchanges(CONFIG, [key]))
            self.assertEqual(content.summon_exchanges(CONFIG, [key + 1]), [])
        choices = content.everything()
        self.assertIn(8170, self.build(choices)["--exchange-shops"])  # All still opens every one

    def test_the_shop_boxes_close_the_exchanges(self):
        choices = content.everything()
        choices["shops"] = {"summons": False, "record": False}
        built = self.build(choices)
        self.assertFalse(set(content.ids(CONFIG, "SHOPS_GACHA_ALL")) & built["--exchange-shops"])
        self.assertFalse(set(content.ids(CONFIG, "SHOPS_EVENT_ALL")) & built["--exchange-shops"])
        self.assertNotIn(8170, built["--exchange-shops"])

    def test_a_chosen_record_event_opens_with_its_shop(self):
        event, n, place = content.members(CONFIG, "record")[3]
        choices = content.story_only()
        choices["record"] = {"mode": "choose", "ids": [event]}
        built = self.build(choices)
        self.assertIn(event, built["--event-quests"])
        self.assertEqual(set(content.ids(CONFIG, "SHOPS_EVENT_ALL")) & built["--exchange-shops"], {content.ids(CONFIG, f"SHOPS_EVENT_{n}")[place]})

    def test_story_only_keeps_the_permanent_chapters(self):
        built = self.build(content.story_only())
        self.assertLessEqual({901, 99001, 300001, 701, 500001, 900001}, built["--event-quests"])
        self.assertFalse(set(content.ids(CONFIG, "EVENTS_REC_ALL")) & built["--event-quests"])

    def test_choices_are_cleaned(self):
        summons = [i for i, _, _ in content.members(CONFIG, "summons")]
        cleaned = content.normal({"summons": {"mode": "choose", "ids": [summons[0], "x", 999999999]},
                                  "record": {"mode": "choose", "ids": []}, "bonus": {"mode": "odd"}}, CONFIG)
        self.assertEqual(cleaned["summons"], {"mode": "choose", "ids": [summons[0]]})
        self.assertEqual(cleaned["record"]["mode"], "none")  # nothing chosen
        self.assertEqual(cleaned["bonus"]["mode"], "all")
        self.assertEqual(content.normal({"summons": {"mode": "choose", "ids": summons}}, CONFIG)["summons"]["mode"], "all")
        with self.assertRaises(ValueError):
            content.normal([], CONFIG)

    def test_labels(self):
        self.assertEqual(content.label(content.normal(content.everything(), CONFIG)), "everything")
        self.assertEqual(content.label(content.normal(content.story_only(), CONFIG)), "story_only")
        self.assertEqual(content.label(content.normal(content.from_preset("Gacha_3", CONFIG), CONFIG)), "custom")


class ServerSummons(Tables):
    """Summons beyond the home banners (weekly summons, multi-steps, those recovered from notices): the server
    lists them (summon-list.json), Content lists them after the home banners, and the server closes those the
    choices leave out (content.json). Summons on None left about 250 of them on the Summons screen."""

    def setUp(self):
        super().setUp()
        homes = content.members(CONFIG, "summons")
        self.home, self.other_home = homes[0][0], homes[1][0]
        # Home banner rows: two configured summons (gacha 34 and 38), the event summon (891: gacha 200003), and
        # a live home the old presets omitted (77), its rerun and a parked placeholder.
        rows = [{"MomBannerId": self.home, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"},
                {"MomBannerId": self.other_home, "DestinationDomainType": 1, "DestinationDomainId": 38, "BannerAssetName": "limited_38"},
                {"MomBannerId": 891, "DestinationDomainType": 1, "DestinationDomainId": 200003, "BannerAssetName": "common_200003"},
                {"MomBannerId": 99997, "DestinationDomainType": 1, "DestinationDomainId": 77, "BannerAssetName": "limited_77", "StartDatetime": 4090788000000},
                {"MomBannerId": 99998, "DestinationDomainType": 1, "DestinationDomainId": 80, "BannerAssetName": "limited_77", "StartDatetime": 1668132000000},
                {"MomBannerId": 99999, "DestinationDomainType": 1, "DestinationDomainId": 77, "BannerAssetName": "limited_77", "StartDatetime": 1662688800000}]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(rows))
        listed = [{"id": 10001, "asset": "limited_10001", "medal": 8036},  # a weekly summon
                  {"id": 35, "asset": "limited_35", "follows": 34},       # the paid-only twin of a home banner's summon
                  {"id": 78, "asset": "limited_78", "follows": 77},
                  {"id": 9034, "asset": "limited_34"},                    # a rerun on a home banner's art
                  {"id": 123, "asset": "limited_123"}]                    # a summon recovered from its notice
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
        self.assertEqual(keys, homes + [self.weekly, self.twin, content.SUMMON_KEY + 78, self.notice])
        choices = content.everything()
        self.assertEqual(content.counts(content.normal(choices, CONFIG), CONFIG)["summons"], (len(homes) + 4, len(homes) + 4))
        choices["summons"] = {"mode": "choose", "ids": [self.home, self.notice]}
        self.assertEqual(content.counts(content.normal(choices, CONFIG), CONFIG)["summons"], (2, len(homes) + 4))
        # Every home banner chosen is not every summon any more.
        choices["summons"] = {"mode": "choose", "ids": homes}
        self.assertEqual(content.normal(choices, CONFIG)["summons"]["mode"], "choose")
        choices["summons"] = {"mode": "choose", "ids": keys}
        self.assertEqual(content.normal(choices, CONFIG)["summons"]["mode"], "all")

    def test_none_tells_the_server_to_close_every_other_summon(self):
        choices = content.everything()
        choices["summons"] = {"mode": "none", "ids": []}
        self.assertEqual(self.told(choices), {"mode": "none", "open": [200003]})  # the event summon stays

    def test_a_chosen_server_summon_stays_open_and_out_of_the_patchers_lists(self):
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [self.home, self.notice, self.twin]}
        built = self.build(choices)
        self.assertEqual(built["--banners"], {self.home, *content.ids(CONFIG, "GACHA_EVENT")})
        self.assertEqual(self.told(choices), {"mode": "choose", "open": [34, 35, 123, 200003]})

    def test_all_leaves_the_server_summons_open(self):
        self.assertEqual(self.told(content.everything())["mode"], "all")
        for before_start in (False, True):
            if before_start:
                (self.save / content.LIST_FILE).unlink()
            for args in (self.build(content.everything()), lists(ap.arguments("Full", CONFIG))):
                self.assertEqual(args["--banners"] & {99997, 99998, 99999}, {99999})

    def test_hiding_one_paid_banner_keeps_unrelated_homes_and_their_twins(self):
        choices = content.everything()
        choices["summons"] = {"mode": "choose", "ids": [k for k in content.keys(CONFIG, "summons") if k != self.twin]}
        self.assertEqual(self.told(choices), {"mode": "choose", "open": [34, 77, 78, 123, 10001, 200003]})
        self.assertIn(99999, self.build(choices)["--banners"])
        # Restoring before the server has regenerated the list must not silently reopen 35.
        (self.save / content.LIST_FILE).unlink()
        self.assertEqual(self.told(choices), {"mode": "choose", "open": [34, 77, 78, 123, 10001, 200003]})
        self.assertIn(99999, self.build(choices)["--banners"])

    def test_a_summon_the_server_has_not_listed_yet_stays_chosen(self):
        # After an update the launcher rebuilds the game data before the server starts.
        (self.save / content.LIST_FILE).unlink()
        choices = content.story_only()
        choices["summons"] = {"mode": "choose", "ids": [self.notice]}
        self.assertEqual(content.normal(choices, CONFIG)["summons"], {"mode": "choose", "ids": [self.notice]})
        self.assertEqual(self.told(choices)["open"], [123, 200003])


class SummonTiles(Tables):
    """Summons' names in Choose. The game text swaps the two Abstract Ruler summons' titles and names a paid-only
    twin as its regular summon; the weekly summons and free summon days share one title. Choose showed two
    "Paid Only: Abstract Ruler Summons" tiles (and dozens of pairs alike), so a player deselecting one still saw
    the other on the Summons screen."""

    def setUp(self):
        super().setUp()
        homes = content.members(CONFIG, "summons")
        self.ruler, self.witch = homes[0][0], homes[1][0]
        rows = [{"MomBannerId": self.ruler, "DestinationDomainType": 1, "DestinationDomainId": 416, "BannerAssetName": "limited_416",
                 "StartDatetime": self.at(2022, 9, 30)},
                {"MomBannerId": self.witch, "DestinationDomainType": 1, "DestinationDomainId": 99, "BannerAssetName": "limited_99",
                 "StartDatetime": self.at(2021, 10, 21)}]
        (self.dir / "EntityMMomBannerTable.json").write_text(json.dumps(rows))
        names = self.dir / "names"
        names.mkdir()
        # The names as prepare_data extracts them: a home banner by the game text of its art.
        (names / "gacha_banners.json").write_text(json.dumps({"records": [
            {"id": self.ruler, "name": "Paid Only: Abstract Ruler Summons", "name_found": True},
            {"id": self.witch, "name": "Abstract Witch Summons", "name_found": True}]}))
        (names / "consumables.json").write_text(json.dumps({"records": [{"id": 8015, "name": "Shard (Abstract Witch)", "name_found": True}]}))
        patch = mock.patch.object(config, "NAMES_DIR", names, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        game = {"limited_416": "Paid Only: Abstract Ruler Summons", "limited_417": "Abstract Ruler Summons",
                "limited_99": "Abstract Witch Summons", "limited_10001": "Weekly Summons A", "limited_10004": "Weekly Summons A",
                "limited_456": "New Year's Celebration Free 10x Summons Daily",
                "limited_457": "New Year's Celebration Free 10x Summons Daily", "limited_9001": "Halloween Lucky Summons"}
        patch = mock.patch.object(content, "_game_titles", lambda: {"gacha.title." + k: v for k, v in game.items()}, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        listed = [{"id": 417, "asset": "limited_417", "medal": 8105, "start": self.at(2022, 9, 30)},  # the paid-only one
                  {"id": 100, "asset": "limited_100", "medal": 8015, "start": self.at(2021, 10, 21)},  # no title: its shard's
                  {"id": 10001, "asset": "limited_10001", "medal": 8036, "start": self.at(2022, 3, 1)},
                  {"id": 10004, "asset": "limited_10004", "medal": 8037, "start": self.at(2022, 4, 5)},
                  {"id": 456, "asset": "limited_456", "start": self.at(2023, 1, 7)},
                  {"id": 457, "asset": "limited_457", "start": self.at(2023, 1, 14)},
                  {"id": 9001, "asset": "limited_9001"}]  # no date: a summon the game text alone names
        (self.save / content.LIST_FILE).write_text(json.dumps({"summons": listed, "homes": [416, 99], "paid": [417, 100]}))

    @staticmethod
    def at(year, month, day):
        from datetime import datetime, timezone
        return int(datetime(year, month, day, 10, tzinfo=timezone.utc).timestamp() * 1000)

    def tiles(self):
        return {tile["id"]: tile["name"] for tile in content.catalogue(CONFIG)["summons"]}

    def test_visual_picker_preserves_choices_and_excludes_placeholder_dates(self):
        classic = content.catalogue(CONFIG)
        visual = content.catalogue(CONFIG, browse=True)
        for family in classic:
            self.assertEqual([r["id"] for r in classic[family]], [r["id"] for r in visual[family]])
            self.assertFalse(any("start" in r or "paid" in r for r in classic[family]))
        rows = {r["id"]: r for r in visual["summons"]}
        self.assertIs(rows[self.ruler]["paid"], False)
        self.assertIs(rows[content.SUMMON_KEY + 417]["paid"], True)
        self.assertEqual(rows[content.SUMMON_KEY + 417]["start"], self.at(2022, 9, 30))
        self.assertNotIn("start", rows[content.SUMMON_KEY + 9001])
        (self.save / content.LIST_FILE).unlink()
        self.assertFalse(any("paid" in r for r in content.catalogue(CONFIG, browse=True)["summons"]))

    def test_event_titles_match_the_cover_and_keep_the_game_name_for_search(self):
        item = content.members(CONFIG, "variation")[0][0]
        chapter = {"id": item, "name": "Variation: A. Dynast", "name_found": True}
        (config.NAMES_DIR / "event_quests.json").write_text(json.dumps({"records": [chapter]}))
        row = content.catalogue(CONFIG, browse=True)["variation"][0]
        self.assertEqual(row["name"], "Variation: Aurora Dynast")
        self.assertEqual(row["alias"], chapter["name"])
        self.assertEqual(content._level(4), "EX Hard")

    def test_visual_filter_data_joins_sequences_once(self):
        import bunker_content
        catalogue = {f: [] for f, _, _ in content.FAMILIES}
        catalogue["record"] = [{"id": 8}]
        catalogue["summons"] = [{"id": 7, "ref": "/schedule/summon/77"}]
        chapters = {8: {"EventQuestSequenceGroupId": 9, "StartDatetime": self.at(2023, 1, 10)}}
        tables = {
            "EventQuestSequenceGroup": [
                {"EventQuestSequenceGroupId": 9, "DifficultyType": d, "EventQuestSequenceId": d}
                for d in [2, 1]],
            "EventQuestSequence": [{"EventQuestSequenceId": i} for i in (1, 1, 2, 3)],
        }
        with mock.patch.object(content, "_table", side_effect=tables.get) as load:
            bunker_content.browse_info(catalogue, {7: (77, self.at(2099, 1, 1))}, None, chapters)
        self.assertEqual(load.call_count, 2)
        self.assertEqual(catalogue["record"][0]["quests"], 3)
        self.assertEqual(catalogue["record"][0]["levels"], [content._level(1), content._level(2)])
        self.assertEqual(catalogue["summons"], [{"id": 7, "ref": "/schedule/summon/77"}])

    def test_prices_and_character_filters_follow_the_banner_not_its_shared_shard(self):
        import bunker_content as bc

        data = {"416": {"asset": "limited_416", "medal": 8109, "costumes": [10], "only": True, "draws": [
                    {"currency": 3, "n": 10, "price": 3000, "stars": 3, "fixed": 1, "limit": 5},
                    {"currency": 3, "n": 10}, None]},
                "99": {"asset": "limited_99", "medal": 8109, "costumes": [11], "draws": [
                    {"currency": 2, "n": 10, "price": 0, "step": 1}]},
                "417": {"asset": "wrong_region", "medal": 8109, "costumes": [10], "draws": [
                    {"currency": 2, "n": 10, "price": 0}]}}
        (self.save / "summon-details.json").write_text(json.dumps(data))
        (self.dir / "EntityMCostumeTable.json").write_text(json.dumps([
            {"CostumeId": 10, "CharacterId": 3}, {"CostumeId": 11, "CharacterId": 4}]))
        rows = content.catalogue(CONFIG)["summons"]
        by_id = {r["id"]: r for r in rows}
        with mock.patch.object(content, "_cards", side_effect=lambda ids: ids), mock.patch("bunker_ui.names", return_value={}):
            info = bc.summon_info(by_id[self.ruler], rows)
            self.assertEqual(info["featured"], [(content.COSTUME, 10)])
            self.assertEqual(info["draws"], [{**data["416"]["draws"][0], "bonuses": [], "ticket": ""}])
            self.assertEqual([r["id"] for r in info["shared"]], [self.witch])
            self.assertEqual(bc.summon_info(by_id[content.SUMMON_KEY + 417], rows), {})
        with mock.patch.object(content, "_names", side_effect=lambda name: {3: "A", 4: "B"} if name == "characters" else {}):
            index = bc.search_index(CONFIG, facets=True)
        self.assertEqual(index[self.ruler]["featured"], ["A"])
        self.assertFalse(index[self.ruler]["free"])
        self.assertEqual(index[self.witch]["featured"], ["B"])
        self.assertTrue(index[self.witch]["free"] and index[self.witch]["steps"])
        self.assertNotIn("featured", index[content.SUMMON_KEY + 417])
        (self.save / "summon-details.json").unlink()
        self.assertEqual(bc.summon_info(by_id[self.ruler], rows), {})

    def test_quest_detail_uses_peak_force_and_stamina_for_one_clear_of_each_quest(self):
        tables = {
            "EventQuestChapter": [{"EventQuestChapterId": 8, "EventQuestSequenceGroupId": 9}],
            "EventQuestSequenceGroup": [
                {"EventQuestSequenceGroupId": 9, "EventQuestSequenceId": i, "DifficultyType": i} for i in (1, 2)],
            "EventQuestSequence": [{"EventQuestSequenceId": 1, "QuestId": 3}, {"EventQuestSequenceId": 1, "QuestId": 4},
                                   {"EventQuestSequenceId": 2, "QuestId": 5}],
            "Quest": [{"QuestId": 3, "Stamina": 8, "RecommendedDeckPower": 10000},
                      {"QuestId": 4, "Stamina": 10, "RecommendedDeckPower": 15000}, {"QuestId": 5}],
        }
        with mock.patch.object(content, "catalogue", return_value={"variation": [{"id": 8}]}), \
                mock.patch.object(content, "_table", side_effect=lambda name: tables.get(name, [])):
            levels = content.details(CONFIG, "variation", 8)["levels"]
        self.assertEqual(levels, [{"title": content._level(1), "n": 2, "low": 10000, "high": 15000, "stamina": 18},
                                  {"title": content._level(2), "n": 1}])

    def test_abstract_rulers_two_tiles_have_their_own_names(self):
        tiles = self.tiles()
        self.assertEqual(tiles[self.ruler], "Abstract Ruler Summons")  # the regular one (summon 416)
        self.assertEqual(tiles[content.SUMMON_KEY + 417], "Paid Only: Abstract Ruler Summons")

    def test_paid_abyssal_twins_are_named_by_art_not_their_shared_shard(self):
        path = self.save / content.LIST_FILE
        listed = json.loads(path.read_text())
        listed["summons"].extend({"id": i, "asset": f"limited_{i}", "medal": 8109} for i in (423, 424, 425))
        listed["paid"].extend([424, 425])
        path.write_text(json.dumps(listed))
        shared = "Abyssal Weapon/Prisoner Summons"
        with mock.patch.object(content, "_game_titles", return_value={f"gacha.title.limited_{i}": shared for i in (423, 424, 425)}):
            tiles = {r["id"] - content.SUMMON_KEY: r for r in content.catalogue(CONFIG, browse=True)["summons"]}
        for i, title in [(423, shared), (424, "Paid Only: Abyssal Weapon Summons"), (425, "Paid Only: Abyssal Prisoner Summons")]:
            self.assertEqual(tiles[i]["name"], title)
            self.assertEqual(tiles[i]["ref"], f"/schedule/summon/{i}")
            self.assertIn(f"/limited_{i}/", tiles[i]["art"])
            self.assertEqual(tiles[i]["paid"], i != 423)

    def test_summons_of_one_name_are_told_apart(self):
        tiles, key = self.tiles(), content.SUMMON_KEY
        self.assertEqual(tiles[self.witch], "Abstract Witch Summons")
        self.assertEqual(tiles[key + 100], "Abstract Witch Summons · Paid gems")  # a paid-only twin of the same month
        self.assertEqual((tiles[key + 10001], tiles[key + 10004]), ("Weekly Summons A · Mar 2022", "Weekly Summons A · Apr 2022"))
        self.assertEqual((tiles[key + 456], tiles[key + 457]), ("New Year's Celebration Free 10x Summons Daily · 7 Jan 2023",
                                                                 "New Year's Celebration Free 10x Summons Daily · 14 Jan 2023"))
        self.assertEqual(tiles[key + 9001], "Halloween Lucky Summons")
        names = list(tiles.values())
        self.assertEqual(len(names), len(set(names)), [n for n in names if names.count(n) > 1])

    def test_without_the_game_text_the_fixed_titles_still_name_them(self):
        with mock.patch.object(content, "_game_titles", lambda: {}, create=True):
            tiles = self.tiles()
        self.assertEqual(tiles[self.ruler], "Abstract Ruler Summons")
        self.assertEqual(tiles[content.SUMMON_KEY + 417], "Paid Only: Abstract Ruler Summons")
        names = list(tiles.values())
        self.assertEqual(len(names), len(set(names)), [n for n in names if names.count(n) > 1])


class InstallTiles(Tables):
    """Choose on an install: the game text's summon titles are the ones prepare_data kept beside the names
    (names/gacha_titles.json), whatever process reads them. A check with the install's prepared data left 11
    summons as "Summons #N": seven the game text names (the Recollections of Dusk Barrier-Guaranteed summons, a
    New Chapter Witch summon, the Re[in]carnation Appreciation Gala free summons) and four it does not."""

    def setUp(self):
        super().setUp()
        names = self.dir / "names"
        names.mkdir()
        gala = "Re[in]carnation Appreciation Gala Up to 280 Free Summons Campaign"
        (names / "gacha_titles.json").write_text(json.dumps({
            "gacha.title.limited_469": "Recollections of Dusk Conquest Barrier-Guaranteed Summons Vol. 2",
            "gacha.title.limited_525": "Paid Only New Chapter Unacquired ★★★★ Witch Guaranteed Summons",
            "gacha.title.limited_528": gala, "gacha.title.limited_529": gala}))
        (self.dir / "EntityMMomBannerTable.json").write_text("[]")
        for name, value in (("NAMES_DIR", names), ("REVISIONS_DIR", self.dir / "no-assets")):
            patch = mock.patch.object(config, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        day = 86_400_000
        listed = [{"id": i, "asset": f"limited_{i}", "start": 1_690_106_400_000 + n * 7 * day}
                  for n, i in enumerate((528, 529, 536, 537, 538))]
        listed += [{"id": 469, "asset": "limited_469"}, {"id": 525, "asset": "limited_525"},
                   {"id": 124, "asset": "limited_124", "start": 1_641_002_400_000}]
        (self.save / content.LIST_FILE).write_text(json.dumps({"summons": listed, "homes": []}))

    def test_catalogue_cache_hits_and_invalidates_on_files_cfg_and_text_revision(self):
        with mock.patch.object(content, "_build_catalogue", wraps=content._build_catalogue) as build:
            first = content.catalogue(CONFIG)
            second = content.catalogue(CONFIG)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(first, second)
            path = self.save / content.LIST_FILE
            listed = json.loads(path.read_text())
            listed["summons"].append({"id": 9999, "asset": "limited_9999", "medal": 8037})
            path.write_text(json.dumps(listed))
            changed = content.catalogue(CONFIG)
            self.assertEqual(build.call_count, 2)
            self.assertNotEqual(changed, first)
            content.catalogue(dict(CONFIG, GACHA_PREM_1="27"))
            self.assertEqual(build.call_count, 3)
            import bunker_text
            with bunker_text.extra({"test.cache.bump": "x"}):
                content.catalogue(CONFIG)
            self.assertEqual(build.call_count, 4)

    def test_every_summon_has_a_name(self):
        tiles = {tile["id"] - content.SUMMON_KEY: tile["name"] for tile in content.catalogue(CONFIG)["summons"]
                 if tile["id"] >= content.SUMMON_KEY}
        self.assertEqual([n for n in tiles.values() if n.startswith("Summons #")], [])
        self.assertEqual(tiles[469], "Recollections of Dusk Conquest Barrier-Guaranteed Summons Vol. 2")
        self.assertEqual(tiles[124], "New Year's Holidays Guaranteed Free Summons")
        self.assertEqual(tiles[538], "Re[in]carnation Appreciation Gala Up to 280 Free Summons Campaign · 20 Aug 2023")
        names = list(tiles.values())
        self.assertEqual(len(names), len(set(names)), names)

    def test_every_summon_has_a_name_without_the_game_text(self):
        # Data an earlier Bunker prepared (no gacha_titles.json), read where the game's text is not: the fixed
        # titles name them all until prepare_data runs again.
        (config.NAMES_DIR / "gacha_titles.json").unlink()
        tiles = [tile["name"] for tile in content.catalogue(CONFIG)["summons"] if tile["id"] >= content.SUMMON_KEY]
        self.assertEqual([n for n in tiles if n.startswith("Summons #")], [])
        self.assertEqual(len(tiles), len(set(tiles)), tiles)


class CacheInputs(unittest.TestCase):
    """Catalogue cache keys include the game-text fallback and browse art inputs."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.master = self.root / "masterdata"
        self.names = self.root / "names"
        self.save = self.root / "save"
        self.assets = self.root / "server" / "assets"
        for folder in (self.master, self.names, self.save, self.assets / "revisions" / "0" / "assetbundle" / "ui" / "gacha" / "en"):
            folder.mkdir(parents=True, exist_ok=True)
        patches = [
            mock.patch.object(config, "MASTERDATA_DIR", self.master, create=True),
            mock.patch.object(config, "NAMES_DIR", self.names, create=True),
            mock.patch.object(config, "GAME_DB_PATH", self.save / "game.db", create=True),
            mock.patch.object(config, "ASSETS_DIR", self.assets, create=True),
            mock.patch.object(config, "REVISIONS_DIR", self.assets / "revisions", create=True),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_browse_key_tracks_assetbundle_and_campaign_thumb_inputs(self):
        import android_calendar
        before = content._catalogue_key(CONFIG, browse=True)
        art = self.assets / "revisions" / "0" / "assetbundle" / "ui" / "gacha" / "en" / "limited_04" / "mom_banner.assetbundle"
        art.parent.mkdir(parents=True)
        art.write_bytes(b"art")
        # No optional JP campaign rows in this fixture: artwork is not part of the key.
        self.assertEqual(content._catalogue_key(CONFIG, browse=True), before)
        # A stock banner enables japanese_campaigns()/optional rows, so artwork now matters.
        (self.master / "EntityMMomBannerTable.json").write_text(json.dumps([
            {"MomBannerId": 32, "DestinationDomainType": 1, "DestinationDomainId": 34, "BannerAssetName": "limited_34"},
        ]))
        with_optional = content._catalogue_key(CONFIG, browse=True)
        self.assertNotEqual(with_optional, before)
        art.write_bytes(b"art2")
        with_art = content._catalogue_key(CONFIG, browse=True)
        self.assertNotEqual(with_art, with_optional)
        variant = art.with_name("banner.assetbundle")
        variant.write_bytes(b"banner")
        with_variant = content._catalogue_key(CONFIG, browse=True)
        self.assertNotEqual(with_variant, with_art)
        japanese = self.assets / "revisions" / "0" / "assetbundle" / "ui" / "gacha" / "ja" / "limited_04" / "mom_banner.assetbundle"
        japanese.parent.mkdir(parents=True)
        japanese.write_bytes(b"jp")
        with_jp = content._catalogue_key(CONFIG, browse=True)
        self.assertNotEqual(with_jp, with_variant)
        with mock.patch.object(android_calendar, "campaign_thumb", lambda path: None):
            self.assertNotEqual(content._catalogue_key(CONFIG, browse=True), with_jp)
        # A symlink loop in an art path is an invalid snapshot, not an exception.
        loop = art.parent / "loop"
        loop.symlink_to(loop)
        content._catalogue_key(CONFIG, browse=True)

    def test_game_text_cache_invalidation_helper_drops_only_target(self):
        from tools import extract_names
        cache = extract_names._BUNDLE_ENTRY_CACHE
        key1 = (str(self.root.resolve()), "gacha_title", ("",))
        key2 = (str(self.root.resolve()), "other", ("",))
        cache[key1] = {"a": "b"}
        cache[key2] = {"c": "d"}
        try:
            extract_names.invalidate_bundle_entries(self.root, "gacha_title", [""])
            self.assertNotIn(key1, cache)
            self.assertIn(key2, cache)
        finally:
            cache.pop(key1, None)
            cache.pop(key2, None)

    def test_game_text_fallback_key_tracks_bundle_files_and_kept_titles_skip_it(self):
        from tools import extract_names
        text_root = self.assets / "revisions" / "0" / "assetbundle" / "text" / "en"
        text_root.mkdir(parents=True)
        bundle = text_root / "gacha_title.assetbundle"
        bundle.write_bytes(b"one")

        def load(root, key, dirs):
            path = Path(root) / "gacha_title.assetbundle"
            return {"gacha.title.limited_1": path.read_text()} if path.is_file() else {}

        with mock.patch.object(extract_names, "load_bundle_entries", side_effect=load):
            first = content._catalogue_key(CONFIG, browse=False)
            self.assertEqual(content._game_titles(), {"gacha.title.limited_1": "one"})
            bundle.write_bytes(b"two two")
            second = content._catalogue_key(CONFIG, browse=False)
            self.assertNotEqual(second, first)
            self.assertEqual(content._game_titles(), {"gacha.title.limited_1": "two two"})
            # Discovered/generated child roots and possession bundles are tracked too.
            possession = text_root / "possession"
            possession.mkdir()
            (possession / "gacha_title.assetbundle").write_bytes(b"possession-one")
            with_possession = content._catalogue_key(CONFIG, browse=False)
            self.assertNotEqual(with_possession, second)
            (possession / "gacha_title.assetbundle").write_bytes(b"possession-two-longer")
            self.assertNotEqual(content._catalogue_key(CONFIG, browse=False), with_possession)
            other = text_root / "other"
            other.mkdir()
            (other / "gacha_title.assetbundle").write_bytes(b"other-one")
            with_other = content._catalogue_key(CONFIG, browse=False)
            (other / "gacha_title.assetbundle").write_bytes(b"other-two-longer")
            self.assertNotEqual(content._catalogue_key(CONFIG, browse=False), with_other)
            # Kept titles skip the game-text fallback entirely.
            (self.names / "gacha_titles.json").write_text(json.dumps({"gacha.title.kept": "Kept"}))
            kept_key = content._catalogue_key(CONFIG, browse=False)
            bundle.write_bytes(b"three three")
            self.assertEqual(content._catalogue_key(CONFIG, browse=False), kept_key)
            self.assertEqual(content._game_titles(), {"gacha.title.kept": "Kept"})

    def test_game_titles_invalidates_extract_names_bundle_cache(self):
        from tools import extract_names
        text_root = self.assets / "revisions" / "0" / "assetbundle" / "text" / "en"
        text_root.mkdir(parents=True)
        with mock.patch.object(extract_names, "invalidate_bundle_entries") as invalidate, \
                mock.patch.object(extract_names, "load_bundle_entries", return_value={}):
            self.assertEqual(content._game_titles(), {})
        invalidate.assert_called_once_with(text_root, "gacha_title", [""])


class CacheIsolation(unittest.TestCase):
    """Patcher config/active snapshots hand callers isolated nested structures."""

    def test_get_config_and_active_label_isolate_nested_mutations(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        folder = root / "patcher"
        folder.mkdir()
        (folder / "config.json").write_text(json.dumps(CONFIG))
        master = root / "master.bin.e"
        master.write_bytes(b"master")
        save = root / "save"
        save.mkdir()
        with mock.patch.object(ap, "folder", lambda: folder), \
                mock.patch.object(ap, "_regional_banners", lambda stock: stock), \
                mock.patch.object(ap, "_content_defaults", lambda cfg, stock: cfg), \
                mock.patch.object(config, "MASTERDATA_DIR", folder / "tables", create=True), \
                mock.patch.object(config, "GAME_DB_PATH", save / "game.db", create=True):
            first = ap.get_config()
            self.assertIsInstance(first["GACHA_PREM_ALL"], list)
            first["GACHA_PREM_ALL"].append("MUTATED")
            second = ap.get_config()
            self.assertEqual(second["GACHA_PREM_ALL"], CONFIG["GACHA_PREM_ALL"])
            active = {"label": "Custom", "sha256": "x",
                      "choices": {"summons": {"mode": "choose", "ids": [1]}, "shops": {"summons": True, "record": True}}}
            ap.runtime.write_json(folder / "active.json", active)
            loaded = ap.active_label()
            loaded["choices"]["summons"]["ids"].append(999)
            self.assertEqual(ap.active_label()["choices"]["summons"]["ids"], [1])


class Active(unittest.TestCase):
    """active.json keeps the choices, also when Mods or Gift rebuild the game data under the same label; the
    server's content.json beside the save follows them."""

    def test_activate_keeps_the_choices(self):
        folder = Path(tempfile.mkdtemp())
        master = folder / "master.bin.e"
        master.write_bytes(b"x")
        candidate = folder / "candidate.bin.e"
        save = folder / "save"
        save.mkdir()
        told = save / content.CHOICE_FILE
        with mock.patch.object(ap, "folder", lambda: folder), mock.patch.object(ap, "validate_master", lambda path: None), \
                mock.patch.object(config, "find_master_data_bin", lambda: master, create=True), \
                mock.patch.object(config, "MASTERDATA_DIR", folder / "tables", create=True), \
                mock.patch.object(config, "GAME_DB_PATH", save / "game.db", create=True), \
                mock.patch.object(ap.runtime, "prepare_data", lambda: None), \
                mock.patch.dict(sys.modules, {"android_challenges": mock.Mock(unchallenged=lambda m: m)}):
            choices = content.story_only()
            candidate.write_bytes(b"y")
            ap.activate(candidate, ap.CUSTOM, choices)
            self.assertEqual(json.loads((folder / "active.json").read_text())["choices"], choices)
            self.assertEqual(json.loads(told.read_text())["summons"]["mode"], "none")
            candidate.write_bytes(b"z")
            ap.activate(candidate, ap.CUSTOM)  # as Mods and Gift do
            self.assertEqual(json.loads((folder / "active.json").read_text())["choices"], choices)
            self.assertEqual(json.loads(told.read_text())["summons"]["mode"], "none")
            candidate.write_bytes(b"w")
            ap.activate(candidate, "Full")
            self.assertNotIn("choices", json.loads((folder / "active.json").read_text()))
            self.assertFalse(told.exists())  # a preset (or the calendar, a restored copy) is not Content's


if __name__ == "__main__":
    unittest.main()
