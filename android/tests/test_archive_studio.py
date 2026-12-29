"""Exercise the actual staged modules using miniature directories and historical records."""

import math
from collections import Counter

import pytest
from archive import almanac, draws, media, objects, performances, schedule
from archive.locations import LOCATIONS, SKIES, skies, stage_group
from archive.words import resolve


class TestStaged:
    def test_each_sky_is_offered_once(self):
        assert max(Counter(key for line in SKIES for key in line).values()) == 1
        assert len(skies(LOCATIONS)) == len({tuple(line) for line in SKIES if set(line) & set(LOCATIONS)})
        line = next(line for line in SKIES if len(line) > 1)
        assert skies(line[1:]) == [line[1]]  # the next set with it, where the first is not installed

    def test_costume_draws(self):
        for region, expected in (("global", 597), ("jp", 557)):
            by_costume, since = draws.index(region)
            assert len(by_costume) == 191
            assert len(since) == 65
            assert len({i for rows in by_costume.values() for i in rows}) == expected
            assert 10101 not in by_costume  # Wounded Hunter, not a summon
            # A restricted costume can be featured or selected without joining the general pool.
            assert 31019 not in since
            assert 439 not in by_costume[31019]
            assert by_costume[31019][403][0] == "featured"
            assert by_costume[31019][610][0] == "selection"
            yuletide = by_costume[32022]
            assert yuletide[439][0] == "featured"
            assert yuletide[440][1]["paid"]
            assert yuletide[534][0] == "selection"
            assert 32022 not in since
            source = {key: {"first": i, "number": key} for i, key in enumerate(yuletide)}
            listing = draws.appearances(32022, region, source)
            assert len(listing["rows"]) == 19
            steps = {r["number"]: r["steps"] for r in listing["rows"] if r["steps"]}
            assert steps == {568001: ["3"], 605001: ["2"], 606001: ["2"], 607001: ["2"]}
            assert next(r for r in listing["rows"] if r["number"] == 586)["unowned"]
            assert by_costume[23000][439][0] == "pool"
            assert any(9100004 in rows for rows in by_costume.values()) == (region == "global")
        assert draws.index(None) == ({}, {})

    def test_banner_costumes_use_draws_and_do_not_infer_from_exchange_items(self):
        class Index:
            @staticmethod
            def costume_index():
                for ident in (32022, 23000, 10101):
                    yield "Character", {"costume_id": ident, "asset": f"ch{ident:06d}"}

        index = Index()
        assert draws.lineup(index, None, 439) == {}
        assert draws.lineup(index, "global", -1) == {}
        rows = draws.lineup(index, "global", 439)
        assert {k: [r["costume"]["costume_id"] for r in g] for k, g in rows.items()} == {"featured": [32022], "pool": [23000]}
        assert draws.lineup(index, "global", 605001)["selection"][0]["steps"] == ["2"]
        assert draws.lineup(index, "global", 586)["selection"][0]["unowned"]
        assert draws.lineup(index, "global", 439, "ch032022")["featured"][0]["selected"]

    def test_paired_weapon_uses_exact_costume_and_installed_catalog_roots(self):
        class Inventory:
            def master(self, table):
                return {
                    "m_catalog_weapon": [{"WeaponId": 320431}, {"WeaponId": 350401}],
                    "m_costume": [{"CostumeId": 32022, "SkillfulWeaponType": 1}],
                    "m_weapon": [
                        {"WeaponId": wid, "WeaponCategoryType": 1, "WeaponType": 1, "AssetVariationId": variant, "RarityType": 40}
                        for wid, variant in [(320431, 50), (320432, 50), (350401, 30)]
                    ],
                }[table]

            def weapon_names(self):
                return {"wp001050": "Immaculate Wish", "wp001030": "Rebel Knife"}

            def texts(self, prefix):
                return {}

        inventory = Inventory()
        rows = draws.weapon_rows(inventory, lambda keys: set(keys) - {"wp001030"})
        assert [(r["id"], r["asset"]) for r in rows] == [(320431, "wp001050")]
        assert draws.equipment(inventory, 32022, rows)["paired"] == 320431
        assert len(draws.catalogue()["pairs"]) == 280
        assert draws.equipment(inventory, 1000023, rows)["paired"] is None

    def test_controller_sources_are_restricted(self):
        assert performances.playable("ch019004", "anim_bt_ch004_idle_01_01_lp")
        assert performances.playable("ch049001", "anim_fc_ch020_happy_lp")
        assert performances.playable("ch050001", "anim_bt_ch027_walk_000_01_lp")
        assert not (performances.playable("ch049001", "anim_bt_ch020_ch020002_skill_009"))
        assert not (performances.playable("ch019001", "anim_bt_ch004_avoid_01"))
        assert not (performances.playable("ch050001", "anim_pb_ch027_walk_01"))
        assert not (performances.playable("ch019001", "anim_bt_ch004_../other"))

    def test_places(self):
        assert len(media.Models.STAGES) == len(set(media.Models.STAGES))
        assert len(media.Models.STAGES) == 134
        assert Counter(map(stage_group, LOCATIONS)) == {"viewer": 22, "field": 63, "tower": 35}
        assert stage_group("fd002003") == "viewer"
        for name, _, light, *values in LOCATIONS.values():
            assert name and light and len(values) == 4
            assert all(map(math.isfinite, values))

    def test_distinct_objects_and_cache(self, tmp_path):
        folder = tmp_path
        models = media.Models(folder / "bundles", folder / "models", lambda *_: "")
        assert Counter(map(objects.object_tab, objects.OBJECTS)) == {"props": 43, "scenery": 60}
        pair = ["prop-oa007001", "scenery-oa007001"]
        assert not (models.available(pair))
        for name in pair:
            root = objects.actor_folder(models.actors, name)
            mesh = root / "mesh/oa007001.assetbundle"
            mesh.parent.mkdir(parents=True)
            mesh.touch()
            assert models.has(name)
            if name == pair[0]:
                assert not (models.has(pair[1]))
        assert models.available(pair) == set(pair)
        assert not (models.has("prop-../oa007001"))
        for invalid in ("../fd002003", "fd999999", "fd002003"):
            with pytest.raises(FileNotFoundError):
                models.environment(invalid)

    def test_clip_families(self):
        assert performances.playable("pc004002", "anim_pb_pc004_an_dizzywalk_01_lp")
        assert not (performances.playable("pc004002", "anim_pb_pc005_an_dizzywalk_01_lp"))
        assert not (performances.playable("pc010001", "anim_pb_pc010_turn_r_090_04"))
        assert not (performances.playable("ch044001", "../anim_fc_ch044_anger_lp"))
        clips = [{"clip": "anim_fc_ch044_" + key + "_lp"} for key in ("twdefault", "anger", "a", "e", "close_eye")]
        assert [len(group[-1]) for group in performances.expressions(clips, {})] == [2, 1, 2]

    def test_legacy_run_joins_and_japan(self):
        launch, day = schedule.LAUNCH, schedule.DAY
        earlier = launch - 135 * day
        # Two separate runs with the same translated date labels. Preserve both times.
        dates = [schedule.when(t, t + day) for t in (earlier, launch + day, launch + day + 1000)]
        tabs = {tab: [] for tab in ("events", "shops", "other")}
        tabs["summons"] = [{"key": "2021-07", "items": [{"id": 4, "runs": dates}]}]

        class Archive:
            @staticmethod
            def schedule(tab):
                return schedule.Stored(tabs)

            @staticmethod
            def master(name):
                return [{"SeasonEndDatetime": launch - day}] if name == "m_pvp_season" else []

        items = [{"title": "Test", "kind": "Summon", "label": resolve(d["label"]), "link": "/schedule?tab=summons#summon-4"} for d in dates]
        groups = [{"key": "2021-07", "label": "July", "items": items}]
        by_tab = {"summons": [{"key": "summon-4", "icon": "summon", "href": "/schedule/summon/4"}]}
        rows = almanac.timeline(groups, by_tab, Archive())
        assert [r["start"] for r in rows] == [d["start"] for d in dates]
        assert [r["group"] for r in rows] == ["2021-03", "2021-07", "2021-07"]
        assert len(almanac.shelf("timeline", rows, groups)["groups"]) == 2
        assert rows[0]["date"] != items[0]["label"]
        assert all(r["href"] == "/schedule/summon/4" for r in rows)
