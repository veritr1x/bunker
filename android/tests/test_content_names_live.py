"""Verify Content labels and selectable IDs across all four families on copies of private game inputs.

The game data is prepared as an install prepares it (android_runtime.prepare_data, from the original master
and the game's text in --assets), then Choose's tiles are read in a fresh process state that has only the
prepared data: no game text bundles (an install's catalogue reads the summon titles prepare_data kept).
--summon-list is the server's summon-list.json for that game data (written beside the save as the server
starts with the calendar off). With --pods, an install's own prepared data (a desktop install's
.bunker-player/data/pods) is read instead, as it is: nothing is prepared or written there.

Run with the uv environment (`uv sync --locked`). No input is modified.
"""

import argparse
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import pytest

if __name__ != "__main__":  # test discovery imports it: it needs private inputs
    pytest.skip(
        "integration script: run it directly with --summon-list and --assets and --original-master, or --pods", allow_module_level=True
    )
ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--assets", type=Path, help="Assets directory with revisions/")
parser.add_argument("--pods", type=Path, help="An install's prepared data (masterdata/, names/), read only")
parser.add_argument("--original-master", type=Path)
parser.add_argument("--summon-list", type=Path, required=True, help="The server's summon-list.json")
args = parser.parse_args()
if not args.pods and not (args.assets and args.original_master):
    parser.error("give --assets and --original-master, or --pods")
sys.path.insert(0, str(ROOT / "app"))


def summon_id(tile):
    return tile.get("destination") or int(tile["ref"].rsplit("/", 1)[-1])


with tempfile.TemporaryDirectory(prefix="content-names-") as work_dir:
    work = Path(work_dir)
    data = work / "saves"
    data.mkdir()
    server = work / "server"
    (server / "assets/release").mkdir(parents=True)
    # Imports stay local: this direct-run script configures sys.path, runtime dirs and prepared data before app modules load.
    import android_runtime

    android_runtime.configure(data, server, work / "tools", lambda *a: "{}", print)
    from lunar_base.web import config

    if args.pods:
        config.MASTERDATA_DIR, config.NAMES_DIR = args.pods.resolve() / "masterdata", args.pods.resolve() / "names"
        original = args.pods / "patcher/origin.bin.e"
    else:
        original = args.original_master
        shutil.copyfile(args.original_master, server / "assets/release/20240404193219.bin.e")
        config.REVISIONS_DIR = args.assets.resolve() / "revisions"
        android_runtime.prepare_data()
    if original.is_file():
        (config.DATA_DIR / "patcher").mkdir(exist_ok=True)
        shutil.copyfile(original, config.DATA_DIR / "patcher/origin.bin.e")
    shutil.copyfile(args.summon_list, data / "summon-list.json")
    # From here on only the prepared data: the game's text is not where this process looks.
    from tools import extract_names

    config.REVISIONS_DIR = work / "no-assets"
    extract_names._BUNDLE_ENTRY_CACHE.clear()
    import android_content as content
    import android_patcher as patcher

    cfg = patcher.get_config()
    catalogue = content.catalogue(cfg, browse=True)
    defaults = content.counts(content.everything(), cfg)
    for family, entries in catalogue.items():
        assert entries and len({r["id"] for r in entries}) == len(entries), family
        assert len({r["name"] for r in entries}) == len(entries), family
        missing = [r for r in entries if not r.get("start")]
        assert all(r.get("dateLabel") or r.get("runLabel") for r in entries if r.get("start")), family
        print(f"{family}: {len(entries)} unique labels, {len(missing)} undated")
        if original.is_file():
            # Recompute the expected defaults independently from the complete
            # dated titles. A separate volume or simultaneous quest is a one-off.
            groups = defaultdict(list)
            for r in entries:
                if r.get("runLabel", "").startswith("Run "):
                    groups[r["name"].removesuffix(" · " + r["runLabel"])].append(r)
            earlier = {row["id"] for group in groups.values() for row in sorted(group, key=lambda r: r["start"])[:-1]}
            assert earlier == {r["id"] for r in entries if r.get("earlier")}, family
            optional = {r["id"] for r in entries if r.get("japanese") or r.get("jpOnly") or r.get("jpBonus")}
            assert defaults[family] == (len(entries) - len(earlier | optional), len(entries)), family
            # The three New Year's Grab Bags have a cutoff but no opening date.
            assert all(family == "summons" and summon_id(r) in {9100125, 9100126, 9100127} for r in missing), missing
    tiles = catalogue["summons"]
    unnamed = [(t["id"], t["name"]) for t in tiles if t["name"].startswith("Summons #")]
    names = [t["name"] for t in tiles]
    shared = sorted({n for n in names if names.count(n) > 1})
    print(f"{len(tiles)} summon tiles; unnamed {unnamed}; shared names {shared}")
    assert tiles and not unnamed and not shared
    by_gacha = {summon_id(t): t for t in tiles}
    assert len(by_gacha) == len(tiles)
    # The three verified rerun groups share art, but have distinct dates and IDs.
    by_art = defaultdict(list)
    for gacha, tile in by_gacha.items():
        by_art[tile["art"]].append(gacha)
    for ids in by_art.values():
        if len(ids) > 1:
            assert set(ids) in ({410, 433}, {506, 9505061, 9505062}, {507, 9505071, 9505072}), ids
            assert len({by_gacha[g]["runLabel"] for g in ids}) == len(ids)
    for ident, expected in ((424, "Abyssal Weapon"), (425, "Abyssal Prisoner")):
        if any(row["id"] == ident for row in content._server_list()["summons"]):
            assert expected + " Summons" in by_gacha[ident]["name"], by_gacha[ident]
            assert f"/limited_{ident}/" in by_gacha[ident]["art"]
    print("ok")
