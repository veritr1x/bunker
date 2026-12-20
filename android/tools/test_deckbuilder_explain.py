#!/usr/bin/env python3
"""Deck Builder: explanations (deckbuilder/explain.py)."""

import re
from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, explain, generate
from deckbuilder_testlib import needs_stage, staged_save, tables

POOL = [35036, 33029, 31032, 32035, 34048, 32028, 34040, 31029, 34047, 35035]
TOP_DEFENSE = (31032, 35036, 33029)


@pytest.fixture(scope="class")
def explain_data():
    t = tables()
    ex = experts.Experts.load(t)
    lineups = [tuple(POOL[i : i + 3]) for i in range(0, 9, 3)] + [TOP_DEFENSE, tuple(POOL[-3:])]
    plan = equip.stage_plan(lineups, t, ex, extra_sets=[7])
    with staged_save(plan, t) as (_, _, save):
        gen = generate.Generator(t, ex, save, save, pool=POOL, meta_size=2, runs=2)
        against = equip.equip(TOP_DEFENSE, equip.Mode("best"), save, save, t, ex, deck_number=99).deck
        results = gen.page(generate.Criteria(against=against), 0, 50).items
        yield SimpleNamespace(stage=save, experts=ex, against=against, results=results)


@needs_stage
class TestExplain:
    def texts(self, e):
        return [e.title, e.why_short, e.why_long, *e.per_character, *e.per_piece.values(), *e.overrides]

    def test_no_banned_claims(self, explain_data):
        data = explain_data
        assert len(data.results) >= 50
        for r in data.results:
            for text in self.texts(explain.explain(r, data.against, tables())):
                for pattern in explain.BANNED_CLAIMS:
                    assert pattern.search(text) is None, f"{r.lineup}: {text!r}"

    @pytest.mark.parametrize(
        "wrong",
        (
            "Compromise removes her Dauntless.",
            "This blocks her first Dauntless.",
            "Compromise cancels Dauntless",
            "Crush can't be cleansed.",
        ),
    )
    def test_banned_claims_catch_known_wrong_text(self, wrong):
        assert any(p.search(wrong) for p in explain.BANNED_CLAIMS), wrong

    def test_short_reason_fits(self, explain_data):
        data = explain_data
        for r in data.results:
            e = explain.explain(r, data.against, tables())
            assert len(e.why_short) <= 110, e.why_short
            assert e.why_short
            assert len(e.per_character) == 3

    def test_override_text_has_evidence(self, explain_data):
        data = explain_data
        r = data.results[0]
        ov = equip.Override(
            34040,
            "memoirs",
            7,
            17,
            "The expert loadout uses memoir set 7. Its 3-piece bonus also lowers the wearer's DEF −30%.",
            {"win_rate": {"expert": 0.41, "data": 0.57}, "drawbacks": ["DEF −30%"]},
        )
        r.equipped.overrides = [ov]
        try:
            e = explain.explain(r, data.against, tables())
            [text] = e.overrides
            assert "DEF −30%" in text
            assert "57%" in text
            assert "41%" in text
        finally:
            r.equipped.overrides = []

    def test_per_character_lines(self, explain_data):
        data = explain_data
        r = next(x for x in data.results if x.lineup == TOP_DEFENSE)
        e = explain.explain(r, data.against, tables(), data.experts)
        sarafa = e.per_character[1]
        assert "expert pick" in sarafa
        assert "Dauntless" in sarafa
        assert "Revive" not in sarafa  # Marie's, not Sarafa's

    def test_long_reason_matches_the_simulation(self, explain_data):
        r = explain_data.results[0]
        e = explain.explain(r, explain_data.against, tables())
        assert re.search(r"(wins|loses) in \d+ s|time", e.why_long)
