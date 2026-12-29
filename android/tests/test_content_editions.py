"""Run-specific Content choices and both Archive timelines against the regional masters."""

import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import android_calendar as cal
import android_content as content
import android_patcher as patcher
import pytest
from archive import almanac, editions
from archive.schedule import Schedule, Stored
from lunar_base.web import config
from patcher import patch_masterdata as pm


@pytest.mark.parametrize("region", ["global", "jp"])
@pytest.mark.parametrize("mode", ["first", "repeat", "mixed", "latest", "everything"])
def test_content_runs_and_history(region, mode, tmp_path, monkeypatch):
    variable = "BUNKER_TEST_MASTER" if region == "global" else "BUNKER_TEST_JP_MASTER"
    source = os.environ.get(variable)
    if not source or not Path(source).is_file():
        pytest.skip(f"needs {variable}")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(config, "GAME_DB_PATH", tmp_path / "game.db")
    monkeypatch.setattr(config, "NAMES_DIR", tmp_path, raising=False)
    monkeypatch.setattr(config, "MASTERDATA_DIR", tmp_path)
    shutil.copyfile(source, patcher.folder() / "origin.bin.e")
    schemas = cal.dump_masterdata.load_schemas()
    toc, blob = cal.read_master(Path(source))
    tables = {table: cal.table_rows(toc, blob, {}, schemas, table) for table in ("m_mom_banner", "m_event_quest_chapter", "m_shop")}
    lookup = {schemas[table][0][7:]: rows for table, rows in tables.items()}
    monkeypatch.setattr(content, "_table", lambda name: lookup.get(name, []))
    cfg = patcher.get_config()
    regional = editions.catalogue(region)
    runs = [r for group in regional.values() for r in group]
    catalogue = content.catalogue(cfg, browse=True)
    rebuilt = {518, 529, 533}
    rebuilt_runs = [run for run in runs if run.banner in rebuilt]
    assert sorted(r.banner for r in rebuilt_runs) == ([518, 518, 529, 533] if region == "jp" else [])
    default = content.counts(content.everything(), cfg)
    assert default["record"] == (45, 83 if region == "global" else 89)
    assert default["variation"] == (32, 35)
    assert default["bonus"] == (36 if region == "global" else 47, 61)
    earlier_chapters = {512, 522, 542, 549, 556, 572, 573}
    if region == "jp":
        earlier_chapters.add(500)
    for family in ("record", "variation"):
        cards = {r["id"]: r for r in catalogue[family]}
        assert len(cards) == len(catalogue[family])
        assert cards.keys() == {r.key for r in runs if bool(r.shop) == (family == "record")}
        for run in runs:
            if run.key not in cards:
                continue
            card = cards[run.key]
            assert bool(card.get("runLabel")) == (run.display_number is not None)
            assert bool(card.get("dateLabel")) == (run.display_number is None)
            assert card["start"] == run.start
            assert card["ref"] == f"/schedule/event/{run.key}"
            assert bool(card.get("earlier")) == (run.number < run.total or run.chapter in earlier_chapters)
            (detail,) = card["editions"]
            if run.banner in rebuilt:
                assert card["art"] == detail["art"] == f"ui/quest/ja/banner/event_banner_{run.banner}.assetbundle"
                assert cal.calendar_art(card["art"]).path.name == f"event_banner_{run.banner}.png"
            if run.shop:
                assert detail["shop"] == run.shop
            else:
                assert [(b["id"], b["ticket"]) for b in detail["summons"]] == [box[:2] for box in run.summons]

    def include(run):
        if mode == "first":
            return run.number == 1 and run.total > 1
        if mode == "repeat":
            return run.number > 1
        if mode == "latest":
            return run.key in (501, 508, 510, 300, 317)
        if mode == "mixed":
            return run.key in (1000510, 510, 2000502, 1000317, 317, 1000300, 301, 500)
        return run.number == run.total and not run.optional and run.chapter not in earlier_chapters

    expected = [r for r in runs if include(r)]
    choices = content.everything() if mode == "everything" else content.story_only()
    if mode != "everything":
        for family in ("record", "variation"):
            ids = sorted(r.key for r in expected if bool(r.shop) == (family == "record"))
            choices[family] = {"mode": "choose", "ids": ids}
    dest = tmp_path / "patched.bin.e"
    monkeypatch.setattr(patcher, "activate", lambda path, *_: shutil.copyfile(path, dest))
    assert patcher.apply_choices(choices, cfg) == choices
    toc, blob = cal.read_master(dest)

    def read(name):
        return pm._load_decoded_table(toc, blob, "m_" + name)

    chapters = [r for r in read("event_quest_chapter") if r[1] in (1, 2) and r[9] == pm.TARGET_END_MS]
    links = {r[0]: r for r in read("event_quest_link")}
    assert sorted((r[0] % cal.COPY_STEP, r[4], r[8], links[r[5]][2]) for r in chapters) == sorted(
        (r.chapter, r.banner, r.start, r.shop or r.summons[0][0]) for r in expected
    )
    shops = {r[0] for r in read("shop") if r[10] == pm.TARGET_END_MS}
    wanted = {r.shop for r in expected if r.shop}
    assert wanted <= shops
    if mode != "everything":
        assert shops & {r.shop for r in runs if r.shop} == wanted
    routes = {
        r[4] // 1000 for r in read("possession_acquisition_route") if r[3] == 3 and 300000 <= r[4] < 341000 and r[7] == pm.TARGET_END_MS
    }
    assert routes == {box[0] // 1000 for r in expected for box in r.summons}

    # Archive history must be independent of the visible subset and of synthetic Calendar copies.
    for table in ("m_event_quest_chapter", "m_event_quest_sequence_group", "m_event_quest_sequence"):
        tables[table] = cal.table_rows(toc, blob, {}, schemas, table)

    def master(name):
        return tables.get(name, [])

    schedule = Schedule(master, lambda prefix: {}, lambda path: True)
    schedule.summons = schedule.shops = schedule.other = list
    plan = Stored({"summons": [], "events": schedule.events(), "shops": [], "other": [], "timeline": schedule.timeline()})
    archive = SimpleNamespace(master=master, schedule=lambda tab: plan)
    events = almanac.cards(plan.listing("events"), "events", SimpleNamespace(launch=schedule.launch))
    visual = almanac.timeline(plan.timeline(), {"events": events}, archive)
    history = [r for r in runs if not r.optional]
    assert len(history) == (117 if region == "global" else 124)
    if region == "global":
        assert plan.find("events", 500)["optional"]
        assert all(r["href"] != "/schedule/event/500" for r in visual)
    for run in history:
        key = run.key
        item = plan.find("events", key)
        assert item["number"] == run.display_number
        assert (item["when"]["start"], item["when"]["end"]) == (run.start, run.end)
        assert item["shop"] == run.shop
        assert [(b["id"], b["ticket"]) for b in item["boxes"]] == [box[:2] for box in run.summons]
        (tile,) = [r for r in visual if r["href"] == f"/schedule/event/{key}"]
        assert tile["art"].endswith(f"event_banner_{run.banner:03d}.assetbundle")
        assert tile["spans"] and (tile["start"], tile["end"]) == (max(run.start, schedule.launch), run.end)

    if rebuilt_runs and mode == "everything":
        # A real mixed-language dump includes the first runs but lacks these JP reruns.
        missing = tuple(f"_{n}.assetbundle" for n in rebuilt)
        schedule = Schedule(master, lambda prefix: {}, lambda path: not path.endswith(missing))
        schedule.summons = schedule.shops = schedule.other = list
        plan = Stored({"summons": [], "events": schedule.events(), "shops": [], "other": [], "timeline": schedule.timeline()})
        cards = almanac.cards(plan.listing("events"), "events", SimpleNamespace(launch=schedule.launch))
        timeline = almanac.timeline(plan.timeline(), {"events": cards}, archive)
        rows = {item["link"]: item for group in plan.timeline() for item in group["items"]}
        for run in rebuilt_runs:
            png = f"event_banner_{run.banner}.png"
            assert plan.find("events", run.key)["art"] == png
            assert rows[f"/schedule?tab=events#event-{run.key}"]["art"] == png
            assert [r["art"] for r in timeline if r["href"] == f"/schedule/event/{run.key}"] == [png]
