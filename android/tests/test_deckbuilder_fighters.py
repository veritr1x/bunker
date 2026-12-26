"""Deck Builder: cached fighters (deckbuilder/fighters.py).

Each costume's fighter is built once from its loadout; a deck's fighters are assembled from the cache, its party-wide statuses shared as the client shares them (power.actors_for). They must equal building the whole deck, exactly, and fight the same.
"""

import itertools
import random
from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, fighters, model, power
from deckbuilder_testlib import needs_stage, staged_save, tables, use_sim

LINEUPS = [(35036, 33029, 34048), (31032, 32035, 34040), (32028, 31029, 34047), (35035, 34012, 34010)]


@pytest.fixture(scope="class")
def fighter_cache():
    t = tables()
    ex = experts.Experts.load(t)
    plan = equip.stage_plan(LINEUPS, t, ex, extra_sets=[17])
    with staged_save(plan, t) as (_, _, save), use_sim(t):
        specs = {}
        for lineup in LINEUPS:
            eq = equip.equip(lineup, equip.Mode("best"), save, save, t, ex)
            specs.update(dict(zip(lineup, eq.specs, strict=False)))
        # one support with Purity (a party-wide Attack status): the case where teammates change each other's stats
        pk = equip._Picker(save, save, t, equip.Mode("best"))
        specs[33029] = specs[33029]._replace(memoirs=equip._memoirs(pk, 17, "support", t))
        cache = fighters.FighterCache(t, save)
        for c, s in specs.items():
            cache.add(c, s)
        yield SimpleNamespace(stage=save, experts=ex, specs=specs, cache=cache)


@needs_stage
class TestFighterCache:
    def built(self, fighter_cache, lineup):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        deck = model.compose(fighter_cache.stage, fighter_cache.stage, [fighter_cache.specs[c] for c in lineup], 2, 7, tables())
        return battle._side(deck, tables())

    def test_cached_fighters_equal_a_built_deck(self, fighter_cache):
        costumes = sorted(fighter_cache.specs)
        for lineup in list(itertools.permutations(costumes, 3))[:60]:
            assert fighter_cache.cache.side(lineup) == self.built(fighter_cache, lineup), lineup

    def test_cached_force_equals_the_deck_power(self, fighter_cache):
        """A deck's Force from the cache equals power.deck_power of the deck built whole.

        Each actor keeps its own identity: skill power counts a skill's owner by it.
        """
        for lineup in list(itertools.permutations(sorted(fighter_cache.specs), 3))[:40]:
            deck = model.compose(fighter_cache.stage, fighter_cache.stage, [fighter_cache.specs[c] for c in lineup], 2, 7, tables())
            assert fighter_cache.cache.force(lineup) == power.deck_power(deck, tables()).total, lineup

    def test_fighters_and_force_together(self, fighter_cache):
        """side_force computes the stats once for both: the same fighters and Force as side() and force()."""
        for lineup in list(itertools.permutations(sorted(fighter_cache.specs), 3))[:40]:
            assert fighter_cache.cache.side_force(lineup) == (fighter_cache.cache.side(lineup), fighter_cache.cache.force(lineup)), lineup

    def test_party_statuses_reach_the_teammates(self, fighter_cache):
        """Some fighters' stats are changed by their teammates (party-wide statuses): the sharing is exercised."""
        stat = lambda t: (t["hp"], t["atk"], t["df"], t["agi"])
        changed = 0
        for lineup in itertools.permutations(sorted(fighter_cache.specs), 3):
            side = fighter_cache.cache.side(lineup)
            changed += sum(stat(side[s]) != stat(fighter_cache.cache._templates[c]) for s, c in zip("LMR", lineup, strict=False))
        assert changed > 0

    @pytest.mark.parametrize("manual", [True, False])
    def test_cached_fighters_fight_the_same(self, fighter_cache, manual):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        a, b = (35036, 33029, 34048), (31032, 32035, 34040)
        x = battle.Battle(fighter_cache.cache.side(a), fighter_cache.cache.side(b), random.Random(0), manual)  # noqa: S311
        x.logging = False
        y = battle.Battle(self.built(fighter_cache, a), self.built(fighter_cache, b), random.Random(0), manual)  # noqa: S311
        y.logging = False
        assert x.run() == y.run()
