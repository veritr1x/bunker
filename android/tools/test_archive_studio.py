"""Exercise the actual staged modules using miniature directories and historical records."""
from collections import Counter
import math
from pathlib import Path
import unittest
import tempfile

from archive import almanac, draws, media, objects, performances, schedule
from archive.locations import LOCATIONS, SKIES, skies, stage_group
from archive.words import resolve


class Staged(unittest.TestCase):
    def test_each_sky_is_offered_once(self):
        self.assertEqual(max(Counter(key for line in SKIES for key in line).values()), 1)
        self.assertEqual(len(skies(LOCATIONS)), len({tuple(line) for line in SKIES if set(line) & set(LOCATIONS)}))
        line = next(line for line in SKIES if len(line) > 1)
        self.assertEqual(skies(line[1:]), [line[1]])  # the next set with it, where the first is not installed

    def test_costume_draws(self):
        for region, expected in (("global", 597), ("jp", 557)):
            by_costume, since = draws.index(region)
            self.assertEqual(len(by_costume), 191)
            self.assertEqual(len(since), 89)
            self.assertEqual(len({i for rows in by_costume.values() for i in rows}), expected)
            self.assertNotIn(10101, by_costume)  # Wounded Hunter, not a summon
            yuletide = by_costume[32022]
            self.assertEqual(yuletide[439][0], "featured")
            self.assertTrue(yuletide[440][1]["paid"])
            self.assertEqual(yuletide[534][0], "selection")
            self.assertNotIn(32022, since)
            source = {key: dict(first=i, number=key) for i, key in enumerate(yuletide)}
            listing = draws.appearances(32022, region, source)
            self.assertEqual(len(listing["rows"]), 17)
            steps = {r["number"]: r["steps"] for r in listing["rows"] if r["steps"]}
            self.assertEqual(steps, {605001: ["2"], 606001: ["2"], 607001: ["2"]})
            self.assertTrue(next(r for r in listing["rows"] if r["number"] == 586)["unowned"])
            self.assertEqual(by_costume[23000][439][0], "pool")
            self.assertEqual(any(9100004 in rows for rows in by_costume.values()), region == "global")
        self.assertEqual(draws.index(None), ({}, {}))

    def test_banner_costumes_use_draws_and_do_not_infer_from_exchange_items(self):
        class Index:
            @staticmethod
            def costume_index():
                for ident in (32022, 23000, 10101):
                    yield "Character", dict(costume_id=ident, asset=f"ch{ident:06d}")

        index = Index()
        self.assertEqual(draws.lineup(index, None, 439), {})
        self.assertEqual(draws.lineup(index, "global", -1), {})
        rows = draws.lineup(index, "global", 439)
        self.assertEqual({k: [r["costume"]["costume_id"] for r in g] for k, g in rows.items()},
                         {"featured": [32022], "pool": [23000]})
        self.assertEqual(draws.lineup(index, "global", 605001)["selection"][0]["steps"], ["2"])
        self.assertTrue(draws.lineup(index, "global", 586)["selection"][0]["unowned"])
        self.assertTrue(draws.lineup(index, "global", 439, "ch032022")["featured"][0]["selected"])

    def test_paired_weapon_uses_exact_costume_and_installed_catalog_roots(self):
        class Inventory:
            def master(self, table):
                return {"m_catalog_weapon": [{"WeaponId": 320431}, {"WeaponId": 350401}],
                        "m_costume": [{"CostumeId": 32022, "SkillfulWeaponType": 1}],
                        "m_weapon": [dict(WeaponId=wid, WeaponCategoryType=1, WeaponType=1,
                                          AssetVariationId=variant, RarityType=40)
                                     for wid, variant in [(320431, 50), (320432, 50), (350401, 30)]]}[table]

            def weapon_names(self):
                return {"wp001050": "Immaculate Wish", "wp001030": "Rebel Knife"}

            def texts(self, prefix):
                return {}

        inventory = Inventory()
        rows = draws.weapon_rows(inventory, lambda keys: set(keys) - {"wp001030"})
        self.assertEqual([(r["id"], r["asset"]) for r in rows], [(320431, "wp001050")])
        self.assertEqual(draws.equipment(inventory, 32022, rows)["paired"], 320431)
        self.assertEqual(len(draws.catalogue()["pairs"]), 280)
        self.assertIsNone(draws.equipment(inventory, 1000023, rows)["paired"])

    def test_controller_sources_are_restricted(self):
        self.assertTrue(performances.playable("ch019004", "anim_bt_ch004_idle_01_01_lp"))
        self.assertTrue(performances.playable("ch049001", "anim_fc_ch020_happy_lp"))
        self.assertTrue(performances.playable("ch050001", "anim_bt_ch027_walk_000_01_lp"))
        self.assertFalse(performances.playable("ch049001", "anim_bt_ch020_ch020002_skill_009"))
        self.assertFalse(performances.playable("ch019001", "anim_bt_ch004_avoid_01"))
        self.assertFalse(performances.playable("ch050001", "anim_pb_ch027_walk_01"))
        self.assertFalse(performances.playable("ch019001", "anim_bt_ch004_../other"))

    def test_places(self):
        self.assertEqual(len(media.Models.STAGES), len(set(media.Models.STAGES)))
        self.assertEqual(len(media.Models.STAGES), 134)
        self.assertEqual(Counter(map(stage_group, LOCATIONS)), {"viewer": 22, "field": 63, "tower": 35})
        self.assertEqual(stage_group("fd002003"), "viewer")
        for name, _, light, *values in LOCATIONS.values():
            self.assertTrue(name and light and len(values) == 4)
            self.assertTrue(all(map(math.isfinite, values)))

    def test_distinct_objects_and_cache(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        folder = Path(scratch.name)
        models = media.Models(folder / "bundles", folder / "models", lambda *_: "")
        self.assertEqual(Counter(map(objects.object_tab, objects.OBJECTS)), {"props": 43, "scenery": 60})
        pair = ["prop-oa007001", "scenery-oa007001"]
        self.assertFalse(models.available(pair))
        for name in pair:
            root = objects.actor_folder(models.actors, name)
            mesh = root / "mesh/oa007001.assetbundle"
            mesh.parent.mkdir(parents=True)
            mesh.touch()
            self.assertTrue(models.has(name))
            if name == pair[0]:
                self.assertFalse(models.has(pair[1]))
        self.assertEqual(models.available(pair), set(pair))
        self.assertFalse(models.has("prop-../oa007001"))
        for invalid in ("../fd002003", "fd999999", "fd002003"):
            with self.assertRaises(FileNotFoundError):
                models.environment(invalid)

    def test_clip_families(self):
        self.assertTrue(performances.playable("pc004002", "anim_pb_pc004_an_dizzywalk_01_lp"))
        self.assertFalse(performances.playable("pc004002", "anim_pb_pc005_an_dizzywalk_01_lp"))
        self.assertFalse(performances.playable("pc010001", "anim_pb_pc010_turn_r_090_04"))
        self.assertFalse(performances.playable("ch044001", "../anim_fc_ch044_anger_lp"))
        clips = [dict(clip="anim_fc_ch044_" + key + "_lp")
                 for key in ("twdefault", "anger", "a", "e", "close_eye")]
        self.assertEqual([len(group[-1]) for group in performances.expressions(clips, {})], [2, 1, 2])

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

        items = [dict(title="Test", kind="Summon", label=resolve(d["label"]),
                      link="/schedule?tab=summons#summon-4") for d in dates]
        groups = [dict(key="2021-07", label="July", items=items)]
        by_tab = {"summons": [dict(key="summon-4", icon="summon", href="/schedule/summon/4")]}
        rows = almanac.timeline(groups, by_tab, Archive())
        self.assertEqual([r["start"] for r in rows], [d["start"] for d in dates])
        self.assertEqual([r["group"] for r in rows], ["2021-03", "2021-07", "2021-07"])
        self.assertEqual(len(almanac.shelf("timeline", rows, groups)["groups"]), 2)
        self.assertNotEqual(rows[0]["date"], items[0]["label"])
        self.assertTrue(all(r["href"] == "/schedule/summon/4" for r in rows))


if __name__ == "__main__":
    unittest.main()
