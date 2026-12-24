"""Deck Builder: a Subjugation wave as the game plays it on Auto (deckbuilder/sim/subjugation_battle.py).

It is checked against fights recorded on the emulator (D5 Fiery Cursed God; the game's Battle Report and result screens), with the very decks they used (fixtures/deckbuilder/fights/fire_d5.json: the save's Subjugation decks 101-103):

  wave 1  Fio · Yuzuki · Sarafa      36.7M and 30.7M, knocked down about 1:45 into the wave
  wave 2  Yurie · Marie · 063y        1.1M and 1.0M, never knocked down
  wave 3  Levania · Saryu · Akeha    21.5M and about 28M
  a whole fight                       59.4M and 56.9M
"""

import json
import random
import statistics
from types import SimpleNamespace

import pytest
from deckbuilder import bighunt, model
from deckbuilder_testlib import FIX, needs_master, tables, use_sim

FIGHT = FIX / "fights" / "fire_d5.json"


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

    def test_character_skills_never_fire_on_auto(self, recorded_fight):
        rng = random.Random(0)  # noqa: S311  # deterministic game simulation
        b = recorded_fight.sb.SubjugationBattle(recorded_fight.parties[0], recorded_fight.unit, recorded_fight.f.phases[0], rng)
        b.run()
        assert not [line for line in b.log if " A" in line[:10] and " CS " in line], "a character skill on Auto"
        assert not [line for line in b.log if " A" in line[:10] and "companion" in line], "a companion skill on Auto"
