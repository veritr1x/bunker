"""An event chapter keeps the original SortOrder in every game data Bunker builds.

The game names a chapter's story texts and Library art by its type and SortOrder: Rion's first Character Story is
quest.event.chapter.story.06.0001.0001 over ui/library/event_quest_type_06/bg00010001. A SortOrder that follows the
chapter's place in the lists gives another character's pages, or the text "unknown" with no picture. Uses the real
master data (inputs/20240404193219.bin.e, or BUNKER_TEST_MASTER); skipped without it.
"""

import os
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
    # A partial selection keeps the historical editions and separate currencies.
    android_runtime.cli(pm, ["--input", ORIGINAL, "--output", expanded, "--event-quests", "501,510", "--exchange-shops", "6008,6020,6064"])
    cal.expand_open_runs(expanded)
    return chapters(ORIGINAL), patched, expanded


def test_the_patcher_ranks_only_the_place_in_the_lists(built):
    original, patched, _ = built
    rows = chapters(patched)
    assert {key: row[SORT] for key, row in rows.items()} == {key: row[SORT] for key, row in original.items()}
    # The lists do follow the patcher's order: the Character Quests come right after the daily chapters.
    assert [rows[key][DISPLAY] for key in (901, 902, 921)] == [10, 11, 30]


def test_a_new_installation_is_still_recognised(built):
    _, patched, _ = built
    fresh = patched.read_bytes()
    assert table_digest(fresh) in BUILDER_SELECTIONS
    cal.expand_open_runs(patched)
    assert patched.read_bytes() == fresh


def test_global_open_cage_runs(built):
    original, patched, expanded = built
    if original[500][8] < 4000000000000:
        pytest.skip("Japanese master")
    fresh = chapters(patched)
    assert fresh[510][4:6] == [559, 84]
    assert fresh[510][8:10] == [1680228000000, pm.TARGET_END_MS]
    assert not any(key >= cal.COPY_STEP for key in fresh)
    for path in (patched, expanded):
        toc, blob = cal.read_master(path)
        shops = {r[0]: r for r in pm._load_decoded_table(toc, blob, "m_shop")}
        assert shops[6001][10] == chapters(path)[500][9] == pm.EXPIRED_END_MS
    links = {r[0]: r for r in pm._load_decoded_table(toc, blob, "m_event_quest_link")}
    rows = chapters(expanded)
    for chapter, poster, start, shop, medal in (
        (510, 510, 1627509600000, 6008, 25),
        (10000510, 982, 1645581600000, 6020, 46),
        (20000510, 559, 1680228000000, 6064, 149),
    ):
        row = rows[chapter]
        assert (row[4], row[8], row[9]) == (poster, start, pm.TARGET_END_MS)
        assert links[row[5]][2:] == [shop, 6, medal]
        assert shops[shop][9:11] == [start, pm.TARGET_END_MS]


@pytest.mark.parametrize("exchange", [False, True])
def test_opted_in_cage_preserves_the_exchange_switch(built, tmp_path, exchange):
    original, _, _ = built
    if original[500][8] < 4000000000000:
        pytest.skip("Japanese master")
    out = tmp_path / "chosen.bin.e"
    android_runtime.cli(pm, ["--input", ORIGINAL, "--output", out, "--event-quests", "500", "--exchange-shops", "6001" if exchange else ""])
    cal.expand_open_runs(out)
    rows = chapters(out)
    assert rows[500][8:10] == [cal.JP_CAGE_DATES[0], pm.TARGET_END_MS]
    assert all(rows[510 + n * cal.COPY_STEP][9] == pm.EXPIRED_END_MS for n in range(3))
    toc, blob = cal.read_master(out)
    shop = next(r for r in pm._load_decoded_table(toc, blob, "m_shop") if r[0] == 6001)
    assert shop[10] == (pm.TARGET_END_MS if exchange else pm.EXPIRED_END_MS)
    terms = {r[0]: r[1:] for r in pm._load_decoded_table(toc, blob, "m_consumable_item_term")}
    assert all(terms[m] == [cal.JP_CAGE_DATES[0], pm.TARGET_END_MS] for m in (5, 6, 7))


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
