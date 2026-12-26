"""An event chapter keeps the original SortOrder in every game data Bunker builds.

The game names a chapter's story texts and Library art by its type and SortOrder: Rion's first Character Story is
quest.event.chapter.story.06.0001.0001 over ui/library/event_quest_type_06/bg00010001. A SortOrder that follows the
chapter's place in the lists gives another character's pages, or the text "unknown" with no picture. Uses the real
master data (inputs/20240404193219.bin.e, or BUNKER_TEST_MASTER); skipped without it.
"""

import os
import shutil
from pathlib import Path

import android_calendar as cal
import android_runtime
import pytest
from patcher import patch_masterdata as pm
from patcher.master_digest import BUILDER_SELECTIONS, table_digest

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = Path(os.environ.get("BUNKER_TEST_MASTER") or ROOT / "inputs/20240404193219.bin.e")
TABLE = "m_event_quest_chapter"
SORT, DISPLAY = 2, 10  # EntityMEventQuestChapter: SortOrder, DisplaySortOrder


def chapters(path):
    toc, blob = cal.read_master(path)
    return {row[0]: row for row in pm._load_decoded_table(toc, blob, TABLE)}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not ORIGINAL.is_file():
        pytest.skip("needs inputs/20240404193219.bin.e")
    folder = tmp_path_factory.mktemp("story-order")
    patched = folder / "patched.bin.e"
    android_runtime.cli(pm, ["--input", ORIGINAL, "--output", patched])  # the verified default, as a new install has it
    expanded = folder / "expanded.bin.e"
    shutil.copyfile(patched, expanded)
    cal.expand_open_runs(expanded)  # what Pod Programs and an update build
    return chapters(ORIGINAL), patched, expanded


def test_the_patcher_ranks_only_the_place_in_the_lists(built):
    original, patched, _ = built
    rows = chapters(patched)
    assert {key: row[SORT] for key, row in rows.items()} == {key: row[SORT] for key, row in original.items()}
    # The lists do follow the patcher's order: the Character Quests come right after the daily chapters.
    assert [rows[key][DISPLAY] for key in (901, 902, 921)] == [10, 11, 30]


def test_a_new_installation_is_still_recognised(built):
    _, patched, _ = built
    assert table_digest(patched.read_bytes()) in BUILDER_SELECTIONS


def test_an_edition_keeps_its_chapters_story(built):
    original, _, expanded = built
    rows = chapters(expanded)
    copies = [key for key in rows if key >= cal.COPY_STEP]
    assert copies  # the earlier runs of a Record or Variation
    assert all(row[SORT] == original[key % cal.COPY_STEP][SORT] for key, row in rows.items())
    # Rion's Character Story is the first of its type, Saryu's the thirteenth: both have pages.
    assert (rows[901][SORT], rows[913][SORT]) == (1, 13)
    # Editions still sit together, the latest first.
    assert rows[10000501][DISPLAY] + 1 == rows[501][DISPLAY]
