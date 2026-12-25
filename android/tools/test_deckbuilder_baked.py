"""Deck Builder: All maxed results baked at build time (deckbuilder/baked.py).

The shipped format, its ranked lists, the fighter fingerprint.
"""

import itertools
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import android_deckbuilder as db
import pytest
from deckbuilder import baked, equip, experts, generate, power
from deckbuilder_testlib import HAVE_MASTER, needs_stage, staged_save, tables


def rec(lineup, aw, am, dw, dm, f):
    return baked.Record(tuple(lineup), aw, am, dw, dm, f)


ROWS = [
    rec((1, 2, 3), 1.0, 0.25, 0.8, 0.1, 400000),
    rec((1, 2, 4), 0.6, -0.1, 1.0, 0.5, 350000),
    rec((2, 3, 4), 0.6, 0.2, 0.0, -0.4, 500000),
    rec((4, 3, 1), 0.0, -0.9, 0.4, 0.05, 300000),
]
LOADOUTS: dict[int, dict[str, Any]] = {
    c: {
        "costume_id": c,
        "element": e,
        "role": "attacker",
        "main_weapon": 100 + c,
        "subs": [],
        "companion": None,
        "memoir_set": None,
        "debris": None,
    }
    for c, e in ((1, "fire"), (2, "water"), (3, "wind"), (4, "dark"))
}


class TestFormat:
    @pytest.fixture(autouse=True)
    def _format_dir(self):
        self.dir = tempfile.TemporaryDirectory()
        try:
            self.path = Path(self.dir.name)
            baked.write(self.path, LOADOUTS, "abc123", ROWS, extra={"bake": "test"})
            self.b = baked.Baked.load(self.path)
            yield
        finally:
            self.dir.cleanup()

    def test_round_trip_in_rank_order(self):
        """Attack ranks by attack win then margin (and Force), defense by defense win then margin.

        Values are kept to 4 decimals; lineups are in slot order.
        """
        assert [r.lineup for r in self.b.records("attack")] == [(1, 2, 3), (2, 3, 4), (1, 2, 4), (4, 3, 1)]
        assert [r.lineup for r in self.b.records("defense")] == [(1, 2, 4), (1, 2, 3), (4, 3, 1), (2, 3, 4)]
        assert self.b.records("attack")[0] == ROWS[0]
        assert self.b.fingerprint == "abc123"
        assert self.b.element(2) == "water"
        assert self.b.meta["bake"] == "test"

    def test_the_force_list(self):
        """A third list ranks decks by Force with each costume's Force loadout (force_loadouts)."""
        flo = {c: dict(lo, main_weapon=500 + c) for c, lo in LOADOUTS.items()}
        baked.write(
            self.path, LOADOUTS, "abc", ROWS, force_rows=[((1, 2, 3), 600000), ((2, 3, 4), 650000), ((4, 3, 1), 610000)], force_loadouts=flo
        )
        b = baked.Baked.load(self.path)
        assert [(r.lineup, r.force) for r in b.records("force")] == [((2, 3, 4), 650000), ((4, 3, 1), 610000), ((1, 2, 3), 600000)]
        assert b.loadouts_for("force")[2]["main_weapon"] == 502
        assert b.loadouts_for("match")[2]["main_weapon"] == 102

    def test_keeps_only_the_top(self):
        b = baked.write(self.path, LOADOUTS, "x", ROWS, keep=2)
        b = baked.Baked.load(self.path)
        assert [r.lineup for r in b.records("attack")] == [(1, 2, 3), (2, 3, 4)]
        assert [r.lineup for r in b.records("defense")] == [(1, 2, 4), (1, 2, 3)]

    def test_missing_data_is_none(self):
        assert baked.Baked.load(self.path / "nowhere") is None

    def test_the_opponents_it_was_scored_against(self):
        """The bake names its opponents: meta_decks and meta_top.

        meta_decks are the experts' meta decks as it equipped them, in baked loadouts, with their weights; meta_top are its own strongest decks. A bake that names none was scored against the app's own meta.
        """
        assert (self.b.meta_decks, self.b.meta_top) == ([], [])
        md = [{"name": "Expert", "weight": 1.0, "loadouts": [LOADOUTS[1], LOADOUTS[2], LOADOUTS[3]]}]
        baked.write(self.path, LOADOUTS, "x", ROWS, meta_decks=md, meta_top=[(1, 2, 3), (4, 3, 1)])
        b = baked.Baked.load(self.path)
        assert (b.meta_decks, b.meta_top) == (md, [(1, 2, 3), (4, 3, 1)])


class TestDebris:
    """The game holds one of each debris in a deck.

    A debris an earlier character already has is replaced on the later one by its next in order (first not taken).
    """

    def test_a_debris_twice_goes_to_the_next(self):
        lo = {c: dict(LOADOUTS[c], debris=d) for c, d in ((1, 900), (2, 900), (3, 901))}
        order = lambda element: [900, 901, 902]
        out = baked.deck_loadouts((1, 2, 3), lo, order)
        assert [x["debris"] for x in out] == [900, 902, 901]
        assert [x["costume_id"] for x in out] == [1, 2, 3]
        assert lo[2]["debris"] == 900  # the shared loadouts are not changed

    def test_no_debris_or_none_left(self):
        lo = {c: dict(LOADOUTS[c], debris=d) for c, d in ((1, 900), (2, 900), (3, None))}
        out = baked.deck_loadouts((1, 2, 3), lo, lambda e: [900])
        assert [x["debris"] for x in out] == [900, None, None]


POOL = [35036, 33029, 31032, 32035, 34048, 32028]


@pytest.fixture(scope="class")
def baked_generator():
    t = tables()
    ex = experts.Experts.load(t)
    meta = [lineup.costumes for lineup in sorted(ex.meta_pool(), key=lambda lineup: -lineup.weight)[:1]]
    plan = equip.stage_plan([(c,) for c in POOL] + meta, t, ex)
    with staged_save(plan, t) as (d, _, save):
        los = {}
        for c in POOL:
            spec = equip.equip((c,), equip.Mode("best"), save, save, t, ex).specs[0]
            pid = lambda kind, ref: save.piece_id(kind, ref.uuid) if ref else None
            los[c] = {
                "costume_id": c,
                "role": equip.role(c, ex),
                "element": equip.element_of(c, t),
                "main_weapon": pid("weapon", spec.main_weapon),
                "subs": [pid("weapon", w) for w in spec.subs],
                "companion": pid("companion", spec.companion),
                "memoir_set": None,
                "debris": pid("debris", spec.debris),
            }
        char = {c: t.idx("Costume", "CostumeId")[c]["CharacterId"] for c in POOL}
        combos = [c for c in itertools.combinations(POOL, 3) if len({char[x] for x in c}) == 3]
        rows = [baked.Record(c, round(1 - i / 40, 4), 0.0, round(i / 40, 4), 0.0, 300000 + 1000 * i) for i, c in enumerate(combos)]
        root = Path(d.name)
        bdir = root / "baked"
        # the Force list: the same loadouts with each costume's last sub weapon as its main (a different loadout)
        flos = {c: (dict(lo, main_weapon=lo["subs"][-1], subs=lo["subs"][:-1]) if lo["subs"] else lo) for c, lo in los.items()}
        force_rows = [(r.lineup, 600000 - 1000 * i) for i, r in enumerate(reversed(rows))]
        baked.write(bdir, los, "fp", rows, force_rows=force_rows, force_loadouts=flos)
        gen = generate.Generator(t, ex, save, save, baked=baked.Baked.load(bdir), meta_size=1, runs=1)
        yield SimpleNamespace(ex=ex, stage=save, los=los, rows=rows, root=root, flos=flos, force_rows=force_rows, gen=gen)


@needs_stage
class TestGenerator:
    """All maxed against the general meta answered from the baked lists.

    The baked lists keep their order and the same filters with the baked gear in the deck; the live search answers what the bake does not cover.
    """

    def criteria(self, **kw):
        return generate.Criteria(**dict({"deck_for": "attack", "mode": equip.Mode("best")}, **kw))

    def test_attack_and_defense_in_baked_order(self, baked_generator):
        data = baked_generator
        page = data.gen.page(self.criteria(), 0, 4)
        assert [r.lineup for r in page.items] == [r.lineup for r in data.rows[:4]]
        assert [r.rank for r in page.items] == [1, 2, 3, 4]
        assert page.total == len(data.rows)
        r = page.items[0]
        # ranked by the bake, but its numbers are the deck's as a write makes it, against the bake's opponents: what
        # the deck's write summary shows with everything ticked
        assert (r.win_rate, r.margin) == data.gen.outcome(r.deck, self.criteria(), data.gen.baked_opponents())
        assert r.force == power.deck_power(r.deck, tables()).total
        assert r.win_rate == data.gen.rate(r.deck, self.criteria())
        d = data.gen.page(self.criteria(deck_for="defense"), 0, 2)
        top = sorted(data.rows, key=lambda r: -r.defense_win)[:2]
        assert [r.lineup for r in d.items] == [r.lineup for r in top]
        assert [(r.win_rate, r.margin) for r in d.items] == [
            data.gen.outcome(r.deck, self.criteria(deck_for="defense"), data.gen.baked_opponents()) for r in d.items
        ]

    def test_filters_and_force_sort(self, baked_generator):
        data = baked_generator
        page = data.gen.page(self.criteria(exclude=frozenset({35036})), 0, 50)
        assert page.items and all(35036 not in r.lineup for r in page.items)
        forced = data.gen.page(self.criteria(sort="force"), 0, 3)
        assert [r.lineup for r in forced.items] == [lineup for lineup, _force in sorted(data.force_rows, key=lambda x: -x[1])[:3]]
        assert forced.items[0].equipped.specs[0].main_weapon.uuid == data.stage.pick(
            "weapon", weapon_id=data.flos[forced.items[0].lineup[0]]["main_weapon"]
        )

    def test_the_deck_holds_the_baked_gear(self, baked_generator):
        data = baked_generator
        r = data.gen.page(self.criteria(), 0, 1).items[0]
        for c, spec in zip(r.lineup, r.equipped.specs, strict=False):
            assert data.stage.piece_id("weapon", spec.main_weapon.uuid) == data.los[c]["main_weapon"]
        assert r.elements == tuple(data.los[c]["element"] for c in r.lineup)
        assert r.deck.characters()[0]

    def test_shown_numbers_are_against_the_bakes_opponents(self, baked_generator):
        """A Force-list deck's win rate and margin (its gear was never fought) are simulated against the bake's opponents.

        Opponents are its meta decks in their shipped loadouts (built as the app equips them) and its meta_top decks in their baked loadouts, every opponent weighted alike.
        """
        data = baked_generator
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        md = baked.meta_decks(data.gen, data.ex, data.stage, tables())
        assert [battle._side(baked.meta_deck(d, i, data.stage, tables()), tables()) for i, d in enumerate(md)] == [
            battle._side(d, tables()) for d, _, _ in data.gen.meta()
        ]  # the shipped loadouts rebuild them
        top = [data.rows[-1].lineup]
        bdir = data.root / "baked_top"
        baked.write(bdir, data.los, "fp", data.rows, meta_decks=md, meta_top=top, force_rows=data.force_rows, force_loadouts=data.flos)
        gen = generate.Generator(tables(), data.ex, data.stage, data.stage, baked=baked.Baked.load(bdir), meta_size=1, runs=1)
        opp = gen.baked_opponents()
        assert [w for _, w, _ in opp] == [0.5, 0.5]
        ids = lambda d: tuple(ch.costume.id for ch in d.characters() if ch)
        assert ids(opp[1][0]) == top[0]
        r = gen.page(self.criteria(sort="force"), 0, 1).items[0]  # the Force list's gear was never fought: simulated
        assert (r.win_rate, r.margin) == gen.outcome(r.deck, self.criteria(sort="force"), opp)
        assert data.gen.baked_opponents() == data.gen.meta()  # a bake that names none: the app's own meta

    def test_what_the_bake_does_not_cover_searches_live(self, baked_generator):
        """What I own, an opponent, minimum stats or Fewest to add depend on the player's save or the opponent.

        The live search answers them.
        """
        data = baked_generator
        assert data.gen.baked_applies(self.criteria())
        assert data.gen.baked_applies(self.criteria(deck_for="defense", sort="force"))
        for c in (
            self.criteria(mode=equip.Mode("owned", 2)),
            self.criteria(against=object()),
            self.criteria(min_stats={"agi": 1000}),
            self.criteria(sort="fewest"),
        ):
            assert not data.gen.baked_applies(c)


class TestStagePlan:
    """The phone's stage holds every baked costume and piece (the baked decks are written from it)."""

    def test_plan_holds_the_baked_pieces_and_merges(self):
        if not HAVE_MASTER:
            pytest.skip("no master data")
        los = {
            c: dict(
                LOADOUTS[c],
                subs=[200 + c],
                companion=7 if c < 3 else None,
                memoir_set=10 if c == 1 else None,
                debris=900 + (c % 2),
                **({"karma": {"1": 4, "2": 7, "3": 16}} if c == 2 else {}),
            )
            for c in LOADOUTS
        }
        b = baked.Baked(Path(), {"costumes": sorted(los), "loadouts": {str(c): lo for c, lo in los.items()}, "fingerprint": "x"})
        plan = db._baked_plan(b, tables())
        assert plan["costume_ids"] == [1, 2, 3, 4]
        assert plan["weapon_ids"] == [101, 102, 103, 104, 201, 202, 203, 204]
        assert (plan["companion_ids"], plan["thought_ids"]) == ([7], [900, 901])
        assert len(plan["memoirs"]) == 9  # set 10: three pieces for each build (attacker, support, Force)
        assert plan["costume_karma"] == {2: {"1": 4, "2": 7, "3": 16}}  # each costume's baked karma
        merged = db._merge_plans(
            {"costume_ids": [4, 9], "weapon_ids": [101], "companion_ids": [], "thought_ids": [], "memoirs": plan["memoirs"][:1]}, plan
        )
        assert merged["costume_ids"] == [1, 2, 3, 4, 9]
        assert len(merged["memoirs"]) == 9
        assert merged["costume_karma"] == plan["costume_karma"]


class TestForceKarma:
    """The Force list's karma is chosen for Force (force-gear): it rides on the spec to Force and to the write."""

    class _Stage:
        def pick(self, kind, **where):
            return f"{kind}-{next(iter(where.values()))}"

    def test_a_force_loadout_gives_its_spec_the_karma(self):
        lo = dict(LOADOUTS[1], force_karma={"1": 5, "2": 9, "3": 16})
        spec = baked.loadout_spec(lo, self._Stage(), None)
        assert spec.karma == {"1": 5, "2": 9, "3": 16}
        assert baked.loadout_spec(LOADOUTS[1], self._Stage(), None).karma is None

    def test_the_write_sends_it(self):
        spec = baked.loadout_spec(dict(LOADOUTS[1], force_karma={"1": 5}), self._Stage(), None)
        assert db._spec_json(spec)["karma"] == {"1": 5}
        assert "karma" not in db._spec_json(spec._replace(karma=None))
