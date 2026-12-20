#!/usr/bin/env python3
"""Deck Builder → Arena computer players: the deck table and the player's
score (deckbuilder/ladder.py)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, ladder, model, sim
from deckbuilder_testlib import FIX, needs_stage, staged_save, tables

POOL = [35036, 33029, 31032, 32035, 34048, 32028, 34040, 31029, 34047, 35035]
SNAP = "2d981f327817"  # owns PvP deck 2/1 (197235)


@pytest.fixture(scope="class")
def ladder_data():
    t = tables()
    ex = experts.Experts.load(t)
    lineups = [(c,) for c in POOL] + [lineup.costumes for lineup in ex.lineups()]
    plan = equip.stage_plan(lineups, t, ex)
    with staged_save(plan, t) as (d, _, save):
        root = Path(d.name)
        out = root / "bunker_arena_decks.json"
        ladder.export_table(t, ex, save, out, size=16, pool=POOL, master_sha="abc", meta_size=2, runs=2)
        table = json.loads(out.read_text())
        yield SimpleNamespace(stage=save, experts=ex, root=root, out=out, table=table)


@needs_stage
class TestLadder:
    def test_export_sorted_by_quality(self, ladder_data):
        data = ladder_data
        decks = data.table["decks"]
        assert len(decks) == 16
        q = [d["quality"] for d in decks]
        assert q == sorted(q, reverse=True)
        for d in decks:
            assert len(d["characters"]) == 3
            for c in d["characters"]:
                assert c["costume"] and c["main_weapon"] and len(c["parts"]) == 3 and c["companion"]
                assert all(p["id"] and p["main"] and len(p["subs"]) == 4 for p in c["parts"])
            assert d["power"] > 0
        assert data.table["master_sha256"] == "abc"

    def test_export_covers_low_to_high(self, ladder_data):
        data = ladder_data
        q = [d["quality"] for d in data.table["decks"]]
        assert max(q) - min(q) > 0.3
        curve = data.table["power_to_quality"]
        assert len(curve) >= 2
        assert [p for p, _ in curve] == sorted(p for p, _ in curve)
        assert [x for _, x in curve] == sorted(x for _, x in curve)

    def test_score_player_matches_sim(self, ladder_data):
        data = ladder_data
        base = model.Save(model.rows_to_db(json.loads((FIX / "saves" / f"{SNAP}.json").read_text())), 1)
        score = ladder.score_player(base, tables(), data.experts, data.stage, meta_size=2, runs=2)
        assert score.power == 197235
        meta = ladder.meta_decks(tables(), data.experts, data.stage, 2)
        deck = model.Deck(base, 2, 1)
        want = round(sum(w * sim.win_rate(deck, d, tables(), runs=2) for d, w in meta), 4)
        assert score.attack == want

    def test_master_change_triggers_rewrite(self, ladder_data):
        data = ladder_data
        assert not ladder.needs_export(data.out, "abc")
        assert ladder.needs_export(data.out, "other")
        assert ladder.needs_export(data.root / "missing.json", "abc")

    def test_write_player_score(self, ladder_data):
        path = ladder_data.root / "bunker_arena_players.json"
        ladder.write_player_score(path, 1, ladder.PlayerScore(0.4, 0.6, 200000))
        ladder.write_player_score(path, 2, ladder.PlayerScore(0.1, 0.2, 5000))
        data = json.loads(path.read_text())
        assert data["1"] == {"attack": 0.4, "defense": 0.6, "power": 200000}
        assert data["2"]["power"] == 5000
