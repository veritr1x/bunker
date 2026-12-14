#!/usr/bin/env python3
"""Content's Choose names on copies of private game inputs: every summon tile has a name, none "Summons #N",
and no two the same.

The game data is prepared as an install prepares it (android_runtime.prepare_data, from the original master
and the game's text in --assets), then Choose's tiles are read in a fresh process state that has only the
prepared data: no game text bundles (an install's catalogue reads the summon titles prepare_data kept).
--summon-list is the server's summon-list.json for that game data (written beside the save as the server
starts with the calendar off). With --pods, an install's own prepared data (a desktop install's
.bunker-player/data/pods) is read instead, as it is: nothing is prepared or written there.

Install the Android Python requirements in a host Python 3.11 venv. No input is modified.
"""
from pathlib import Path
import argparse, json, shutil, sys, tempfile

if __name__ != '__main__':  # unittest discovery imports it: it needs private inputs
    import unittest
    raise unittest.SkipTest('integration script: run it directly with --summon-list and --assets and --original-master, or --pods')
root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--assets', type=Path, help='Assets directory with revisions/')
parser.add_argument('--pods', type=Path, help="An install's prepared data (masterdata/, names/), read only")
parser.add_argument('--original-master', type=Path)
parser.add_argument('--summon-list', type=Path, required=True, help="The server's summon-list.json")
args = parser.parse_args()
if not args.pods and not (args.assets and args.original_master):
    parser.error('give --assets and --original-master, or --pods')
sys.path.insert(0, str(root / 'android/app/src/main/python'))

with tempfile.TemporaryDirectory(prefix='content-names-') as work:
    work = Path(work)
    data = work / 'saves'
    data.mkdir()
    server = work / 'server'
    (server / 'assets/release').mkdir(parents=True)
    import android_runtime
    android_runtime.configure(data, server, work / 'tools', lambda *a: '{}', print)
    from web import config
    if args.pods:
        config.MASTERDATA_DIR, config.NAMES_DIR = args.pods.resolve() / 'masterdata', args.pods.resolve() / 'names'
    else:
        shutil.copyfile(args.original_master, server / 'assets/release/20240404193219.bin.e')
        (server / 'assets/revisions').symlink_to(args.assets.resolve() / 'revisions', target_is_directory=True)
        android_runtime.prepare_data()
    shutil.copyfile(args.summon_list, data / 'summon-list.json')
    # From here on only the prepared data: the game's text is not where this process looks.
    from tools import extract_names
    config.REVISIONS_DIR = work / 'no-assets'
    extract_names._BUNDLE_ENTRY_CACHE.clear()
    import android_content as content
    import android_patcher as patcher
    cfg = patcher._regional_banners(json.loads((root / 'android/app/src/main/python/patcher/config.json').read_text()))
    tiles = content.catalogue(cfg)['summons']
    unnamed = [(t['id'], t['name']) for t in tiles if t['name'].startswith('Summons #')]
    names = [t['name'] for t in tiles]
    shared = sorted({n for n in names if names.count(n) > 1})
    print(f'{len(tiles)} summon tiles; unnamed {unnamed}; shared names {shared}')
    assert tiles and not unnamed and not shared
    assert len({t["art"] for t in tiles}) == len(tiles)
    by_gacha = {int(t["ref"].rsplit("/", 1)[-1]): t for t in tiles}
    for ident, expected in ((424, "Abyssal Weapon"), (425, "Abyssal Prisoner")):
        if any(row["id"] == ident for row in content._server_list()["summons"]):
            assert expected + " Summons" in by_gacha[ident]["name"], by_gacha[ident]
            assert f"/limited_{ident}/" in by_gacha[ident]["art"]
    print('ok')
