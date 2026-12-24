#!/usr/bin/env python3
"""check_run_quests.py on the real game data: every earlier event run plays its own quest copies, with their
scenes, its unlocks and drops, and medals its exchange takes. Needs the original master data
(inputs/20240404193219.bin.e, or BUNKER_TEST_MASTER); skipped without it."""

import os
from pathlib import Path

import android_calendar as cal
import check_run_quests as check
import pytest
from tools import dump_masterdata

ROOT = Path(__file__).resolve().parents[1]
MASTER = Path(os.environ.get("BUNKER_TEST_MASTER", ROOT / "inputs/20240404193219.bin.e"))


@pytest.mark.skipif(not MASTER.is_file(), reason="needs the original master data")
class TestRealRuns:
    def test_every_earlier_run_is_mapped_and_linked(self, tmp_path):
        schemas = dump_masterdata.load_schemas()
        built = tmp_path / "calendar.bin.e"
        cal.build_master(MASTER, built, 0)
        toc, blob = cal.read_master(built)
        names = check.TABLES + cal.COPY_SCENE_TABLES
        rows = {n: cal.table_rows(toc, blob, {}, schemas, n) for n in names if n in toc}
        problems, summary = check.check(rows, cal.event_run_data(), cal)
        assert problems == []
        assert summary["earlier runs"] == 33
        assert summary["medal runs"] >= 82
        assert summary["weapon tiers"] >= 176420
        assert summary["quest copies"] > 1000
