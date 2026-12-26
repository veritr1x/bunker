"""Deck Builder: Subjugation bosses from the game data (deckbuilder/bighunt.py).

Also covers the boss phase in the simulator (sim.subjugation_battle).
"""

from types import SimpleNamespace

import pytest
from deckbuilder import bighunt, equip, experts, generate, subjugation
from deckbuilder_testlib import needs_master, needs_stage, staged_save, tables, use_sim

SARAFA, RION, SARYU = 35036, 33029, 34048
POOL = [35036, 33029, 31032, 32035, 34048, 32028, 34040, 31029, 34047, 35035, 34012, 34010, 34011]


@needs_master
class TestBossData:
    def test_five_bosses_one_per_element(self):
        bosses = bighunt.bosses(tables())
        assert [(b.id, b.element, b.name) for b in bosses] == [
            (1, "fire", "Fiery Cursed God"),
            (2, "water", "Soggy Cursed God"),
            (3, "wind", "Windy Cursed God"),
            (4, "light", "Bright Cursed God"),
            (5, "dark", "Bleak Cursed God"),
        ]

    def test_each_boss_has_five_difficulties_of_three_phases(self):
        fire = bighunt.bosses(tables())[0]
        assert sorted(fire.fights) == [1, 2, 3, 4, 5]
        f1 = fire.fights[1]
        assert (f1.costume_id, f1.level) == (118112101, 70572)
        assert fire.fights[5].costume_id == 118112501
        assert len(f1.phases) == 3
        p = f1.phases[0]
        assert p.frames == 3600
        assert [(t.at, t.down) for t in p.thresholds] == [(6000, False), (12000, True)]
        assert (p.thresholds[1].frames, p.thresholds[1].ratio) == (1050, 4.0)

    def test_gauge_from_a_hit(self):
        """A hit fills the gauge by its damage bracket, for the skill's hit count (five and more use the five-hit rows)."""
        p = bighunt.bosses(tables())[0].fights[1].phases[0]
        assert p.gauge(1, 10000) == 400  # 40‰ below the first bracket
        assert p.gauge(1, 40000) == 1200 + 100  # bracket 30000: 1200 + 10000 × 10‰
        assert p.gauge(9, 10000) == p.gauge(5, 10000)


@pytest.fixture(scope="class")
def boss_fight():
    t = tables()
    ex = experts.Experts.load(t)
    plan = equip.stage_plan([(SARAFA, RION, SARYU)], t, ex)
    with staged_save(plan, t) as (_, _, save), use_sim(t):
        party = equip.equip((SARAFA, RION, SARYU), equip.Mode("best"), save, save, t, ex).deck
        yield SimpleNamespace(experts=ex, stage=save, party=party)


@needs_stage
class TestBossFight:
    def test_boss_unit(self, boss_fight):
        fight = bighunt.bosses(tables())[0].fights[1]
        b = bighunt.boss_unit(fight, boss_fight.stage, tables())
        assert b["elem"] == "fire"
        assert b["df"] > 10000

    def test_a_phase_scores_the_damage_dealt(self, boss_fight):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        boss = bighunt.bosses(tables())[0]
        fight = boss.fights[1]
        r = battle.boss_phase(boss_fight.party, bighunt.boss_unit(fight, boss_fight.stage, tables()), fight.phases[0], tables())
        assert r["damage"] > 0
        assert r["t"] <= 60.0
        again = battle.boss_phase(boss_fight.party, bighunt.boss_unit(fight, boss_fight.stage, tables()), fight.phases[0], tables())
        assert r["damage"] == again["damage"]

    def test_knockdown_multiplies_damage(self, boss_fight):
        """Damage while the boss is down counts DamageRatio‰ times: a phase whose knock-down comes at once scores more."""
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        fight = bighunt.bosses(tables())[0].fights[1]
        boss = bighunt.boss_unit(fight, boss_fight.stage, tables())
        p = fight.phases[0]
        early = p._replace(thresholds=[bighunt.Threshold(1, True, 1050, 4.0)])
        never = p._replace(thresholds=[])
        a = battle.boss_phase(boss_fight.party, boss, early, tables())
        b = battle.boss_phase(boss_fight.party, boss, never, tables())
        assert (a["knockdowns"], b["knockdowns"]) == (1, 0)
        assert a["damage"] > b["damage"]


@pytest.fixture(scope="class")
def loadout_data():
    t = tables()
    ex = experts.Experts.load(t)
    plan = equip.stage_plan([(c,) for c in POOL], t, ex)
    with staged_save(plan, t) as (_, _, save):
        gen = generate.Generator(t, ex, save, save, pool=POOL, meta_size=1, runs=1)
        loadouts = subjugation.rank(gen, bighunt.boss(t, 1), 5, equip.Mode("best"), candidates=40, alternatives=4)
        yield SimpleNamespace(stage=save, experts=ex, gen=gen, loadouts=loadouts)


@needs_stage
class TestLoadout:
    """The best nine characters for a boss: three decks, no character twice, ranked by total damage.

    Each deck fights one of the three phases.
    """

    def test_three_decks_of_nine_different_characters(self, loadout_data):
        data = loadout_data
        assert data.loadouts
        character = lambda c: tables().idx("Costume", "CostumeId")[c]["CharacterId"]
        for lo in data.loadouts:
            assert len(lo.decks) == 3
            chars = [character(c) for d in lo.decks for c in d.lineup]
            assert len(chars) == 9
            assert len(set(chars)) == 9, lo.decks

    def test_ranked_by_total_damage_of_the_three_phases(self, loadout_data):
        data = loadout_data
        totals = [lo.damage for lo in data.loadouts]
        assert totals == sorted(totals, reverse=True)
        for lo in data.loadouts:
            assert lo.damage == sum(d.damage for d in lo.decks)
            assert [d.phase for d in lo.decks] == [1, 2, 3]
        assert len({frozenset(d.lineup for d in lo.decks) for lo in data.loadouts}) == len(data.loadouts)

    def test_decks_hit_the_bosss_weakness(self, loadout_data):
        """The Fiery Cursed God takes x0.5 from all but water: every deck mains water weapons."""
        for lo in loadout_data.loadouts:
            for d in lo.decks:
                assert d.elements == ("water", "water", "water"), d.name

    def test_the_waves_share_the_knock_down_gauge(self, loadout_data):
        """A wave without a knock-down hands its gauge to the next (the game's rule)."""
        for lo in loadout_data.loadouts:
            assert lo.decks[0].gauge_in == 0.0
            for a, b in zip(lo.decks, lo.decks[1:], strict=False):
                assert b.gauge_in == (0.0 if a.knockdowns else a.gauge_out)
