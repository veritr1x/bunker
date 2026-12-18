"""Design preferences, regional assets, and Pod Programs to Archive navigation."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from types import SimpleNamespace
import unittest

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
import bunker_ui  # noqa: E402
from archive import catalogue  # noqa: E402
from archive.content import Archive  # noqa: E402
from archive.regions import art_variants, event_bundles, language_root  # noqa: E402
from archive.schedule import LAUNCH, Stored, with_additional_summons  # noqa: E402


class VisualDesign(unittest.TestCase):
    def test_visual_by_default_and_explicit_desktop_preference_wins(self):
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()), cookies={})
        self.assertTrue(bunker_ui.enabled(request))
        request.cookies["lunar_design"] = "classic"
        self.assertFalse(bunker_ui.enabled(request))
        request.cookies["lunar_design"] = "new"
        self.assertTrue(bunker_ui.enabled(request))
        request.app.state.new_design = lambda: False
        self.assertFalse(bunker_ui.enabled(request))
        request.cookies.clear()
        request.app.state.new_design = lambda: True
        self.assertTrue(bunker_ui.enabled(request))

    def test_exact_record_id_even_when_two_weapons_share_a_model(self):
        record = dict(matched_text_key="weapons.name.replace.wp001516", weapon_actor_asset_id="wp001517")
        self.assertEqual(bunker_ui.entry("weapon", record), "/records?tab=weapons&q=replace.wp001516")
        self.assertEqual(bunker_ui.entry("costume", dict(costume_actor_asset_id="ch026005")), "/costume/ch026005")
        self.assertFalse(bunker_ui.entry("costume", dict(costume_actor_asset_id="../setup")))
        self.assertEqual(bunker_ui.entry("memoir", dict(PartsGroupId=3)), "/records?tab=memoirs&q=3")
        self.assertEqual(bunker_ui.entry("important", dict(ReportId=8)), "/records?tab=reports&q=8")
        self.assertEqual(bunker_ui.entry("important", dict(CageMemoryId=17)), "/records?tab=archives&q=17")
        self.assertEqual(bunker_ui.entry("debris", dict(ThoughtAssetId=123)), "/records?tab=debris&q=123")

    def test_costume_series_are_unique_and_use_stable_ids(self):
        groups = bunker_ui._SERIES
        ids = [ident for members in groups.values() for ident in members]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), len(bunker_ui._SERIES_BY_ID))
        self.assertEqual(bunker_ui._SERIES_BY_ID[31019], "Abyssal")
        self.assertEqual(bunker_ui._SERIES_BY_ID[21000], "Dissenting")
        for label in ("Guardian", "False Guardian"):
            for ident in groups[label]:
                self.assertEqual(bunker_ui._SERIES_BY_ID[ident], label)

    def test_gem_path_is_the_currency_icon(self):
        self.assertEqual(list(bunker_ui.pictures("symbol", "gem", False, ("ja",))), ["gem/gem/gem_standard"])
        self.assertEqual(list(bunker_ui.pictures("symbol", "../gem", True, ("en",))), [])

    def test_record_uses_its_original_poster_if_the_rerun_art_is_missing(self):
        for rerun, original in ((518, 503), (525, 507), (529, 508), (533, 513)):
            choices = list(art_variants(*event_bundles(rerun)))
            base = "ui/quest/ja/banner/event_banner_{}.assetbundle"
            self.assertLess(choices.index(base.format(rerun)), choices.index(base.format(original)))
        self.assertEqual(len(event_bundles(575)), 2)

    def test_language_selected_from_the_installed_resources(self):
        with TemporaryDirectory() as d:
            bundles = Path(d)
            (bundles / "text/ja").mkdir(parents=True)
            self.assertEqual(language_root(bundles, "text").name, "ja")
            (bundles / "text/en").mkdir()
            self.assertEqual(language_root(bundles, "text").name, "en")
            self.assertEqual(language_root(bundles, "text", "ja").name, "ja")
        self.assertEqual(list(art_variants("ui/gacha/en/x", "ui/gacha/en/y"))[:4],
                         ["ui/gacha/en/x", "ui/gacha/en/y", "ui/gacha/ja/x", "ui/gacha/ja/y"])


class RecordFilters(unittest.TestCase):
    def setUp(self):
        self.archive = Archive(Path("unused.db"), root)
        self.tables = {}
        self.archive.master = lambda table: self.tables.get(table, [])
        self.archive.texts = lambda prefix: {prefix + "318": "Variation: A. Phantom"}

    def test_weapon_rarity_belongs_to_the_catalogue_story(self):
        self.tables["m_catalog_weapon"] = [dict(WeaponId=n) for n in (1, 3, 4)]
        self.tables["m_weapon"] = [
            dict(WeaponId=n, WeaponCategoryType=category, WeaponType=1, AssetVariationId=asset, RarityType=stars)
            for n, category, asset, stars in [(1, 1, 516, 20), (2, 1, 516, 30), (3, 2, 516, 50), (4, 1, 517, 40)]]
        keys = {"wp001516", "replace.wp001516", "wp001517"}
        menu, allowed = catalogue.record_filter(self.archive, "weapons", keys, {"rarity": "2"})
        self.assertEqual(allowed, {"wp001516"})
        self.assertEqual([(o["value"], o["count"]) for o in menu["options"]],
                         [("", 3), ("2", 1), ("4", 1), ("unrated", 1)])
        for choice, expected in (("unrated", {"replace.wp001516"}), ("invalid", keys)):
            self.assertEqual(catalogue.record_filter(self.archive, "weapons", keys, {"rarity": choice})[1], expected)

    def test_event_memberships_are_distinct_and_can_overlap(self):
        self.tables["m_parts"] = [dict(PartsId=i, PartsGroupId=g) for i, g in [(1, 401), (2, 401), (3, 402), (4, 403)]]
        self.tables["m_event_quest_display_item_group"] = [
            dict(EventQuestDisplayItemGroupId=g, PossessionType=t, PossessionId=i)
            for g, t, i in [(7, 4, 1), (7, 4, 2), (7, 1, 4), (7, 4, 0), (8, 4, 1), (8, 4, 3), (9, 4, 4)]]
        self.tables["m_event_quest_chapter"] = [
            dict(EventQuestChapterId=i, EventQuestType=t, EventQuestDisplayItemGroupId=g)
            for i, t, g in [(318, 2, 7), (333, 2, 8), (500, 1, 9)]]
        self.assertEqual(self.archive.memoir_events()["318"], ("Aurora Phantom", {"401"}))
        keys = {"401", "402", "403"}
        for event, expected in [("318", {"401"}), ("333", {"401", "402"}), ("any", {"401", "402"}), ("none", {"403"})]:
            menu, allowed = catalogue.record_filter(self.archive, "memoirs", keys, {"event": event})
            self.assertEqual(allowed, expected)
            self.assertEqual(len(menu["options"]), 5)

    def test_series_search_and_reader_navigation_keep_the_event(self):
        self.archive.memoir_events = lambda: {"318": ("Phantom", {"401", "402", "403", "404"})}
        base = "/records?tab=memoirs"
        groups = [dict(id=g, label=g, count=3, href=base + "&group=" + g) for g in ("0", "1", "2")]
        section = dict(buckets=[dict(tab="memoirs", label="Memoirs", href=base, groups=groups)])

        def view(**params):
            rows = [dict(key=str(401 + i), title="A & B" if i != 2 else "C", group=str(i // 3)) for i in range(9)]
            return catalogue.record_view(self.archive, section, "memoirs", rows, params)

        listing = view(group="0", event="318")
        self.assertEqual([g["count"] for g in listing["groups"]], [3, 1])
        self.assertEqual(listing["all_count"], 4)
        self.assertEqual([row["key"] for row in listing["rows"]], ["401", "402", "403"])
        self.assertEqual(listing["record_filter"]["options"][-1]["href"], base + "&group=0&event=318")
        detail = view(group="0", event="318", entry="401", find="A & B")
        self.assertEqual(detail["count"], 2)
        self.assertEqual(detail["next"], base + "&event=318&group=0&entry=402&find=A+%26+B")
        self.assertEqual(detail["back"], base + "&event=318&group=0&find=A+%26+B&focus=401")
        self.assertEqual(view(event="318", q="0405")["item"]["key"], "405")
        self.assertEqual(view()["shelf"]["href"], base)
        self.assertEqual(view()["groups"], groups)

    def test_no_metadata_leaves_records_accessible(self):
        for tab in ("weapons", "memoirs", "reports"):
            self.assertEqual(catalogue.record_filter(self.archive, tab, {"1"}, {"event": "any"}), (None, {"1"}))


class MobileNavigation(unittest.TestCase):
    def test_rotation_keeps_the_webview_and_draft(self):
        main = root / "android/app/src/main"
        activities = ElementTree.parse(main / "AndroidManifest.xml").findall("application/activity")
        ns = "{http://schemas.android.com/apk/res/android}"
        names = {node.get(ns + "name"): node for node in activities}
        for name in ("MainActivity", "ToolsActivity", "ArchiveActivity"):
            with self.subTest(screen=name):
                config = set(names["." + name].get(ns + "configChanges", "").split("|"))
                self.assertTrue({"orientation", "screenSize", "screenLayout", "smallestScreenSize"} <= config)
                source = (main / "java/org/veritr1x/bunker" / (name + ".java")).read_text(encoding="utf-8")
                self.assertIn("onConfigurationChanged", source)

    def test_close_is_available_to_both_services(self):
        script = (root / "overlays/python/web/static/js/visual.js").read_text(encoding="utf-8")
        self.assertIn('home ? "/bunker/close"', script)
        self.assertIn('link("/bunker/close"', script)
        ios = (root / "ios/launcher/LunarTools.m").read_text(encoding="utf-8")
        close = next(line for line in ios.splitlines() if 'path isEqual:@"/bunker/close"' in line)
        self.assertIn("local:action.request.URL", close)
        self.assertIn("isMainFrame", close)
        self.assertNotIn("!self.archive", close)


class BannerlessSummons(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.path = root / "summon-list.json"
        self.archive = SimpleNamespace(
            revision=root, texts=lambda prefix: {prefix + "limited_35": "Extra summon"},
            master=lambda table: [{"ConsumableItemId": 428, "ShopTransitionGachaId": 34}])
        self.base = Stored({"summons": [{"key": "2021-09", "label": "September", "items": [
            {"id": 34, "title": "Home", "medal": {"id": 11}, "shops": [{"id": 15}]}]}]})

    def test_unavailable_catalogue_leaves_regular_entries_alone(self):
        for contents in (None, "{", "null", '{"summons":[{}, 1, {"id": 35, "asset": "../../file"}]}'):
            if contents:
                self.path.write_text(contents, encoding="utf-8")
            self.assertIs(with_additional_summons(self.archive, self.base, self.path), self.base)

    def test_shared_medals_require_an_exact_match_and_never_guess_an_end_date(self):
        image = self.archive.revision / "assetbundle/ui/gacha/ja/limited_35/banner.assetbundle"
        image.parent.mkdir(parents=True)
        image.touch()
        extra = {"id": 35, "asset": "limited_35", "start": LAUNCH, "follows": 34, "medal": 428}
        data = {"paid": [35], "summons": [extra, extra, dict(extra, id=34), dict(extra, id=36, medal=7, start=None)]}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        result = with_additional_summons(self.archive, self.base, self.path)
        self.assertEqual(len(self.base.tabs["summons"]), 1)
        self.assertEqual([item["id"] for item in result.listing("summons")[-1]["items"]], [35, 36])
        found = result.find("summons", 35)
        self.assertEqual(found["title"], "Extra summon")
        self.assertTrue(found["paid"])
        self.assertTrue(found["opening"])
        self.assertFalse(found["runs"])
        self.assertEqual(found["related"]["id"], 34)
        self.assertEqual(found["medal"]["id"], 11)
        self.assertEqual(found["shops"], [{"id": 15}])
        self.assertIn("/ja/", found["hero"])
        other = result.find("summons", 36)
        self.assertFalse(other["shops"])
        self.assertFalse(other["opening"])
        self.assertFalse(other["paid"])


class ArchiveDiscovery(unittest.TestCase):
    def test_character_index_previews_use_installed_looks_and_keep_group_links(self):
        from archive import exhibits, portfolios
        people = [
            dict(id=1, subject="ch010001", name="A", costumes=1, icon=None, full=None, backdrop=None),
            dict(id=2, subject="ch011001", name="B", costumes=1, icon=None, full=None, backdrop=None),
        ]
        def families(tab, available):
            return [] if tab == "cast" else [
                dict(family="mt001", name="Beast", section="Enemy", models=[dict(asset="mt001003")])]
        archive = SimpleNamespace(characters=lambda: people, companions=lambda **kwargs: [],
                                  master=lambda _: [], model_families=families,
                                  music_section=str, model_section=str)
        present = {"mt001003", "ch011001"}.intersection
        directory = exhibits.collection(archive, "characters", "Characters", {}, present)
        buckets = {row["tab"]: row for row in directory["buckets"]}
        self.assertEqual(buckets["enemies"]["groups"][0]["href"], "/models/enemies/mt001")
        def tiles():
            rows = portfolios.plates(archive, directory, {}, {p["id"]: p for p in people}, available=present)
            return {tile["href"]: tile for row in rows for tile in row["tiles"]}
        self.assertEqual(tiles()["/characters?tab=enemies"]["model"], "mt001003")
        self.assertNotIn("/characters?tab=cast", tiles())
        buckets["enemies"]["groups"].clear()
        self.assertIn("/viewer/ch011001", tiles())
        self.assertNotIn("/viewer/ch010001", tiles())
        # The viewer offers every installed character, so the tile names none of them.
        self.assertEqual(tiles()["/viewer/ch011001"]["detail"], "1 character")
        self.assertNotIn("extra", directory)

    def test_query_matches_localized_names_and_keeps_exact_record_keys(self):
        from archive.discovery import Hit, search
        entries = [(Hit("records", "Name", "", "", "/records?entry=replace.wp001516"), "name", "wp001516"),
                   (Hit("characters", "Name", "", "", "/costume/ch001001"), "name", "ch001001")]
        archive = SimpleNamespace(search=lambda _: {"records": [], "lines": []})
        menu = [("records", "Records", "/records"), ("characters", "Characters", "/characters")]
        result = search(archive, "ＮＡＭＥ", {}, (entries, {}), menu, {"section": "records", "p": "invalid"})
        self.assertEqual([option["count"] for option in result["options"]], [2, 1, 1])
        self.assertEqual(result["hits"], [entries[0][0]])
        self.assertEqual(result["at"], 1)
        self.assertEqual(search(archive, "#ch001001", {}, (entries, {}), menu, {})["hits"], [entries[1][0]])

    def test_text_snippet_includes_the_match_in_a_long_record(self):
        from archive.discovery import excerpt
        value = excerpt("<b>Opening</b>" + ("a" * 800) + "Needle" + ("b" * 800), "needle")
        self.assertIn("Needle", value)
        self.assertLessEqual(len(value), 142)

    def test_calendar_hides_out_of_service_dates_and_clamps_permanent_offers(self):
        from archive.almanac import _window, LAST
        self.assertIsNone(_window({"start": 0}))
        self.assertIsNone(_window({"start": LAST + 1}))
        self.assertEqual(_window({"start": LAUNCH, "end": LAST + 1}), [0, 100])
        self.assertEqual(_window({"start": LAUNCH}), [0, 0])

    def test_shop_rewards_require_the_same_cell_order_and_counts(self):
        from archive.almanac import Stock
        tables = {
            "m_shop_item_cell": [{"ShopItemCellId": 2, "ShopItemId": 3}],
            "m_shop_item": [{"ShopItemId": 3, "PriceType": 2}],
            "m_shop_item_cell_group": [{"ShopItemCellId": 2, "ShopItemCellGroupId": 4, "SortOrder": 0}],
            "m_shop_item_content_possession": [
                {"ShopItemId": 3, "SortOrder": 1, "PossessionType": 13, "PossessionId": 5, "Count": 1}],
            "m_shop": [{"ShopId": 7, "ShopItemCellGroupId": 4}],
            "m_important_item": [{"ImportantItemId": 5, "AssetCategoryId": 1, "AssetVariationId": 2, "ReportId": 17}],
        }
        with TemporaryDirectory() as folder:
            asset = "ui/important_item/important001002/important001002_standard.assetbundle"
            image = Path(folder) / asset
            image.parent.mkdir(parents=True)
            image.touch()
            stock = Stock(SimpleNamespace(master=lambda table: tables.get(table, []), art_root=folder))
            sale = {"gets": [{"name": "Report", "count": 1}]}
            shop = {"id": 7, "items": [sale]}
            grant = stock.lineup(shop)["items"][0]["gets"][0]
            self.assertEqual(grant["art"], asset)
            self.assertEqual(grant["link"], "/records?tab=reports&q=17")
            self.assertNotIn("link", sale["gets"][0])
            sale["gets"][0]["count"] = 2
            self.assertNotIn("art", stock.lineup(shop)["items"][0]["gets"][0])
            sale["gets"][0]["count"] = 1
            shop["items"].append(sale)
            self.assertNotIn("link", stock.lineup(shop)["items"][0]["gets"][0])


if __name__ == "__main__":
    unittest.main()
