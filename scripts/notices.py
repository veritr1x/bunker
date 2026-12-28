#!/usr/bin/env python3
"""Fetches the notice pack that builds put in the game's Notices screen.

The pack (the official notices recovered from archives, with their images) is
not kept in this repository. notices.lock.json pins the published file by
address, size and SHA-256; this downloads it to inputs/bunker-notices-pinned.zip
and writes inputs/bunker-notices.zip from it, where scripts/build.py, the web
builder and releases pick it up. That copy syncs summon prices and the three
Grab Bag article titles with the catalogue, and includes the reconstructed
Japanese Record posters, restored home cards and repaired Anecdotes controls.

  notices.py            fetch the pinned pack (kept if the copy already matches) and sync it
"""

import argparse
import hashlib
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "notice_tools"))
import sync_notice_prices

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "notices.lock.json"
OUTPUT = ROOT / "inputs/bunker-notices.zip"
PINNED = ROOT / "inputs/bunker-notices-pinned.zip"
RULES = ROOT / "overlays/server/internal/masterdata/summon_rules.json"
QUEST_ART = ROOT / "app/archive/static/quest_art"
JP_POSTERS = (518, 529, 533)


def _sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(lock=LOCK, output=OUTPUT):
    """Return a verified copy of the pinned release."""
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
                with urllib.request.urlopen(pin["url"], timeout=120) as response, partial.open("wb") as out:  # noqa: S310 - pinned HTTPS release download
                    shutil.copyfileobj(response, out, 1 << 20)
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if attempt == 4 or (isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code != 429):
                    raise
                print(f"Notice pack download failed ({error}); trying again")
                time.sleep(10 * (attempt + 1))
        if partial.stat().st_size != pin["size"] or _sha256(partial) != pin["sha256"]:
            raise RuntimeError(f"The downloaded notice pack does not match {Path(lock).name}")
        partial.replace(output)
    finally:
        partial.unlink(missing_ok=True)
    return output


def web_repairs(pinned):
    """Replace missing Anecdotes UI files and archived error pages, preserving working originals."""
    folder = ROOT / "scripts/notice_tools/web"
    images = "web/web/images/common/"
    # These two controls have suitable equivalents in the original panel app.
    aliases = {
        images + "button/btn_history_back.png": "web/images/common/button/webview_parts_btn_back.png",
        "web/audio/se_ui_common_panelopen.wav": "web/audio/se_ui_panel_panelopen.wav",
    }
    decorations = {
        images + name: folder / Path(name).name
        for name in ("header_rhombus.png", "header_gradation_01.png", "information/img_ui_swiper_arrow.png")
    }
    repairs = {}

    def valid(name, data):
        if name.endswith(".wav"):
            return data.startswith(b"RIFF") and data[8:12] == b"WAVE"
        return data.startswith(b"\x89PNG\r\n\x1a\n")

    with zipfile.ZipFile(pinned) as source:
        names = set(source.namelist())
        if "web/css/main.bundle.css" not in names:
            return repairs
        for dest in (*aliases, *decorations):
            if dest in names and valid(dest, source.read(dest)):
                continue
            payload = source.read(aliases[dest]) if dest in aliases else decorations[dest].read_bytes()
            if not valid(dest, payload):
                raise ValueError(f"Invalid panel UI replacement for {dest}")
            repairs[dest] = payload
    return repairs


def fetch_synced(lock=LOCK, pinned=PINNED, output=OUTPUT, rules=RULES):
    """Refresh the local pack when its source, rules or packaged artwork changes."""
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
        output.replace(pinned)  # a copy fetched before the pack was synced
    fetch(lock, pinned)
    # Home entries that point to installed game bundles stay in the game.
    homes = json.loads((QUEST_ART / "home_banners.json").read_bytes())
    names = {f"event_banner_{n}.png" for n in JP_POSTERS}
    names.update(source for source in homes.values() if source.endswith(".png"))
    assets = {f"web/bunker/banners/ja/{name}": (QUEST_ART / name).read_bytes() for name in sorted(names)}
    assets.update(web_repairs(pinned))
    made = {
        "format": 5,  # Include the approved Japanese home cards.
        "pinned": pin["sha256"],
        "rules": _sha256(rules),
        "assets": {name: hashlib.sha256(data).hexdigest() for name, data in assets.items()},
    }
    if output.is_file() and stamp.is_file() and json.loads(stamp.read_text()) == made:
        return output
    stamp.unlink(missing_ok=True)
    sync_notice_prices.write(pinned, output, rules, assets=assets)
    stamp.write_text(json.dumps(made))
    return output


def main():
    """Prepare the synced pack for local builds."""
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    print(f"Notice pack: {fetch_synced()}")


if __name__ == "__main__":
    main()
