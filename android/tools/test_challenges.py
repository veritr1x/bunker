#!/usr/bin/env python3
"""Pod Programs › Mods › Challenges: the game data changes behind Hard enemies,
Weakness only and Slow skills. Uses the real master data; skipped without it.
Needs the uv environment and prepared sources."""

import math
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import android_calendar as cal
import android_challenges as ch
import pytest

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / "inputs/20240404193219.bin.e"


@pytest.fixture(scope="class")
def challenge_master():
    if not ORIGINAL.is_file():
        pytest.skip("needs inputs/20240404193219.bin.e")
    toc, blob = cal.read_master(ORIGINAL)
    return SimpleNamespace(toc=toc, blob=blob)


class TestChallenges:
    def rows(self, master, table, changed=None):
        return ch.records(master.toc, master.blob, changed or {}, table)

    # Both 3.7.1 masters use these NPC costume instances for Subjugation.
    BOSSES: ClassVar[set[tuple[int, str]]] = {(1, str(i)) for i in range(6915, 6940)}

    def check_hard_enemies(self, master, factor, include_subjugation=False):
        fixed = ch.unscaled_enemy_costumes(master.toc, master.blob, {}, include_subjugation=True)
        assert len(fixed) == 85
        assert fixed.isdisjoint(self.BOSSES)
        assert ch.unscaled_enemy_costumes(master.toc, master.blob, {}) == fixed | self.BOSSES
        changed = {}
        options = {"include_subjugation": True} if include_subjugation else {}
        n = ch.hard_enemies(master.toc, master.blob, changed, factor, **options)
        assert n == 9385 + (len(self.BOSSES) if include_subjugation else 0)
        before, after = self.rows(master, "m_battle_npc_costume"), self.rows(master, "m_battle_npc_costume", changed)
        linear = ch.linear_enemy_costumes(master.toc, master.blob, {})
        stats = ch.stat_sum(master.toc, master.blob, {})
        scaled = odd = cubic = 0
        for b, a in zip(before, after, strict=True):
            key = b["BattleNpcId"], b["BattleNpcCostumeUuid"]
            if b["CostumeId"] < 1_000_000 or b["Level"] <= 0 or key in fixed or (key in self.BOSSES and not include_subjugation):
                assert a == b
                continue
            assert a == {**b, "Level": a["Level"]}
            assert a["Level"] > b["Level"], b
            assert a["Level"] < 2**31
            scaled += 1
            if b["CostumeId"] in linear:
                expected = (3 * b["Level"] + 1) // 2 if factor == 1.5 else factor * b["Level"]
                assert a["Level"] == expected, b
                odd += b["Level"] % 2
            else:
                want = factor * stats(b["CostumeId"], b["Level"])
                assert abs(stats(a["CostumeId"], a["Level"]) - want) < want * 0.02, b
                cubic += 1
        assert scaled == n
        assert odd > 0
        assert cubic == 11

    def test_hard_enemies_doubles_enemy_stats(self, challenge_master):
        self.check_hard_enemies(challenge_master, 2)

    def test_hard_enemies_rounding_and_cubic(self, challenge_master):
        self.check_hard_enemies(challenge_master, 1.5)

    @pytest.mark.parametrize("factor", [1.5, 2], ids=["rounding", "double"])
    def test_hard_enemies_subjugation_opt_in(self, challenge_master, factor):
        self.check_hard_enemies(challenge_master, factor, include_subjugation=True)

    def test_subjugation_setting_reaches_game_data(self, challenge_master):
        settings = {"hardEnemiesSubjugation": True}
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out.bin.e"
            assert not ch.transform(ORIGINAL, out, settings, words={})
            assert not ch.wanted(settings, words={})["hardEnemiesSubjugation"]
            settings["hardEnemies"] = 2
            assert ch.wanted(settings, words={})["hardEnemiesSubjugation"]
            assert ch.transform(ORIGINAL, out, settings, words={})
            toc, blob = cal.read_master(out)
        changed = {}
        ch.hard_enemies(challenge_master.toc, challenge_master.blob, changed, 2, include_subjugation=True)
        assert ch.records(toc, blob, {}, "m_battle_npc_costume") == self.rows(challenge_master, "m_battle_npc_costume", changed)

    @pytest.mark.parametrize("factor", [1.5, 2, 3, 5], ids=["1.5x", "2x", "3x", "5x"])
    def test_hard_enemies_stats_stay_in_range_at_every_setting(self, challenge_master, factor):
        # Some enemies' curves peak and fall (concave): past the peak a ×N
        # target can't be reached, and the level stays at the peak.
        stats = ch._stat_functions(challenge_master.toc, challenge_master.blob, {})
        changed = {}
        ch.hard_enemies(challenge_master.toc, challenge_master.blob, changed, factor, include_subjugation=True)
        before_rows = self.rows(challenge_master, "m_battle_npc_costume")
        after_rows = self.rows(challenge_master, "m_battle_npc_costume", changed)
        for b, a in zip(before_rows, after_rows, strict=False):
            before = [ch.evaluate(t, p, b["Level"]) for t, p in stats.get(b["CostumeId"], [])]
            if sum(before) <= 0:  # stats not from these curves: no change that matters
                continue
            if a["Level"] == b["Level"]:
                continue
            values = [ch.evaluate(t, p, a["Level"]) for t, p in stats[a["CostumeId"]]]
            assert all(0 <= v < 2**31 for v in values), (factor, b, values)
            assert all(v > 0 for v, w in zip(values, before, strict=False) if w > 0), (factor, b, values)
            assert sum(values) > sum(before), (factor, b)

    def test_weakness_only(self, challenge_master):
        changed = {}
        ch.weakness_only(challenge_master.toc, challenge_master.blob, changed)
        for b, a in zip(
            self.rows(challenge_master, "m_battle_attribute_damage_coefficient_group"),
            self.rows(challenge_master, "m_battle_attribute_damage_coefficient_group", changed),
            strict=False,
        ):
            if b["AttributeDamageCoefficientGroupId"] == 1 and b["DamageCoefficientPermil"] <= 1000:
                assert a["DamageCoefficientPermil"] == b["DamageCoefficientPermil"] // 2
            else:  # weakness hits, the enemies' side and the Arena's (scheme 2) stay
                assert a == b

    def test_slow_skills(self, challenge_master):
        changed = {}
        assert ch.slow_skills(challenge_master.toc, challenge_master.blob, changed) >= 27000
        player = ch.player_skill_details(challenge_master.toc, challenge_master.blob, {})
        before = {r["SkillDetailId"]: r for r in self.rows(challenge_master, "m_skill_detail")}
        after = {r["SkillDetailId"]: r for r in self.rows(challenge_master, "m_skill_detail", changed)}
        some = next(d for d in sorted(player) if before[d]["SkillCooltimeValue"] > 0)
        assert after[some]["SkillCooltimeValue"] == math.ceil(before[some]["SkillCooltimeValue"] * 1.5)
        enemy_only = next(d for d in sorted(before) if d not in player and before[d]["SkillCooltimeValue"] > 0)
        assert after[enemy_only] == before[enemy_only]
        assert not [t for t in changed if t.startswith("m_skill_cooltime_behaviour")]

    def test_transform_off_writes_nothing(self, challenge_master):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out.bin.e"
            assert not ch.transform(ORIGINAL, out, {"hardEnemies": 1, "weaknessOnly": False, "slowSkills": False})
            assert not out.exists()

    def test_stat_curves_untouched(self, challenge_master):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out.bin.e"
            assert ch.transform(ORIGINAL, out, {"hardEnemies": 2, "weaknessOnly": True, "slowSkills": True})
            toc, blob = cal.read_master(out)
        for table in ("m_numerical_function", "m_numerical_function_parameter_group", "m_costume_status_calculation"):
            o1, l1 = challenge_master.toc[table]
            o2, l2 = toc[table]
            assert bytes(challenge_master.blob[o1 : o1 + l1]) == bytes(blob[o2 : o2 + l2]), table
