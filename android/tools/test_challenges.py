#!/usr/bin/env python3
"""Pod Programs › Mods › Challenges: the game data changes behind Hard enemies,
Weakness only and Slow skills. Uses the real master data; skipped without it.
Needs the Android Python requirements and prepared sources."""
from pathlib import Path
import math, sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))
import android_calendar as cal  # noqa: E402
import android_challenges as ch  # noqa: E402

ORIGINAL = root / "inputs/20240404193219.bin.e"


class Challenges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ORIGINAL.is_file():
            raise unittest.SkipTest("needs inputs/20240404193219.bin.e")
        cls.toc, cls.blob = cal.read_master(ORIGINAL)

    def rows(self, table, changed=None):
        return ch.records(self.toc, self.blob, changed or {}, table)

    # Both 3.7.1 masters use these NPC costume instances for Subjugation.
    BOSSES = {(1, str(i)) for i in range(6915, 6940)}

    def check_hard_enemies(self, factor, include_subjugation=False):
        fixed = ch.unscaled_enemy_costumes(self.toc, self.blob, {}, include_subjugation=True)
        self.assertEqual(len(fixed), 85)
        self.assertTrue(fixed.isdisjoint(self.BOSSES))
        self.assertEqual(ch.unscaled_enemy_costumes(self.toc, self.blob, {}), fixed | self.BOSSES)
        changed = {}
        options = {"include_subjugation": True} if include_subjugation else {}
        n = ch.hard_enemies(self.toc, self.blob, changed, factor, **options)
        self.assertEqual(n, 9385 + (len(self.BOSSES) if include_subjugation else 0))
        before, after = self.rows("m_battle_npc_costume"), self.rows("m_battle_npc_costume", changed)
        linear = ch.linear_enemy_costumes(self.toc, self.blob, {})
        stats = ch.stat_sum(self.toc, self.blob, {})
        scaled = odd = cubic = 0
        for b, a in zip(before, after, strict=True):
            key = b["BattleNpcId"], b["BattleNpcCostumeUuid"]
            if (b["CostumeId"] < 1_000_000 or b["Level"] <= 0 or key in fixed
                    or (key in self.BOSSES and not include_subjugation)):
                self.assertEqual(a, b)
                continue
            self.assertEqual(a, {**b, "Level": a["Level"]})
            self.assertGreater(a["Level"], b["Level"], b)
            self.assertLess(a["Level"], 2**31)
            scaled += 1
            if b["CostumeId"] in linear:
                expected = (3 * b["Level"] + 1) // 2 if factor == 1.5 else factor * b["Level"]
                self.assertEqual(a["Level"], expected, b)
                odd += b["Level"] % 2
            else:
                want = factor * stats(b["CostumeId"], b["Level"])
                self.assertLess(abs(stats(a["CostumeId"], a["Level"]) - want), want * 0.02, b)
                cubic += 1
        self.assertEqual(scaled, n)
        self.assertGreater(odd, 0)
        self.assertEqual(cubic, 11)

    def test_hard_enemies_doubles_enemy_stats(self):
        self.check_hard_enemies(2)

    def test_hard_enemies_rounding_and_cubic(self):
        self.check_hard_enemies(1.5)

    def test_hard_enemies_subjugation_opt_in(self):
        for factor in (1.5, 2):
            with self.subTest(factor=factor):
                self.check_hard_enemies(factor, include_subjugation=True)

    def test_subjugation_setting_reaches_game_data(self):
        settings = {"hardEnemiesSubjugation": True}
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out.bin.e"
            self.assertFalse(ch.transform(ORIGINAL, out, settings, words={}))
            self.assertFalse(ch.wanted(settings, words={})["hardEnemiesSubjugation"])
            settings["hardEnemies"] = 2
            self.assertTrue(ch.wanted(settings, words={})["hardEnemiesSubjugation"])
            self.assertTrue(ch.transform(ORIGINAL, out, settings, words={}))
            toc, blob = cal.read_master(out)
        changed = {}
        ch.hard_enemies(self.toc, self.blob, changed, 2, include_subjugation=True)
        self.assertEqual(ch.records(toc, blob, {}, "m_battle_npc_costume"),
                         self.rows("m_battle_npc_costume", changed))

    def test_hard_enemies_stats_stay_in_range_at_every_setting(self):
        # Some enemies' curves peak and fall (concave): past the peak a ×N
        # target can't be reached, and the level stays at the peak.
        stats = ch._stat_functions(self.toc, self.blob, {})
        for factor in (1.5, 2, 3, 5):
            changed = {}
            ch.hard_enemies(self.toc, self.blob, changed, factor, include_subjugation=True)
            for b, a in zip(self.rows("m_battle_npc_costume"), self.rows("m_battle_npc_costume", changed)):
                before = [ch.evaluate(t, p, b["Level"]) for t, p in stats.get(b["CostumeId"], [])]
                if sum(before) <= 0:  # stats not from these curves: no change that matters
                    continue
                if a["Level"] == b["Level"]:
                    continue
                values = [ch.evaluate(t, p, a["Level"]) for t, p in stats[a["CostumeId"]]]
                self.assertTrue(all(0 <= v < 2**31 for v in values), (factor, b, values))
                self.assertTrue(all(v > 0 for v, w in zip(values, before) if w > 0), (factor, b, values))
                self.assertGreater(sum(values), sum(before), (factor, b))

    def test_weakness_only(self):
        changed = {}
        ch.weakness_only(self.toc, self.blob, changed)
        for b, a in zip(self.rows("m_battle_attribute_damage_coefficient_group"),
                        self.rows("m_battle_attribute_damage_coefficient_group", changed)):
            if b["AttributeDamageCoefficientGroupId"] == 1 and b["DamageCoefficientPermil"] <= 1000:
                self.assertEqual(a["DamageCoefficientPermil"], b["DamageCoefficientPermil"] // 2)
            else:  # weakness hits, the enemies' side and the Arena's (scheme 2) stay
                self.assertEqual(a, b)

    def test_slow_skills(self):
        changed = {}
        self.assertGreaterEqual(ch.slow_skills(self.toc, self.blob, changed), 27000)
        player = ch.player_skill_details(self.toc, self.blob, {})
        before = {r["SkillDetailId"]: r for r in self.rows("m_skill_detail")}
        after = {r["SkillDetailId"]: r for r in self.rows("m_skill_detail", changed)}
        some = next(d for d in sorted(player) if before[d]["SkillCooltimeValue"] > 0)
        self.assertEqual(after[some]["SkillCooltimeValue"], math.ceil(before[some]["SkillCooltimeValue"] * 1.5))
        enemy_only = next(d for d in sorted(before) if d not in player and before[d]["SkillCooltimeValue"] > 0)
        self.assertEqual(after[enemy_only], before[enemy_only])
        self.assertFalse([t for t in changed if t.startswith("m_skill_cooltime_behaviour")])

    def test_transform_off_writes_nothing(self):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out.bin.e"
            self.assertFalse(ch.transform(ORIGINAL, out, {"hardEnemies": 1, "weaknessOnly": False, "slowSkills": False}))
            self.assertFalse(out.exists())

    def test_stat_curves_untouched(self):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out.bin.e"
            self.assertTrue(ch.transform(ORIGINAL, out, {"hardEnemies": 2, "weaknessOnly": True, "slowSkills": True}))
            toc, blob = cal.read_master(out)
        for table in ("m_numerical_function", "m_numerical_function_parameter_group", "m_costume_status_calculation"):
            o1, l1 = self.toc[table]
            o2, l2 = toc[table]
            self.assertEqual(bytes(self.blob[o1:o1 + l1]), bytes(blob[o2:o2 + l2]), table)


if __name__ == "__main__":
    unittest.main()
