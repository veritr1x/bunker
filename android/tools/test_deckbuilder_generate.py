#!/usr/bin/env python3
"""Deck Builder: the generator (deckbuilder/generate.py)."""

import json
import time
from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, generate, model
from deckbuilder_testlib import FIX, needs_stage, staged_save, tables

SARAFA, RION, MARIE, NY_YUDIL, SARYU, SUMMER_YURIE, PHANTASMAL_YUDIL, FESTIVE_FIO, FESTIVE_YURIE, LARS = (
    35036,
    33029,
    31032,
    32035,
    34048,
    32028,
    34040,
    31029,
    34047,
    35035,
)
POOL = [SARAFA, RION, MARIE, NY_YUDIL, SARYU, SUMMER_YURIE, PHANTASMAL_YUDIL, FESTIVE_FIO, FESTIVE_YURIE, LARS]
TOP_DEFENSE = (MARIE, SARAFA, RION)


@pytest.fixture(scope="class")
def generate_data():
    t = tables()
    ex = experts.Experts.load(t)
    lineups = [tuple(POOL[i : i + 3]) for i in range(0, len(POOL), 3)] + [TOP_DEFENSE]
    plan = equip.stage_plan([*lineups, tuple(POOL[-3:])], t, ex)
    with staged_save(plan, t) as (_, _, save):
        gen = generate.Generator(t, ex, save, save, pool=POOL, meta_size=2, runs=2)
        top_defense = equip.equip(TOP_DEFENSE, equip.Mode("best"), save, save, t, ex, deck_number=99).deck
        yield SimpleNamespace(stage=save, experts=ex, gen=gen, top_defense=top_defense)


@needs_stage
class TestGenerate:
    def criteria(self, data, **kw):
        return generate.Criteria(**dict(dict(deck_for="attack", mode=equip.Mode("best"), against=data.top_defense), **kw))

    def test_generate_ranks_by_win_rate(self, generate_data):
        data = generate_data
        page = data.gen.page(self.criteria(data), 0, 6)
        assert len(page.items) == 6
        keys = [(r.win_rate, r.margin) for r in page.items]
        assert keys == sorted(keys, reverse=True)  # equal win rates: the wider margin first
        assert all(-1 <= r.margin <= 1 for r in page.items)
        assert [r.rank for r in page.items] == list(range(1, 7))
        assert all(r.force > 0 for r in page.items)

    def test_data_pick_reason(self, generate_data):
        data = generate_data
        items = data.gen.page(self.criteria(data), 0, 30).items
        for r in items:
            below = [x for x in items if x.expert and x.rank > r.rank]
            if not r.expert and below and r.win_rate > below[0].win_rate:  # above it on margin alone: no badge
                assert r.data_pick is not None, r.lineup
                assert r.data_pick.beats == below[0].name
                assert r.data_pick.by > 0
            elif not r.expert:
                assert r.data_pick is None, r.lineup
            if r.expert:
                assert r.data_pick is None

    def test_decks_are_named_by_their_characters(self, generate_data):
        """A deck's name is its three characters, left to right; no source names ("Video …")."""
        data = generate_data
        items = data.gen.page(self.criteria(data), 0, 30).items
        assert any(r.expert for r in items)
        for r in items:
            assert r.name == " · ".join(tables().character_name(c) for c in r.lineup)
            assert "Video" not in r.name
            assert r.strategy in generate.STRATEGY_NAME

    def test_all_maxed_combines_the_pool_chosen_by_strength(self, generate_data):
        """The pool prepare chose (screen.pool_by_strength), kept to the costumes the stage holds."""
        data = generate_data
        gen = generate.Generator(tables(), data.experts, data.stage, data.stage, best_pool=[LARS, SARAFA, 31001, RION])
        assert gen.pool(equip.Mode("best")) == [LARS, SARAFA, RION]

    def test_a_required_costume_outside_the_pool_is_combined(self, generate_data):
        """The picker lists every costume: one required from outside the pool joins it for that search."""
        data = generate_data
        gen = generate.Generator(tables(), data.experts, data.stage, data.stage, pool=POOL[:5], meta_size=1, runs=1)
        outsider = POOL[8]
        assert outsider not in gen.pool(equip.Mode("best"))
        page = gen.page(self.criteria(data, include=frozenset({outsider})), 0, 6)
        assert page.items
        assert all(outsider in r.lineup for r in page.items)

    def test_filters(self, generate_data):
        data = generate_data
        c = self.criteria(
            data, elements=(None, None, "water"), must_have=frozenset({"compromise"}), exclude=frozenset({SARAFA}), min_stats={"agi": 1000}
        )
        page = data.gen.page(c, 0, 10)
        assert page.items
        for r in page.items:
            assert SARAFA not in r.lineup
            assert "compromise" in r.effects
            assert r.elements[2] == "water"
            assert all(s["agi"] >= 1000 for s in r.stats)

    def test_variants_fold(self, generate_data):
        data = generate_data
        items = data.gen.page(self.criteria(data), 0, 40).items
        sets = [frozenset(r.lineup) for r in items]
        assert len(sets) == len(set(sets))
        top = [r for r in items if frozenset(r.lineup) == frozenset(TOP_DEFENSE)]
        assert top and top[0].variants

    def test_paging_stable(self, generate_data):
        data = generate_data
        c = self.criteria(data)
        a = data.gen.page(c, 0, 6).items + data.gen.page(c, 6, 6).items
        b = data.gen.page(c, 0, 12).items
        assert [r.lineup for r in a] == [r.lineup for r in b]

    def test_to_add_skips_what_the_player_owns(self, generate_data):
        """All maxed on a player who owns the costumes: the write uses the
        owned costumes and debris, so they are not counted as added."""
        data = generate_data
        con = model.rows_to_db(json.loads((FIX / "saves" / "2d981f327817.json").read_text()))
        base = model.Save(con, 1)
        gen = generate.Generator(tables(), data.experts, base, data.stage, pool=POOL, meta_size=1, runs=1)
        r = gen.evaluate(TOP_DEFENSE, self.criteria(data))
        staged = len(r.equipped.to_add)
        owned_costumes = sum(1 for s in r.equipped.specs if base.pick("costume", costume_id=data.stage.piece_id("costume", s.costume.uuid)))
        assert owned_costumes == 3
        assert r.to_add <= staged - owned_costumes

    def check_valid_decks(self, items, base):
        costume_char = tables().idx("Costume", "CostumeId")
        for r in items:
            chars = [costume_char[c]["CharacterId"] for c in r.lineup]
            assert len(set(chars)) == len(chars), f"{r.lineup}: a character twice"
            used = {}
            for c in r.deck.characters():
                assert c.main_weapon is not None, f"{r.lineup}: a character with no main weapon"
                for kind, p in [("costume", c.costume), ("debris", c.debris)]:
                    if p:
                        assert (kind, p.uuid) not in used, f"{r.lineup}: one {kind} on two characters"
                        used[(kind, p.uuid)] = 1

    def test_decks_are_valid_in_best_mode(self, generate_data):
        data = generate_data
        self.check_valid_decks(data.gen.page(self.criteria(data), 0, 30).items, data.stage)

    def test_decks_are_valid_in_owned_mode(self, generate_data):
        data = generate_data
        base = model.Save(model.rows_to_db(json.loads((FIX / "saves" / "129f58f58f43.json").read_text())), 1)
        gen = generate.Generator(tables(), data.experts, base, data.stage, meta_size=1, runs=1)
        for allow in (0, 2):
            items = gen.page(self.criteria(data, mode=equip.Mode("owned", allow)), 0, 6).items
            assert items
            self.check_valid_decks(items, base)

    def test_owned_mode_scales_to_a_late_game_save(self, generate_data):
        data = generate_data
        base = model.Save(model.rows_to_db(json.loads((FIX / "saves" / "2d981f327817.json").read_text())), 1)
        gen = generate.Generator(tables(), data.experts, base, data.stage, meta_size=1, runs=1)
        assert len(gen.pool(equip.Mode("owned"))) <= generate.DEFAULT_POOL
        t0 = time.time()
        page = gen.page(self.criteria(data, mode=equip.Mode("owned", 2)), 0, 6)
        assert page.items
        assert time.time() - t0 < 20

    def test_min_stats_leaving_nothing_says_so(self, generate_data):
        data = generate_data
        page = data.gen.page(self.criteria(data, min_stats={"agi": 10**9}), 0, 6)
        assert (page.total, page.items, page.exhausted, page.relax) == (0, [], True, "min_stats")

    def test_generate_no_match(self, generate_data):
        data = generate_data
        c = self.criteria(data, must_have=frozenset({"compromise"}), exclude=frozenset({NY_YUDIL}), elements=("fire", "fire", "fire"))
        page = data.gen.page(c, 0, 6)
        assert (page.total, page.items, page.exhausted) == (0, [], True)
        assert page.relax in ("must_have", "exclude", "elements")
