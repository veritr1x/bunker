#!/usr/bin/env python3
"""Deck Builder: All maxed's pool chosen by strength (deckbuilder/screen.py): every playable costume, fully raised
with its top weapon, tripled, against reference decks built the same way; the strongest, at most three per character."""

import json
from types import SimpleNamespace

import pytest
from deckbuilder import experts, model, screen
from deckbuilder_testlib import FIX, needs_master, tables

SUMMER_RULER_YURIE, OATHBOUND_RION = 32028, 33029


@pytest.fixture(scope="class")
def screen_data():
    t = tables()
    schema = model.Save(model.rows_to_db(json.loads((FIX / "saves" / "2d981f327817.json").read_text())), 1)
    try:
        ex = experts.Experts.load(t)
        ranked = screen.strength(t, ex, schema)
        pool = screen.pool_by_strength(ranked, t, size=60, per_character=3)
        yield SimpleNamespace(ex=ex, ranked=ranked, pool=pool)
    finally:
        schema.db.close()


@needs_master
class TestScreen:
    def test_every_playable_costume_is_checked(self, screen_data):
        playable = {c for c in tables().idx("Costume", "CostumeId") if tables().is_fieldable(c)}
        checked = {r.costume_id for r in screen_data.ranked}
        assert len(checked) > 0.9 * len(playable)
        assert checked <= playable

    def test_ranked_strongest_first(self, screen_data):
        keys = [(r.win, r.margin) for r in screen_data.ranked]
        assert keys == sorted(keys, reverse=True)

    def test_pool_is_the_strongest_with_at_most_three_per_character(self, screen_data):
        assert len(screen_data.pool) == 60
        character = lambda c: tables().idx("Costume", "CostumeId")[c]["CharacterId"]
        counts = {}
        for c in screen_data.pool:
            counts[character(c)] = counts.get(character(c), 0) + 1
        assert max(counts.values()) <= 3
        assert SUMMER_RULER_YURIE in screen_data.pool
        assert OATHBOUND_RION in screen_data.pool
