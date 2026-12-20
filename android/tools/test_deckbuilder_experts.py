#!/usr/bin/env python3
"""Deck Builder: the expert data (deckbuilder/experts.py, data/experts.json)."""

import json
import logging
import tempfile
from pathlib import Path

import pytest
from deckbuilder import experts
from deckbuilder_testlib import needs_master, tables

SARAFA, NY_YUDIL = 35036, 32035
TOP_DEFENSE = (31032, 35036, 33029)


@needs_master
class TestExperts:
    def test_experts_load(self):
        e = experts.Experts.load(tables())
        assert e.weight(SARAFA) == 1.0
        assert "turret" in e.roles(SARAFA)
        assert "agility" in e.roles(NY_YUDIL)
        assert e.weight(10100) == 0.0  # not an expert pick
        assert len(e.lineups()) >= 20
        loaded = [lineup for lineup in e.lineups() if lineup.loadout]
        assert loaded and all(len(lineup.costumes) == 3 for lineup in loaded)

    def test_meta_pool_includes_top_defense(self):
        pool = experts.Experts.load(tables()).meta_pool()
        assert TOP_DEFENSE in [lineup.costumes for lineup in pool]
        assert sum(lineup.weight for lineup in pool) == pytest.approx(1.0, abs=5e-7)

    def test_experts_unknown_ids_skipped(self, caplog):
        data = {
            "version": 1,
            "costumes": {"35036": {"weight": 1.0, "roles": ["turret"]}, "99999999": {"weight": 1.0, "roles": ["turret"]}},
            "lineups": [
                {"name": "ok", "costumes": list(TOP_DEFENSE), "source": "t"},
                {"name": "gone", "costumes": [99999999, 35036, 33029], "source": "t"},
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "experts.json"
            path.write_text(json.dumps(data))
            with caplog.at_level(logging.WARNING, logger="deckbuilder.experts"):
                e = experts.Experts.load(tables(), path)
        assert e.weight(99999999) == 0.0
        assert [lineup.name for lineup in e.lineups()] == ["ok"]
        messages = [r.getMessage() for r in caplog.records if r.name == "deckbuilder.experts" and r.levelno >= logging.WARNING]
        assert any("99999999" in m for m in messages)
