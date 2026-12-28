#!/usr/bin/env python3
"""Fetches the notice pack that builds put in the game's Notices screen.

The pack (the official notices recovered from archives, with their images) is
not kept in this repository. notices.lock.json pins the published file by
address, size and SHA-256; this downloads it to inputs/bunker-notices-pinned.zip
and writes inputs/bunker-notices.zip from it, where scripts/build.py, the web
builder and releases pick it up. That copy syncs summon prices and the three
Grab Bag article titles with the catalogue, and includes the reconstructed
Japanese Record posters from the Archive.

  notices.py            fetch the pinned pack (kept if the copy already matches) and sync it
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
import urllib.error
import urllib.request
sys.path.insert(0, str(Path(__file__).resolve().parent / "notice_tools"))
import sync_notice_prices  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "notices.lock.json"
OUTPUT = ROOT / "inputs/bunker-notices.zip"
PINNED = ROOT / "inputs/bunker-notices-pinned.zip"
RULES = ROOT / "overlays/server/internal/masterdata/summon_rules.json"
QUEST_ART = ROOT / "app/archive/static/quest_art"
JP_POSTERS = (518, 529, 533)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(lock=LOCK, output=OUTPUT):
    pin = json.loads(Path(lock).read_text())
    output = Path(output)
    if output.is_file() and output.stat().st_size == pin["size"] and _sha256(output) == pin["sha256"]:
        return output
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.name + ".partial")
    try:
        # GitHub's release downloads answer 504 now and then: a few tries, waiting longer each time.
        for attempt in range(5):
            try:
                with urllib.request.urlopen(pin["url"], timeout=120) as response, open(partial, "wb") as out:  # noqa: S310 - pinned HTTPS release download
                    shutil.copyfileobj(response, out, 1 << 20)
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if attempt == 4 or (isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code != 429):
                    raise
                print(f"Notice pack download failed ({error}); trying again")
                time.sleep(10 * (attempt + 1))
        if partial.stat().st_size != pin["size"] or _sha256(partial) != pin["sha256"]:
            raise RuntimeError(f"The downloaded notice pack does not match {Path(lock).name}")
        os.replace(partial, output)
    finally:
        partial.unlink(missing_ok=True)
    return output


def fetch_synced(lock=LOCK, pinned=PINNED, output=OUTPUT, rules=RULES):
    """Refresh the local pack when its source, rules or JP posters change."""
    pin = json.loads(Path(lock).read_text())
    pinned, output = Path(pinned), Path(output)
    stamp = output.with_name(output.name + ".synced")
    if (
        not pinned.is_file()
        and output.is_file()
        and not stamp.is_file()
        and output.stat().st_size == pin["size"]
        and _sha256(output) == pin["sha256"]
    ):
        os.replace(output, pinned)  # a copy fetched before the pack was synced
    fetch(lock, pinned)
    posters = {
        f"web/bunker/banners/ja/event_banner_{n}.png": (QUEST_ART / f"event_banner_{n}.png").read_bytes()
        for n in JP_POSTERS
    }
    made = {
        "format": 3,  # Keep the English Grab Bag titles printed on the banners.
        "pinned": pin["sha256"],
        "rules": _sha256(rules),
        "posters": {name: hashlib.sha256(data).hexdigest() for name, data in posters.items()},
    }
    if output.is_file() and stamp.is_file() and json.loads(stamp.read_text()) == made:
        return output
    stamp.unlink(missing_ok=True)
    sync_notice_prices.write(pinned, output, rules, assets=posters)
    stamp.write_text(json.dumps(made))
    return output


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    print(f"Notice pack: {fetch_synced()}")


if __name__ == "__main__":
    main()
