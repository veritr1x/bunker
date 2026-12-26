"""Deck Builder: a Subjugation wave as the game plays it on Auto (deckbuilder/sim/subjugation_battle.py).

It is checked against fights recorded on the emulator (D5 Fiery Cursed God; the game's Battle Report and result screens), with the very decks they used (fixtures/deckbuilder/fights/fire_d5.json: the save's Subjugation decks 101-103):

  wave 1  Fio · Yuzuki · Sarafa      36.7M and 30.7M, knocked down about 1:45 into the wave
  wave 2  Yurie · Marie · 063y        1.1M and 1.0M, never knocked down
  wave 3  Levania · Saryu · Akeha    21.5M and about 28M
  a whole fight                       59.4M and 56.9M

Every boss's quests name about twenty bonus costumes of the element it is weak to (bighunt.Boss.bonus): more attack and
weapon skills 10% sooner, as the hit by hit recording of quest 4 shows.
"""

import itertools
import json
import random
import statistics
from types import SimpleNamespace

import pytest
from deckbuilder import bighunt, model
from deckbuilder_testlib import FIX, needs_master, tables, use_sim

FIGHT = FIX / "fights" / "fire_d5.json"
# These decks were also recorded hit by hit in the PC player on Auto, against quest 4 of the same boss: 200,371,948 on
# the result screen (waves 109.5M, 29.0M, 61.4M).
RECORDED_QUEST_4 = 200_371_948
# And against D5 itself: 93,897,074 (waves 62.9M, 0.9M, 29.9M; knocked down 83 s into wave 1, never in wave 2).
RECORDED_D5 = 93_897_074


@pytest.fixture(scope="class")
def rules_env():
    with use_sim(tables()):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import subjugation_battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        yield SimpleNamespace(sb=subjugation_battle)


@pytest.fixture(scope="class")
def recorded_fight():
    t = tables()
    fight = json.loads(FIGHT.read_text())
    save_inputs = lambda n: {"tables": fight["tables"], "user_id": 1, "deck_type": 5, "deck_number": n}
    with use_sim(t):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle, subjugation_battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        decks = [model.Deck.from_inputs(save_inputs(w["deck_number"])) for w in fight["waves"]]
        parties = [battle._side(d, t) for d in decks]
        f = bighunt.boss(t, fight["boss_id"]).fights[fight["difficulty"]]
        unit = bighunt.boss_unit(f, decks[0].save, t)
        runs = []
        for seed in range(5):
            g, waves = 0.0, []
            for i, party in enumerate(parties):
                r = subjugation_battle.wave(party, unit, f.phases[i], gauge=g, seed=seed)
                g = r["gauge"]
                waves.append(r)
            runs.append(waves)
        yield SimpleNamespace(fight=fight, sb=subjugation_battle, parties=parties, f=f, unit=unit, runs=runs)


@needs_master
class TestRules:
    def test_each_boss_is_weak_to_one_element(self, rules_env):
        assert {e: rules_env.sb.weakness(e) for e in ("fire", "water", "wind", "light", "dark")} == {
            "fire": "water",
            "water": "wind",
            "wind": "fire",
            "light": "dark",
            "dark": "light",
        }

    def test_pve_elements(self, rules_env):
        c = rules_env.sb.pve_coefficient
        assert (c("water", "fire"), c("fire", "water"), c("fire", "fire"), c("dark", "light")) == (1.5, 0.75, 1.0, 1.5)


@needs_master
class TestRecordedFight:
    def median(self, data, wave):
        return statistics.median(r[wave]["damage"] for r in data.runs)

    def test_the_water_deck_knocks_the_boss_down_late_in_wave_1(self, recorded_fight):
        kd = [r[0]["kd_at"] for r in recorded_fight.runs]
        assert all(k is not None for k in kd), kd
        assert 70 <= statistics.median(kd) <= 120, kd

    def test_the_fire_deck_never_knocks_it_down_and_barely_scratches_it(self, recorded_fight):
        assert all(r[1]["knockdowns"] == 0 for r in recorded_fight.runs)
        assert self.median(recorded_fight, 1) < 3e6

    @pytest.mark.parametrize("wave", [0, 2])
    def test_knocked_down_waves_within_twice_the_game(self, recorded_fight, wave):
        game = [f["damage"] for f in recorded_fight.fight["waves"][wave]["fights"]]
        m = self.median(recorded_fight, wave)
        assert min(game) / 2 <= m <= max(game) * 2, f"wave {wave + 1}: {m / 1e6:.1f}M, game {game}"

    def test_a_whole_fight_within_half_again_of_the_game(self, recorded_fight):
        game = [t["damage"] for t in recorded_fight.fight["totals"]]
        total = statistics.median(sum(w["damage"] for w in r) for r in recorded_fight.runs)
        assert min(game) / 1.5 <= total <= max(game) * 1.5, f"{total / 1e6:.1f}M, game {game}"

    @pytest.mark.parametrize(("difficulty", "game"), [(4, RECORDED_QUEST_4), (5, RECORDED_D5)])
    def test_the_fights_recorded_hit_by_hit_within_a_quarter_of_the_game(self, recorded_fight, difficulty, game):
        t = tables()
        with use_sim(t):
            from deckbuilder.sim import battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

            decks = [
                model.Deck.from_inputs(
                    {"tables": recorded_fight.fight["tables"], "user_id": 1, "deck_type": 5, "deck_number": w["deck_number"]}
                )
                for w in recorded_fight.fight["waves"]
            ]
            parties = [battle._side(d, t, actual_levels=True) for d in decks]
            f = bighunt.boss(t, recorded_fight.fight["boss_id"]).fights[difficulty]
            unit = bighunt.boss_unit(f, decks[0].save, t)
            totals = []
            for seed in range(5):
                g, total = 0.0, 0
                for i, party in enumerate(parties):
                    r = recorded_fight.sb.wave(party, unit, f.phases[i], gauge=g, seed=seed)
                    g = r["gauge"]
                    total += r["damage"]
                totals.append(total)
        m = statistics.median(totals)
        assert game * 0.75 <= m <= game * 1.25, f"{m / 1e6:.1f}M, game {game / 1e6:.1f}M"

    def test_companions_cast_one_at_a_time_in_turns(self, recorded_fight):
        # recorded in every fight: the middle fighter's companion first, the left one's about half a minute later
        rng = random.Random(0)  # noqa: S311  # deterministic game simulation
        b = recorded_fight.sb.SubjugationBattle(recorded_fight.parties[0], recorded_fight.unit, recorded_fight.f.phases[0], rng)
        b.run()
        casts = [(float(line.split("s", 1)[0]), line.split()[1]) for line in b.log if "companion" in line]
        assert len(casts) >= 2, casts
        assert [slot for _, slot in casts[:3]] == ["AM", "AL", "AR"][: len(casts)], casts
        assert all(later - sooner >= 1110 / 60 for (sooner, _), (later, _) in itertools.pairwise(casts)), casts

    def test_the_boss_names_its_bonus_costumes(self):
        bosses = {b.element: b for b in bighunt.bosses(tables())}
        assert {e: len(b.bonus) for e, b in bosses.items()} == {"fire": 18, "water": 18, "wind": 18, "light": 22, "dark": 21}
        rows = bosses["fire"].bonus[32024]  # New Year's Girl, water
        assert [lb for lb, _ in rows] == [0, 1, 2, 3, 4]
        assert rows[-1][1] == ((10000010, 1), (10000019, 1))  # attack up by half, weapon skills 10% sooner

    def test_a_bonus_costume_enters_with_more_attack_and_shorter_weapon_cooldowns(self, recorded_fight):
        sb, unit, party = recorded_fight.sb, recorded_fight.unit, recorded_fight.parties[0]  # Fio, Yuzuki (water), Sarafa
        entered = sb.with_bonus(party, unit)
        assert entered is not party
        assert sb.with_bonus(party, dict(unit, bonus={})) is party
        for slot, u in party.items():
            e = entered[slot]
            if u["elem"] != "water":
                assert e is u
                continue
            assert e["atk"] == u["atk"] + sum(b * 500 // 1000 for b in u["atk_bases"])  # four limit breaks: half again
            assert e["comp"]["atk"] == e["atk"]
            added = e["passives"][len(u["passives"]) :]
            assert [(o["op"], o["which"], o["mult"]) for o in added] == [("cdmult", "weapon", 0.9)]
        # recorded at quest 4: these two started their weapon skills at 0.729 of the data's cooldown, Sarafa at 0.81
        b = sb.SubjugationBattle(party, unit, recorded_fight.f.phases[0], random.Random(0))  # noqa: S311  # deterministic game simulation
        assert {u.t["elem"]: round(u.wmult, 3) for u in b.sides["A"]} == {"water": 0.729, "dark": 0.81}

    def test_auto_casts_character_and_companion_skills(self, recorded_fight):
        rng = random.Random(0)  # noqa: S311  # deterministic game simulation
        b = recorded_fight.sb.SubjugationBattle(recorded_fight.parties[0], recorded_fight.unit, recorded_fight.f.phases[0], rng)
        b.run()
        assert [line for line in b.log if " A" in line[:10] and " CS " in line], "no character skill on Auto"
        assert [line for line in b.log if " A" in line[:10] and "companion" in line], "no companion skill on Auto"
