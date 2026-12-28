"""Exercise each regional Variation from the content picker through the game tables."""

import csv
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import android_calendar as cal
import android_content as content
import android_runtime
import pytest
from patcher import patch_masterdata as pm

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("jp", [False, True])
def test_regional_variation_editions(monkeypatch, jp):
    marker = {"MomBannerId": 27 if jp else 32, "BannerAssetName": "limited_34"}
    monkeypatch.setattr(content, "_table", lambda table: [marker] if table == "MomBanner" else [])
    schedule = cal.variation_schedule(jp)
    boxes = [b for group in schedule.values() for b in group]
    assert len(schedule) == 35
    assert len({b.summon for b in boxes}) == len(boxes) == 74
    assert len({b.ticket for b in boxes}) == 68
    assert len({b.summon // 1000 for b in boxes}) == 39
    assert sum(b.levels for b in boxes) == 461
    names = {b.ticket: f"Ticket {b.ticket}" for b in boxes}
    editions = content.regional_editions()
    assert sum(bool(runs[0].summons) for runs in editions.values()) == 32
    for chapter, group in schedule.items():
        n, base = divmod(chapter, cal.COPY_STEP)
        run = content._edition_tile({"name": "Variation"}, editions[base][n], names, jp)["editions"][0]
        first = group[0]
        assert run["art"].endswith(f"/event_banner_{first.banner}.assetbundle")
        assert (run["start"], run["end"]) == (first.start, first.end)
        for box, draw in zip(group, run["summons"], strict=True):
            assert (box.start, box.end, box.banner) == (first.start, first.end, first.banner)
            assert (draw["start"], draw["end"]) == (box.opens, box.closes)
            assert (draw["id"], draw["ticket"], draw["name"]) == (box.summon, box.ticket, f"Ticket {box.ticket}")
            assert draw["art"].endswith(f"/{box.asset}/banner.assetbundle")

    for ch, banner, original, rerun in (
        (300, 329, [1007], [6055, 6056, 6057]),
        (301, 331, [6001], [6061, 6062, 6063]),
        (317, 324, [6029, 6030, 6031] * 2, [6042, 6043, 6044]),
    ):
        a, b = schedule[ch], schedule[ch + cal.COPY_STEP]
        assert (a[0].banner, b[0].banner) == (ch, banner)
        assert [t.ticket for t in a] == original
        assert [t.ticket for t in b] == rerun
        assert a[0].closes < b[0].start
    assert schedule[317][0].asset == schedule[317 + cal.COPY_STEP][0].asset == "event_317_01"
    for box in boxes:
        delay = {319: 7, 334: 7, 335: 14, 338: 14}.get(box.summon // 1000, 0)
        assert box.opens == box.start + delay * cal.DAY
        assert box.closes - box.end == (44 if jp and box.chapter == 312 else 48) * 3600000
    expected = (
        {302: "2021-06-03T10:59:59+09:00", 309: "2022-01-24T10:59:59+09:00", 312: "2022-04-22T06:59:59+09:00"}
        if jp
        else {302: "2021-09-07T17:59:59-08:00", 306: "2022-01-04T17:59:59-08:00"}
    )
    for key, date in expected.items():
        assert schedule[key][0].closes == int(datetime.fromisoformat(date).timestamp() * 1000)


@pytest.mark.parametrize("jp", [False, True])
@pytest.mark.parametrize("mode", ["open", "custom", "calendar", "shift"])
def test_variation_master(jp, mode, tmp_path):
    variable = "BUNKER_TEST_JP_MASTER" if jp else "BUNKER_TEST_MASTER"
    source = os.environ.get(variable) or (None if jp else ROOT / "inputs/20240404193219.bin.e")
    if not source or not Path(source).is_file():
        pytest.skip(f"needs {variable}")
    output = tmp_path / "variation.bin.e"
    offset = 280 * cal.WEEK if mode == "shift" else 0
    extended = mode in ("open", "custom")
    if extended:
        args = ["--event-quests", "300-340"] if mode == "custom" else []
        android_runtime.cli(pm, ["--input", source, "--output", output, *args])
        if mode == "custom":
            cal.expand_open_runs(output)
    else:
        cal.build_master(Path(source), output, offset, timeline=cal.JAPAN if jp else cal.GLOBAL)
    toc, blob = cal.read_master(output)
    schemas = cal.dump_masterdata.load_schemas()

    def read(table, *cols):
        return cal._read(toc, blob, {}, schemas, table, *cols)

    schedule = cal.variation_schedule(jp)
    if mode == "open":
        schedule = {ch % cal.COPY_STEP: schedule[ch] for ch in sorted(schedule)}
        assert len(schedule) == 32
        assert sum(map(len, schedule.values())) == 66
    chapters = {
        r["EventQuestChapterId"]: r for r in cal.table_rows(toc, blob, {}, schemas, "m_event_quest_chapter") if r["EventQuestType"] == 2
    }
    assert chapters.keys() == schedule.keys()
    drops = cal.chapter_items(read)
    links = {r[0]: r[1:] for r in read("m_event_quest_link", "EventQuestLinkId", "DestinationDomainId", "PossessionId")}
    shown = defaultdict(set)
    for group, kind, item in read("m_event_quest_display_item_group", "EventQuestDisplayItemGroupId", "PossessionType", "PossessionId"):
        if kind == cal.CONSUMABLE_ITEM:
            shown[group].add(item)
    terms = dict(read("m_consumable_item", "ConsumableItemId", "ConsumableItemTermId"))
    windows = {r[0]: r[1:] for r in read("m_consumable_item_term", "ConsumableItemTermId", "StartDatetime", "EndDatetime")}
    routes = defaultdict(set)
    for kind, level, rel, start, end in read(
        "m_possession_acquisition_route", "AcquisitionRouteType", "RouteId", "RelationValue", "StartDatetime", "EndDatetime"
    ):
        if kind == 3 and 300000 <= level < 341000 and rel.startswith("2/event_"):
            routes[level].add((rel.split("/")[1], start, end))
    assert len(routes) == (417 if mode == "open" else 461)
    for chapter, group in schedule.items():
        row, first = chapters[chapter], group[0]
        start = first.start + offset
        end = pm.TARGET_END_MS if extended else first.end + offset
        assert (row["BannerAssetId"], row["StartDatetime"], row["EndDatetime"]) == (first.banner, start, end), chapter
        assert drops[chapter] == {b.ticket for b in group}, chapter
        assert links[row["EventQuestLinkId"]] == (first.summon, first.ticket), chapter
        assert shown[row["EventQuestDisplayItemGroupId"]] == {first.ticket}, chapter
        for box in group:
            closes = pm.TARGET_END_MS if extended else box.closes + offset
            assert windows[terms[box.ticket]] == (start, closes), box
            for level, art in level_art(box):
                assert routes[level] == {(art, box.opens + offset, closes)}, box


def level_art(box):
    """Aurora's original levels use event_300 to event_306. Later sets have a separate suffix."""
    prefix, number = box.asset.rsplit("_", 1)
    for i in range(box.levels):
        yield box.summon + i, f"{prefix}_{int(number) + i:02d}"


@pytest.mark.parametrize("jp", [False, True])
def test_variation_sources(jp):
    """Compare the schedule with the individual masters distributed while the quests were live."""
    archive = os.environ.get("BUNKER_TEST_MASTER_ARCHIVE")
    if not archive:
        pytest.skip("set BUNKER_TEST_MASTER_ARCHIVE to the archive's db/bin directory")
    region = "jp" if jp else "global"
    folder = Path(archive) / ("JP" if jp else "GL")
    with (ROOT / "app/variation_schedule.csv").open(encoding="utf-8", newline="") as f:
        files = {int(r["Summon"]): folder / r["Master"] for r in csv.DictReader(f) if r["Region"] == region}
    for key, boxes in cal.variation_schedule(jp).items():
        first = boxes[0]
        chapter = key % cal.COPY_STEP
        assert all(files[b.summon] == files[first.summon] for b in boxes)
        toc, blob = cal.read_master(files[first.summon])

        def rows(name, toc=toc, blob=blob):
            return pm._load_decoded_table(toc, blob, "m_" + name)

        quest = next(r for r in rows("event_quest_chapter") if r[0] == chapter)
        assert (quest[4], *quest[8:10]) == (first.banner, first.start, first.end), key
        link = next(r for r in rows("event_quest_link") if r[0] == quest[5])
        assert link[2] == first.summon
        # The historical shortcut field is stale for four chapters. Check the
        # preview and actual drops independently of that shortcut.
        preview = {r[3] for r in rows("event_quest_display_item_group") if r[0] == quest[6] and r[2] == cal.CONSUMABLE_ITEM}
        assert preview == {first.ticket}, key
        sequences = {r[2] for r in rows("event_quest_sequence_group") if r[0] == quest[7]}
        quests = {r[2] for r in rows("event_quest_sequence") if r[0] in sequences}
        pickups = {r[8] for r in rows("quest") if r[0] in quests}
        rewards = {r[2] for r in rows("quest_pickup_reward_group") if r[0] in pickups}
        drops = {r[2] for r in rows("battle_drop_reward") if r[0] in rewards and r[1] == cal.CONSUMABLE_ITEM}
        assert drops == {b.ticket for b in boxes}, key
        terms = {r[0]: r[4] for r in rows("consumable_item") if r[0] in drops}
        windows = {r[0]: tuple(r[1:3]) for r in rows("consumable_item_term")} if "m_consumable_item_term" in toc else {}
        routes = defaultdict(set)
        for _, _, _, kind, level, relation, start, end, *_ in rows("possession_acquisition_route"):
            if kind == 3 and relation.startswith(b"2/event_"):
                routes[level].add((relation.split(b"/")[1].decode(), start, end))
        for box in boxes:
            if not (jp and chapter in (300, 301)):
                assert windows[terms[box.ticket]] == (first.start, box.closes), box
            for level, art in level_art(box):
                # Some GL routes carried JP dates. JP 302 was extended only
                # in the quest and ticket tables. See docs/variation-mapping.md.
                if (jp and chapter == 302) or (not jp and chapter in (304, 305, 306, 308)):
                    assert {r[0] for r in routes[level]} == {art}, box
                else:
                    assert routes[level] == {(art, box.opens, box.closes)}, box
