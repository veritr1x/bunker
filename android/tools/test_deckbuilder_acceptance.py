#!/usr/bin/env python3
"""Deck Builder acceptance (design §11): agreement with the experts, the
opening check, and exact Force, on the real engine and data."""

from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, generate
from deckbuilder_testlib import needs_stage, staged_save, tables


@pytest.fixture(scope="class")
def agreement():
    t = tables()
    ex = experts.Experts.load(t)
    pool = generate.default_pool(t, ex)
    plan = equip.stage_plan([(c,) for c in pool] + [lineup.costumes for lineup in ex.lineups()], t, ex)
    with staged_save(plan, t) as (_, _, save):
        yield SimpleNamespace(experts=ex, pool=pool, stage=save)


@needs_stage
class TestAgreement:
    def test_pool_holds_non_expert_costumes(self, agreement):
        """Otherwise agreement with the experts would hold by construction."""
        non_expert = [c for c in agreement.pool if agreement.experts.weight(c) == 0]
        assert len(non_expert) >= 10

    def test_top20_agrees_with_experts(self, agreement):
        gen = generate.Generator(tables(), agreement.experts, agreement.stage, agreement.stage, meta_size=3, runs=2)
        seen = []
        offset = 0
        while len(seen) < 20:
            page = gen.page(generate.Criteria(), offset, 12)
            for r in page.items:
                for c in r.lineup:
                    if c not in seen:
                        seen.append(c)
            offset += 12
            if page.exhausted:
                break
        top = seen[:20]
        agree = sum(1 for c in top if agreement.experts.weight(c) > 0)
        assert agree >= 19, f"{agree}/20 expert picks in {top}"
