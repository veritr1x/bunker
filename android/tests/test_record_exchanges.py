"""Compare the latest and custom Record selections with the archived regional runs."""

import csv
import hashlib
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import android_calendar as cal
import android_runtime
import pytest
from patcher import patch_masterdata as pm

ROOT = Path(__file__).resolve().parents[2]


def test_record_sources():
    """Check the region, dates, source art and shop against the actual live chapters."""
    archive = os.environ.get("BUNKER_TEST_MASTER_ARCHIVE")
    if not archive:
        pytest.skip("set BUNKER_TEST_MASTER_ARCHIVE to the archive's db/bin directory")
    sources = defaultdict(list)
    with (ROOT / "docs/record-exchanges.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            region, file = row["Master"].split("/")
            assert region == ("jp" if row["Selection"] == "optional" else row["Region"])
            sources[Path(archive) / ("JP" if region == "jp" else "GL") / file].append(row)
    for path, records in sources.items():
        toc, blob = cal.read_master(path)
        chapters = {r[0]: r for r in pm._load_decoded_table(toc, blob, "m_event_quest_chapter")}
        links = {r[0]: r for r in pm._load_decoded_table(toc, blob, "m_event_quest_link")}
        for row in records:
            chapter = chapters[int(row["Chapter"])]
            assert chapter[1] == 1
            assert chapter[4] == int(row["Source banner"]), row
            assert links[chapter[5]][2] == int(row["Shop"]), row
            assert chapter[8:10] == [int(datetime.fromisoformat(row[k]).timestamp() * 1000) for k in ("Start", "End")], row


@pytest.mark.parametrize("latest", [True, False])
@pytest.mark.parametrize(("region", "variable"), [("global", "BUNKER_TEST_MASTER"), ("jp", "BUNKER_TEST_JP_MASTER")])
def test_open_record_exchanges(region, variable, latest, tmp_path):
    source = os.environ.get(variable)
    if not source and region == "global":
        source = ROOT / "inputs/20240404193219.bin.e"
    if not source or not Path(source).is_file():
        pytest.skip(f"needs {variable}")
    output = tmp_path / "open.bin.e"
    args = ["--input", source, "--output", output]
    if not latest:
        # Select every Record explicitly, without the Everything preset.
        defaults = pm.BUILDER_DEFAULTS[hashlib.sha256(Path(source).read_bytes()).hexdigest()]
        for key, value in defaults.items():
            args.extend(["--" + key.replace("_", "-"), value])
    android_runtime.cli(pm, args)
    if not latest:
        cal.expand_open_runs(output)
    toc, blob = cal.read_master(output)
    schemas = cal.dump_masterdata.load_schemas()

    def read(name, *cols):
        return cal._read(toc, blob, {}, schemas, "m_" + name, *cols)

    def grouped(name, key, value):
        groups = defaultdict(list)
        for k, v in read(name, key, value):
            groups[k].append(v)
        return groups

    sequences = grouped("event_quest_sequence_group", "EventQuestSequenceGroupId", "EventQuestSequenceId")
    quests = grouped("event_quest_sequence", "EventQuestSequenceId", "QuestId")
    pickup = dict(read("quest", "QuestId", "QuestPickupRewardGroupId"))
    rewards = grouped("quest_pickup_reward_group", "QuestPickupRewardGroupId", "BattleDropRewardId")
    drops = {k: item for k, kind, item in read("battle_drop_reward", "BattleDropRewardId", "PossessionType", "PossessionId") if kind == 6}
    preview = defaultdict(set)
    for group, kind, item in read("event_quest_display_item_group", "EventQuestDisplayItemGroupId", "PossessionType", "PossessionId"):
        if kind == 6:
            preview[group].add(item)
    links = {r[0]: r[1:] for r in read("event_quest_link", "EventQuestLinkId", "DestinationDomainId", "PossessionId")}
    shops = {r[0]: r[1:] for r in read("shop", "ShopId", "ShopItemCellGroupId", "StartDatetime", "EndDatetime")}
    cells = grouped("shop_item_cell_group", "ShopItemCellGroupId", "ShopItemCellId")
    offers = grouped("shop_item_cell", "ShopItemCellId", "ShopItemId")
    prices = {k: item for k, kind, item in read("shop_item", "ShopItemId", "PriceType", "PriceId") if kind == 1}
    terms = dict(read("consumable_item", "ConsumableItemId", "ConsumableItemTermId"))
    windows = {r[0]: r[1:] for r in read("consumable_item_term", "ConsumableItemTermId", "StartDatetime", "EndDatetime")}
    chapters = {
        r["EventQuestChapterId"]: r
        for r in cal.table_rows(toc, blob, {}, schemas, "m_event_quest_chapter")
        if r["EventQuestType"] == 1 and r["EndDatetime"] == pm.TARGET_END_MS
    }
    with (ROOT / "docs/record-exchanges.csv").open(encoding="utf-8", newline="") as f:
        expected = {
            int(row["Chapter"]) + (int(row["Run"]) - 1) * cal.COPY_STEP: row
            for row in csv.DictReader(f)
            if row["Region"] == region and row["Selection"] == "default"
        }
    if latest:
        latest_by_title = {row["Record"]: row for row in sorted(expected.values(), key=lambda row: row["Start"])}
        expected = {int(row["Chapter"]): row for row in latest_by_title.values()}
        assert len(expected) == 45
    assert chapters.keys() == expected.keys()
    for key, row in expected.items():
        chapter = chapters[key]
        start = int(datetime.fromisoformat(row["Start"]).timestamp() * 1000)
        assert chapter["StartDatetime"] == start, row
        # The first Garden poster was overwritten. Its restored copy is 900.
        banner = 900 if region == "global" and key == 512 and row["Run"] == "1" else int(row["Source banner"])
        assert chapter["BannerAssetId"] == banner, row
        shop, shortcut = links[chapter["EventQuestLinkId"]]
        assert shop == int(row["Shop"]), row
        group, begin, end = shops[shop]
        assert begin <= start and end == pm.TARGET_END_MS, row
        ids = [q for s in sequences[chapter["EventQuestSequenceGroupId"]] for q in quests[s]]
        assert len(ids) == int(row["Quests"]), row
        paid = {drops[d] for q in ids for d in rewards[pickup[q]] if d in drops}
        items = [i for cell in cells[group] for i in offers[cell]]
        assert len(items) == int(row["Offers"]), row
        assert paid == {prices[i] for i in items} == set(map(int, row["Medals"].split())), row
        assert shortcut in paid and set() < preview[chapter["EventQuestDisplayItemGroupId"]] <= paid, row
        for medal in paid:
            opening, expiry = windows[terms[medal]]
            assert opening <= start and expiry >= pm.TARGET_END_MS, row
