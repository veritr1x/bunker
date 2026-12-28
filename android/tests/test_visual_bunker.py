"""Design preferences, regional assets, and Pod Programs to Archive navigation."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import bunker_ui
import pytest
from archive import catalogue, exhibits, portfolios
from archive.almanac import LAST, Stock, _window, entry
from archive.content import Archive
from archive.discovery import Hit, excerpt, search
from archive.regions import CAMPAIGN_DOORS, art_variants, event_bundles, event_campaign, language_root
from archive.schedule import LAUNCH, Stored, with_additional_summons

ROOT = Path(__file__).resolve().parents[2]


def design_page(content, *sheets, page="data-page='backups'"):
    folders = {"archive": ROOT / "app/archive/static", "": ROOT / "overlays/python/web/static/css"}
    files = [folders[name.rpartition("/")[0]] / name.rpartition("/")[2] for name in sheets]
    css = "</style><style>".join(file.read_text(encoding="utf-8") for file in files)
    return (
        f"<!DOCTYPE html><html data-design='visual' {page}><style>{css}</style><body><main>{content}</main>"
        "<footer><span class='sign-line'>Standing by</span></footer></body></html>"
    )


class TestVisualDesign:
    def test_visual_by_default_and_explicit_desktop_preference_wins(self):
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()), cookies={})
        assert bunker_ui.enabled(request)
        request.cookies["lunar_design"] = "classic"
        assert not bunker_ui.enabled(request)
        request.cookies["lunar_design"] = "new"
        assert bunker_ui.enabled(request)
        request.app.state.new_design = lambda: False
        assert not bunker_ui.enabled(request)
        request.cookies.clear()
        request.app.state.new_design = lambda: True
        assert bunker_ui.enabled(request)

    def test_exact_record_id_even_when_two_weapons_share_a_model(self):
        record = {"matched_text_key": "weapons.name.replace.wp001516", "weapon_actor_asset_id": "wp001517"}
        assert bunker_ui.entry("weapon", record) == "/records?tab=weapons&q=replace.wp001516"
        assert bunker_ui.entry("costume", {"costume_actor_asset_id": "ch026005"}) == "/costume/ch026005"
        assert not bunker_ui.entry("costume", {"costume_actor_asset_id": "../setup"})
        assert bunker_ui.entry("memoir", {"PartsGroupId": 3}) == "/records?tab=memoirs&q=3"
        assert bunker_ui.entry("important", {"ReportId": 8}) == "/records?tab=reports&q=8"
        assert bunker_ui.entry("important", {"CageMemoryId": 17}) == "/records?tab=archives&q=17"
        assert bunker_ui.entry("debris", {"ThoughtAssetId": 123}) == "/records?tab=debris&q=123"

    def test_costume_series_are_unique_and_use_stable_ids(self):
        groups = bunker_ui._SERIES
        ids = [ident for members in groups.values() for ident in members]
        assert len(ids) == len(set(ids))
        assert len(ids) == len(bunker_ui._SERIES_BY_ID)
        assert bunker_ui._SERIES_BY_ID[31019] == "Abyssal"
        assert bunker_ui._SERIES_BY_ID[21000] == "Dissenting"
        for label in ("Guardian", "False Guardian"):
            for ident in groups[label]:
                assert bunker_ui._SERIES_BY_ID[ident] == label

    def test_gem_path_is_the_currency_icon(self):
        assert list(bunker_ui.pictures("symbol", "gem", False, ("ja",))) == ["gem/gem/gem_standard"]
        assert list(bunker_ui.pictures("symbol", "../gem", True, ("en",))) == []

    @pytest.mark.parametrize(("rerun", "original"), [(518, 503), (529, 508), (533, 513)])
    def test_jp_reconstructed_poster_never_reuses_first_run_art(self, rerun, original):
        choices = list(art_variants(*event_bundles(rerun)))
        assert choices[0] == f"ui/quest/ja/banner/event_banner_{rerun}.assetbundle"
        assert all(path.endswith(f"_{rerun}.assetbundle") for path in choices)
        assert event_campaign(rerun).name == f"event_banner_{rerun}.png"
        assert event_campaign(original) is None
        assert event_campaign(575) is None
        assert len(event_bundles(575)) == 2

    @pytest.mark.parametrize(("rerun", "later"), [(520, 577), (523, 559), (525, 579)])
    def test_jp_record_prefers_original_then_japanese_rerun_poster(self, rerun, later):
        choices = list(art_variants(*event_bundles(rerun)))
        jp = "ui/quest/ja/banner/event_banner_{}.assetbundle"
        installed = {jp.format(later), jp.format(later).replace("/ja/", "/en/")}
        assert next(path for path in choices if path in installed) == jp.format(later)
        installed.add(jp.format(rerun))
        assert next(path for path in choices if path in installed) == jp.format(rerun)

    def test_golden_week_uses_its_own_posters(self):
        for banner in (993, 996, 997, 998, *range(91101, 91108)):
            assert len(event_bundles(banner)) == 2  # never the 2023 "Vol. N" posters
            assert event_campaign(banner).name == f"event_banner_{banner}.png"
            assert (f"event_mom_banner_{banner}" in CAMPAIGN_DOORS) == (banner > 91100)

    def test_countdown_only_tries_its_own_poster_bundles(self):
        assert event_bundles(930) == (
            "ui/quest/en/banner/event_banner_930.assetbundle",
            "ui/quest/en/list_banner/event_list_banner_930.assetbundle",
        )

    def test_programs_campaign_previews_use_posters_without_bundles(self, monkeypatch):
        banners = dict(enumerate([*range(91101, 91108), 930, 993, 996, 997, 998], start=400003))
        banners.update({503: 518, 508: 529, 513: 533})
        names = {k: {"BannerAssetId": v} for k, v in banners.items()}
        with monkeypatch.context() as patch_ui:
            patch_ui.setattr(bunker_ui, "_textures", lambda *args, **kwargs: None)
            patch_ui.setattr(bunker_ui, "names", lambda family: names)
            for event, asset in banners.items():
                image = bunker_ui.picture("event", str(event), "thumb")
                assert (image.path.name, image.media_type) == (f"event_banner_{asset}.png", "image/png")
            with pytest.raises(bunker_ui.HTTPException):
                bunker_ui.picture("event", "400099", "thumb")

    def test_language_selected_from_the_installed_resources(self):
        with TemporaryDirectory() as d:
            bundles = Path(d)
            (bundles / "text/ja").mkdir(parents=True)
            assert language_root(bundles, "text").name == "ja"
            (bundles / "text/en").mkdir()
            assert language_root(bundles, "text").name == "en"
            assert language_root(bundles, "text", "ja").name == "ja"
        assert list(art_variants("ui/gacha/en/x", "ui/gacha/en/y"))[:4] == [
            "ui/gacha/en/x",
            "ui/gacha/en/y",
            "ui/gacha/ja/x",
            "ui/gacha/ja/y",
        ]


class TestRecordFilters:
    @pytest.fixture(autouse=True)
    def record_filters(self):
        self.archive = Archive(Path("unused.db"), ROOT)
        self.tables = {}
        self.archive.master = lambda table: self.tables.get(table, [])
        self.archive.texts = lambda prefix: {prefix + "318": "Variation: A. Phantom"}

    def test_weapon_rarity_belongs_to_the_catalogue_story(self):
        self.tables["m_catalog_weapon"] = [{"WeaponId": n} for n in (1, 3, 4)]
        self.tables["m_weapon"] = [
            {"WeaponId": n, "WeaponCategoryType": category, "WeaponType": 1, "AssetVariationId": asset, "RarityType": stars}
            for n, category, asset, stars in [(1, 1, 516, 20), (2, 1, 516, 30), (3, 2, 516, 50), (4, 1, 517, 40)]
        ]
        keys = {"wp001516", "replace.wp001516", "wp001517"}
        menu, allowed = catalogue.record_filter(self.archive, "weapons", keys, {"rarity": "2"})
        assert allowed == {"wp001516"}
        assert [(o["value"], o["count"]) for o in menu["options"]] == [("", 3), ("2", 1), ("4", 1), ("unrated", 1)]
        for choice, expected in (("unrated", {"replace.wp001516"}), ("invalid", keys)):
            assert catalogue.record_filter(self.archive, "weapons", keys, {"rarity": choice})[1] == expected

    def test_event_memberships_are_distinct_and_can_overlap(self):
        self.tables["m_parts"] = [{"PartsId": i, "PartsGroupId": g} for i, g in [(1, 401), (2, 401), (3, 402), (4, 403)]]
        self.tables["m_event_quest_display_item_group"] = [
            {"EventQuestDisplayItemGroupId": g, "PossessionType": t, "PossessionId": i}
            for g, t, i in [(7, 4, 1), (7, 4, 2), (7, 1, 4), (7, 4, 0), (8, 4, 1), (8, 4, 3), (9, 4, 4)]
        ]
        self.tables["m_event_quest_chapter"] = [
            {"EventQuestChapterId": i, "EventQuestType": t, "EventQuestDisplayItemGroupId": g}
            for i, t, g in [(318, 2, 7), (333, 2, 8), (500, 1, 9)]
        ]
        assert self.archive.memoir_events()["318"] == ("Aurora Phantom", {"401"})
        keys = {"401", "402", "403"}
        for event, expected in [("318", {"401"}), ("333", {"401", "402"}), ("any", {"401", "402"}), ("none", {"403"})]:
            menu, allowed = catalogue.record_filter(self.archive, "memoirs", keys, {"event": event})
            assert allowed == expected
            assert len(menu["options"]) == 5

    def test_series_search_and_reader_navigation_keep_the_event(self):
        self.archive.memoir_events = lambda: {"318": ("Phantom", {"401", "402", "403", "404"})}
        base = "/records?tab=memoirs"
        groups = [{"id": g, "label": g, "count": 3, "href": base + "&group=" + g} for g in ("0", "1", "2")]
        section = {"buckets": [{"tab": "memoirs", "label": "Memoirs", "href": base, "groups": groups}]}

        def view(**params):
            rows = [{"key": str(401 + i), "title": "A & B" if i != 2 else "C", "group": str(i // 3)} for i in range(9)]
            return catalogue.record_view(self.archive, section, "memoirs", rows, params)

        listing = view(group="0", event="318")
        assert [g["count"] for g in listing["groups"]] == [3, 1]
        assert listing["all_count"] == 4
        assert [row["key"] for row in listing["rows"]] == ["401", "402", "403"]
        assert listing["record_filter"]["options"][-1]["href"] == base + "&group=0&event=318"
        detail = view(group="0", event="318", entry="401", find="A & B")
        assert detail["count"] == 2
        assert detail["next"] == base + "&event=318&group=0&entry=402&find=A+%26+B"
        assert detail["back"] == base + "&event=318&group=0&find=A+%26+B&focus=401"
        assert view(event="318", q="0405")["item"]["key"] == "405"
        assert view()["shelf"]["href"] == base
        assert view()["groups"] == groups

    @pytest.mark.parametrize("tab", ["weapons", "memoirs", "reports"])
    def test_no_metadata_leaves_records_accessible(self, tab):
        assert catalogue.record_filter(self.archive, tab, {"1"}, {"event": "any"}) == (None, {"1"})


class TestMobileNavigation:
    @pytest.mark.parametrize("name", ["MainActivity", "ToolsActivity", "ArchiveActivity"])
    def test_rotation_keeps_the_webview_and_draft(self, name):
        main = ROOT / "android/app/src/main"
        activities = ET.parse(main / "AndroidManifest.xml").findall("application/activity")  # noqa: S314 - repository manifest fixture
        ns = "{http://schemas.android.com/apk/res/android}"
        names = {node.get(ns + "name"): node for node in activities}
        config = set(names["." + name].get(ns + "configChanges", "").split("|"))
        assert {"orientation", "screenSize", "screenLayout", "smallestScreenSize"} <= config
        source = (main / "java/org/veritr1x/bunker" / (name + ".java")).read_text(encoding="utf-8")
        assert "onConfigurationChanged" in source

    def test_close_is_available_to_both_services(self):
        script = (ROOT / "overlays/python/web/static/js/visual.js").read_text(encoding="utf-8")
        assert 'home ? "/bunker/close"' in script
        assert 'link("/bunker/close"' in script
        ios = (ROOT / "ios/launcher/LunarTools.m").read_text(encoding="utf-8")
        close = next(line for line in ios.splitlines() if 'path isEqual:@"/bunker/close"' in line)
        assert "local:action.request.URL" in close
        assert "isMainFrame" in close
        assert "!self.archive" not in close


class TestBannerlessSummons:
    @pytest.fixture(autouse=True)
    def summon_archive(self):
        folder = TemporaryDirectory()
        try:
            local_root = Path(folder.name)
            self.path = local_root / "summon-list.json"
            self.archive = SimpleNamespace(
                revision=local_root,
                texts=lambda prefix: {prefix + "limited_35": "Extra summon"},
                master=lambda table: [{"ConsumableItemId": 428, "ShopTransitionGachaId": 34}],
            )
            self.base = Stored(
                {
                    "summons": [
                        {
                            "key": "2021-09",
                            "label": "September",
                            "items": [{"id": 34, "title": "Home", "medal": {"id": 11}, "shops": [{"id": 15}]}],
                        }
                    ]
                }
            )
            yield
        finally:
            folder.cleanup()

    def test_unavailable_catalogue_leaves_regular_entries_alone(self):
        for contents in (None, "{", "null", '{"summons":[{}, 1, {"id": 35, "asset": "../../file"}]}'):
            if contents:
                self.path.write_text(contents, encoding="utf-8")
            assert with_additional_summons(self.archive, self.base, self.path) is self.base

    def test_shared_medals_require_an_exact_match_and_never_guess_an_end_date(self):
        image = self.archive.revision / "assetbundle/ui/gacha/ja/limited_35/banner.assetbundle"
        image.parent.mkdir(parents=True)
        image.touch()
        extra = {"id": 35, "asset": "limited_35", "start": LAUNCH, "follows": 34, "medal": 428}
        data = {"paid": [35], "summons": [extra, extra, dict(extra, id=34), dict(extra, id=36, medal=7, start=None)]}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        result = with_additional_summons(self.archive, self.base, self.path)
        assert len(self.base.tabs["summons"]) == 1
        assert [item["id"] for item in result.listing("summons")[-1]["items"]] == [35, 36]
        found = result.find("summons", 35)
        assert found["title"] == "Extra summon"
        assert found["paid"]
        assert found["opening"]
        assert not found["runs"]
        assert found["related"]["id"] == 34
        assert found["medal"]["id"] == 11
        assert found["shops"] == [{"id": 15}]
        assert "/ja/" in found["hero"]
        other = result.find("summons", 36)
        assert not other["shops"]
        assert not other["opening"]
        assert not other["paid"]


class TestArchiveDiscovery:
    def test_character_index_previews_use_installed_looks_and_keep_group_links(self):
        people = [
            {"id": 1, "subject": "ch010001", "name": "A", "costumes": 1, "icon": None, "full": None, "backdrop": None},
            {"id": 2, "subject": "ch011001", "name": "B", "costumes": 1, "icon": None, "full": None, "backdrop": None},
        ]

        def families(tab, available):
            return [] if tab == "cast" else [{"family": "mt001", "name": "Beast", "section": "Enemy", "models": [{"asset": "mt001003"}]}]

        archive = SimpleNamespace(
            characters=lambda: people,
            companions=lambda **kwargs: [],
            master=lambda _: [],
            model_families=families,
            music_section=str,
            model_section=str,
        )
        present = {"mt001003", "ch011001"}.intersection
        directory = exhibits.collection(archive, "characters", "Characters", {}, present)
        buckets = {row["tab"]: row for row in directory["buckets"]}
        assert buckets["enemies"]["groups"][0]["href"] == "/models/enemies/mt001"

        def tiles():
            rows = portfolios.plates(archive, directory, {}, {p["id"]: p for p in people}, available=present)
            return {tile["href"]: tile for row in rows for tile in row["tiles"]}

        assert tiles()["/characters?tab=enemies"]["model"] == "mt001003"
        assert "/characters?tab=cast" not in tiles()
        buckets["enemies"]["groups"].clear()
        assert "/viewer/ch011001" in tiles()
        assert "/viewer/ch010001" not in tiles()
        # The viewer offers every installed character, so the tile names none of them.
        assert tiles()["/viewer/ch011001"]["detail"] == "1 character"
        assert "extra" not in directory

    def test_query_matches_localized_names_and_keeps_exact_record_keys(self):
        entries = [
            (Hit("records", "Name", "", "", "/records?entry=replace.wp001516"), "name", "wp001516"),
            (Hit("characters", "Name", "", "", "/costume/ch001001"), "name", "ch001001"),
        ]
        archive = SimpleNamespace(search=lambda _: {"records": [], "lines": []})
        menu = [("records", "Records", "/records"), ("characters", "Characters", "/characters")]
        result = search(archive, "ＮＡＭＥ", {}, (entries, {}), menu, {"section": "records", "p": "invalid"})
        assert [option["count"] for option in result["options"]] == [2, 1, 1]
        assert result["hits"] == [entries[0][0]]
        assert result["at"] == 1
        assert search(archive, "#ch001001", {}, (entries, {}), menu, {})["hits"] == [entries[1][0]]

    def test_text_snippet_includes_the_match_in_a_long_record(self):
        value = excerpt("<b>Opening</b>" + ("a" * 800) + "Needle" + ("b" * 800), "needle")
        assert "Needle" in value
        assert len(value) <= 142

    def test_calendar_hides_out_of_service_dates_and_clamps_permanent_offers(self):
        assert _window({"start": 0}) is None
        assert _window({"start": LAST + 1}) is None
        assert _window({"start": LAUNCH, "end": LAST + 1}) == [0, 100]
        assert _window({"start": LAUNCH}) == [0, 0]

    def test_shared_exchange_preserves_shop_and_limits_featured_items(self):
        rows = [{"key": "summon-512001", "art": "banner"}]
        sales = [
            {
                "gets": [
                    {"link": f"/costume/{i}", "type": 1, "possession_id": i},
                    {"link": f"/weapon/{i}", "type": 2, "possession_id": i * 10},
                ]
            }
            for i in (34000, 34010)
        ]
        item = {"id": 512001, "asset": "step_up_513001", "shops": [{"id": 8033, "name": "Shop", "items": sales}]}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "summon-list.json"

            def details():
                return entry(SimpleNamespace(launch=LAUNCH, lineup=lambda shop: shop), None, item, rows, "summons", None, None, path)

            assert len(details()["features"]) == 4
            for asset, count in (("step_up_512001", 4), ("step_up_513001", 2)):
                path.with_name("summon-details.json").write_text(
                    json.dumps({"512001": {"asset": asset, "only": True, "costumes": [34010]}}), encoding="utf-8"
                )
                result = details()
                assert len(result["features"]) == count
                assert result["shops"][0]["items"] == sales
            assert [p["possession_id"] for p in details()["features"]] == [34010, 340100]

    def test_early_summons_use_original_pst_in_archive(self):
        for ident, start, expected in [
            (42, 1627509600000, "2021-07-28 14:00 PST"),
            (162, 1647331200000, "2022-03-15 00:00 PST"),
            (499, 1683684000000, "2023-05-09 18:00 PST"),
            (500, 1684051200000, "2023-05-14 00:00 PST"),
            (65, 1629338400000, "2021-08-18 18:00 PST"),
            (411, 1662688800000, "2022-09-08 18:00 PST"),
        ]:
            item = {"id": ident, "asset": f"limited_{ident}", "shops": [], "additional": True, "first": start}
            rows = [{"key": f"summon-{ident}", "art": "banner"}]
            result = entry(SimpleNamespace(launch=LAUNCH), None, item, rows, "summons", None, None)
            assert result["item"]["opening"] == expected
            assert "opening" not in item

    def test_free_daily_summons_show_lineups_without_an_exchange(self):
        archive = SimpleNamespace(
            master=lambda _: [{"CostumeId": 31010, "ActorSkeletonId": 13, "AssetVariationId": 5}],
            weapon_name=lambda asset: asset,
            text=lambda _: "Character",
        )
        stock = SimpleNamespace(
            launch=LAUNCH,
            archive=archive,
            inventory={(2, i): ("weapon", str(i), "") for i in (310001, 310021)},
            reward=lambda key, row, promo: dict(row, link=str(key[1])),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "summon-list.json"
            for ident in (162, 499, 500):
                asset = f"limited_{ident}"
                item = {"id": ident, "asset": asset, "shops": [], "additional": True, "first": 1683684000000}
                rows = [{"key": f"summon-{ident}", "art": "banner"}]
                detail = {"asset": asset, "japan": True}
                if ident == 162:
                    detail.update(weapons=[310001])
                else:
                    detail.update(only=True, costumes=[31010], pairs={"31010": 310021})
                path.with_name("summon-details.json").write_text(json.dumps({str(ident): detail}), encoding="utf-8")
                result = entry(stock, archive, item, rows, "summons", None, None, path)
                assert result["item"]["opening"] == "2023-05-10 11:00 JST"
                assert [r["name"] for r in result["features"]] == (["310001"] if ident == 162 else ["Character", "310021"])
                assert result["guaranteed_pool"] == (0 if ident == 162 else 1)

    def test_jumpstart_guaranteed_pool_has_character_pairs_without_an_exchange(self):
        rows = [{"key": "summon-492", "art": "banner"}]
        item = {"id": 492, "asset": "limited_492", "shops": [], "additional": True, "first": 1680487200000}
        archive = SimpleNamespace(
            master=lambda _: [{"CostumeId": 34027, "ActorSkeletonId": 13, "AssetVariationId": 5}],
            weapon_name=lambda _: "Sinless Breeze",
            text=lambda _: "Summer Witch",
        )
        stock = SimpleNamespace(
            launch=LAUNCH,
            archive=archive,
            inventory={(2, 340491): ("weapon", "340491", "")},
            reward=lambda key, row, promo: dict(row, link=str(key[1])),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "summon-list.json"
            detail = {"asset": "limited_492", "only": True, "costumes": [34027], "pairs": {"34027": 340491}}
            path.with_name("summon-details.json").write_text(json.dumps({"492": detail}), encoding="utf-8")
            result = entry(stock, archive, item, rows, "summons", None, None, path)
            assert result["guaranteed_pool"] == 1
            assert result["item"]["opening"] == "2023-04-02 18:00 PST"
            assert "opening" not in item
            assert [p["name"] for p in result["features"]] == ["Summer Witch", "Sinless Breeze"]

    def test_elemental_features_keep_both_weapon_types_without_a_shop(self):
        rows = [{"key": "summon-88", "art": "banner"}]
        item = {"id": 88, "asset": "limited_88", "shops": [], "additional": True}
        archive = SimpleNamespace(
            master=lambda _: [{"CostumeId": 33009, "ActorSkeletonId": 13, "AssetVariationId": 5}],
            weapon_name=lambda asset: asset,
            text=lambda _: r"Fractured Soldier\n",
        )
        stock = SimpleNamespace(
            launch=LAUNCH,
            archive=archive,
            inventory={(2, i): ("weapon", str(i), "") for i in (330211, 330031)},
            reward=lambda key, row, promo: dict(row, link=str(key[1])),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "summon-list.json"
            detail = {"asset": "limited_88", "costumes": [33009], "pairs": {"33009": 330211}, "weapons": [330031]}
            path.with_name("summon-details.json").write_text(json.dumps({"88": detail}), encoding="utf-8")
            result = entry(stock, archive, item, rows, "summons", None, None, path)
            assert [p["name"] for p in result["features"]] == ["Fractured Soldier", "330211", "330031"]
            assert not (result["shops"])
            item["asset"] = "limited_73"
            assert not (entry(stock, archive, item, rows, "summons", None, None, path)["features"])

    def test_shop_rewards_require_the_same_cell_order_and_counts(self):
        tables = {
            "m_shop_item_cell": [{"ShopItemCellId": 2, "ShopItemId": 3}],
            "m_shop_item": [{"ShopItemId": 3, "PriceType": 2}],
            "m_shop_item_cell_group": [{"ShopItemCellId": 2, "ShopItemCellGroupId": 4, "SortOrder": 0}],
            "m_shop_item_content_possession": [{"ShopItemId": 3, "SortOrder": 1, "PossessionType": 13, "PossessionId": 5, "Count": 1}],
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
            assert grant["art"] == asset
            assert grant["link"] == "/records?tab=reports&q=17"
            assert "link" not in sale["gets"][0]
            sale["gets"][0]["count"] = 2
            assert "art" not in stock.lineup(shop)["items"][0]["gets"][0]
            sale["gets"][0]["count"] = 1
            shop["items"].append(sale)
            assert "link" not in stock.lineup(shop)["items"][0]["gets"][0]


class TestSignOff:
    @pytest.mark.parametrize(("width", "height"), [(1920, 1080), (1280, 720), (900, 1100)])
    def test_stays_on_the_bottom_edge_while_a_long_page_scrolls(self, page_factory, width, height):
        page = page_factory(viewport={"width": width, "height": height})
        for tall in (80, 3000):
            page.set_content(design_page(f"<div style='height:{tall}px'></div>", "automata.css", "visual.css"))
            rests, clear, scroll = page.evaluate("""() => {
                const foot = document.querySelector('footer'), last = document.querySelector('main>div');
                const d = document.scrollingElement, rests = [];
                for (const top of [0, d.scrollHeight]) {
                    d.scrollTop = top;
                    rests.push(innerHeight - foot.getBoundingClientRect().bottom);
                }
                return [rests, foot.getBoundingClientRect().top - last.getBoundingClientRect().bottom,
                  d.scrollHeight - innerHeight];
            }""")
            assert rests == pytest.approx([0, 0], abs=1)
            assert (scroll == 0) == (tall < height)
            # At the end of the page nothing is left behind the line.
            assert clear > 0


class TestScheduleList:
    def test_pages_fill_the_pane_and_keep_the_current_run_on_resize(self, page_factory):
        page = page_factory(viewport={"width": 2560, "height": 1440})
        rows = [{"key": f"run-{i}", "title": f"Event {i}", "icon": "event", "badges": [], "spans": []} for i in range(150)]
        html = (
            """
            <select class="ad-group"><option value=""></option></select><div class="ad-search"><input></div>
            <div class="ad-browser" style="height:75vh;flex:none">
              <nav class="ad-sidebar"></nav>
              <section class="ad-results">
                <div class="ad-list"><div class="ad-grid"></div><p data-notes></p><p data-blank></p></div>
                <output></output><nav class="af-step"><button data-prev></button><span></span><button data-next></button></nav>
              </section>
            </div>
            <script id="ad-schedule" type="application/json">"""
            + json.dumps({"rows": rows, "groups": []})
            + "</script>"
        )
        page.set_content(design_page(html, "visual.css", "archive/programme.css"))
        page.evaluate("""() => window.BunkerView = {
            $: (s, root=document) => root.querySelector(s), $$: (s, root=document) => [...root.querySelectorAll(s)],
            make: (tag, cls, text='') => Object.assign(document.createElement(tag), {className:cls,textContent:text}),
            count: String, icon: () => document.createElement('i')
        }""")
        page.add_script_tag(path=ROOT / "app/archive/static/programme.js")
        cards = page.locator(".ad-ticket")
        size = cards.count()
        assert 12 < size < len(rows)
        assert page.locator(".ad-list").evaluate("el => el.firstElementChild.clientHeight >= el.clientHeight")
        page.locator("[data-next]").click()
        assert cards.first.get_attribute("id") == f"run-{size}"
        page.set_viewport_size({"width": 1280, "height": 800})
        page.wait_for_function("n => document.querySelectorAll('.ad-ticket').length < n", arg=size)
        assert page.locator(f"#run-{size}").count() == 1


class TestCollectionsBar:
    """The Archive's links to its collections, at the bottom of every page."""

    @pytest.mark.parametrize("view", ["collection", "characters", "character", "catalogue", "record", "search", "viewer"])
    @pytest.mark.parametrize(("width", "height"), [(1920, 1080), (1280, 860), (1024, 768), (768, 1024), (844, 600)])
    def test_is_pinned_with_even_room_around_the_links(self, page_factory, view, width, height):
        page = page_factory(viewport={"width": width, "height": height})
        links = "".join(f"<a href='#'>{name}</a>" for name in ["Story", "Characters", "Records", "Movies", "Gallery", "Music", "Schedule"])
        for tall in (80, 3000):
            page.set_content(
                design_page(
                    f"<div class='content' style='height:{tall}px;flex:none'></div><nav class='af-sections'>{links}</nav>",
                    "automata.css",
                    "archive/archive.css",
                    "visual.css",
                    "archive/exhibits.css",
                    "archive/folio.css",
                    "archive/reading.css",
                    "archive/catalogue.css",
                    "archive/discovery.css",
                    page=f"data-service='archive' data-page='characters' data-view='{view}'",
                )
            )
            for top in (0, 900, 9000):
                above, below, rest, sign = page.evaluate(
                    """top => {
                    document.scrollingElement.scrollTop = top;
                    const [bar, link, foot] = ['.af-sections', '.af-sections a', 'footer']
                      .map(s => document.querySelector(s).getBoundingClientRect());
                    const line = bar.top + parseFloat(getComputedStyle(document.querySelector('.af-sections'), '::before').top);
                    return [link.top - line, bar.bottom - link.bottom, innerHeight - bar.bottom, foot.height];
                }""",
                    top,
                )
                assert rest == pytest.approx(0, abs=1)
                assert above == pytest.approx(below, abs=1.5)
                assert below >= 7.5
                assert sign == 0


class TestButtonRow:
    @pytest.mark.parametrize(
        ("width", "height"), [(1920, 1080), (1280, 860), (1024, 768), (768, 1024), (390, 844), (360, 640), (844, 390), (568, 320)]
    )
    def test_is_pinned_with_even_room_around_the_buttons(self, page_factory, width, height):
        page = page_factory(viewport={"width": width, "height": height})
        page.set_content(
            design_page(
                "<div style='height:3000px'></div><div class='p-foot p-dock'><small>Saved for this player.</small>"
                "<button class='p-outline'>Undo</button><button class='p-main'>Save</button></div>",
                "automata.css",
                "visual.css",
                "programs.css",
                "panels.css",
            )
        )
        for top in (0, 900, 9000):
            above, below, rest = page.evaluate(
                """top => {
                document.scrollingElement.scrollTop = top;
                const [row, save, foot] = ['.p-dock', '.p-main', 'footer'].map(s => document.querySelector(s).getBoundingClientRect());
                return [save.top - row.top, row.bottom - save.bottom, (foot.height ? foot.top : innerHeight) - row.bottom];
            }""",
                top,
            )
            assert rest == pytest.approx(0, abs=1)
            assert above == pytest.approx(below, abs=1.5)
            assert below >= 7.5


class TestLongNames:
    def test_a_word_moves_whole_or_breaks_where_a_reader_expects_it(self, page_factory):
        script = (ROOT / "overlays/python/web/static/js/visual.js").read_text(encoding="utf-8")
        code = script[script.index("  const soft = ") : script.index("  window.BunkerView = ")]
        page = page_factory(viewport={"width": 390, "height": 844})
        page.set_content(design_page("<div style='font:12px monospace;width:11.5ch;overflow-wrap:anywhere'></div>", "visual.css"))
        names = {
            "Gun of Castigation": ["Gun of", "Castigation"],
            "Phosphorescence": ["Phosphores", "cence"],
            "Gravekeeper's Will": ["Grave", "keeper's", "Will"],
            "Merry[in]carnation x10": ["Merry[in]", "carnation", "x10"],
            "Lost Blade IV": ["Lost Blade", "IV"],
        }
        for name, expected in names.items():
            lines = page.evaluate(
                """([code, name]) => {
                const make = (tag, cls = "", text = "") => Object.assign(document.createElement(tag), {className: cls, textContent: text});
                const soft = new Function("make", code + "; return soft")(make), box = document.querySelector('main>div');
                box.replaceChildren(soft(name));
                const lines = new Map(), walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), range = document.createRange();
                while (walk.nextNode()) [...walk.currentNode.data].forEach((letter, at) => {
                    range.setStart(walk.currentNode, at); range.setEnd(walk.currentNode, at + 1);
                    const top = Math.round(range.getBoundingClientRect().bottom);
                    if (!/[\\s\\u00ad\\u200b]/.test(letter)) lines.set(top, (lines.get(top) || "") + letter);
                });
                return [...lines.values()];
            }""",
                [code, name],
            )
            assert lines == [part.replace(" ", "") for part in expected], name


class TestGauges:
    @pytest.mark.parametrize("sheet", sorted(p.name for p in (ROOT / "overlays/python/web/static/css").glob("*.css")))
    def test_a_gauge_without_a_colour_of_its_own_is_filled(self, page_factory, sheet):
        page = page_factory(viewport={"width": 1280, "height": 860})
        gauge = "<span class='v-meter' style='--fill:50%'><i></i></span>"
        page.set_content(design_page(gauge, *dict.fromkeys(("automata.css", "visual.css", "programs.css", "panels.css", sheet))))
        width, colour = page.evaluate("""() => {
            const fill = document.querySelector('.v-meter>i');
            const [part, all] = [fill, fill.parentElement].map(e => e.getBoundingClientRect().width);
            return [part / all, getComputedStyle(fill).backgroundColor];
        }""")
        assert width == pytest.approx(0.5, abs=0.01)
        assert colour == "rgb(54, 88, 55)"
