"""Regional Record and Variation editions used by Content and the Archive.

The base chapter always selects the latest edition. Earlier choices use
the one-based historical run number above the game's chapter ID range.
These keys never go into the game tables, which use Calendar's copy IDs.
"""

import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_KEY = 1_000_000
CHAPTER_STEP = 10_000_000


@dataclass(frozen=True)
class Edition:
    """One local edition, with the original quest window and exchange or summon tiers."""

    chapter: int
    number: int
    total: int
    start: int
    end: int
    banner: int
    shop: int
    medals: tuple[int, ...]
    summons: tuple
    layout: tuple
    optional: bool
    display_number: int | None

    @property
    def key(self):
        """Stable choice and Archive entry, independent of the installed preset."""
        return self.chapter if self.number == self.total else self.chapter + self.number * RUN_KEY


def _rows(filename, region):
    path = ROOT / filename
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["Region"] == region:
                    yield row


@lru_cache(maxsize=2)
def catalogue(region):
    """Return each chapter's editions in launch order, once per quest rather than per summon tier."""
    if region not in ("global", "jp"):
        return {}
    groups, summons = {}, {}
    records_by_title = defaultdict(list)
    for file in ("record_exchanges.csv", "variation_schedule.csv"):
        for row in _rows(file, region):
            chapter, number = int(row["Chapter"]), int(row["Run"])
            groups.setdefault(chapter, {}).setdefault(number, row)
            if "Summon" in row:
                summons.setdefault((chapter, number), []).append(
                    (int(row["Summon"]), int(row["Ticket"]), row["Asset"], _millis(row["SummonStart"]), _millis(row["SummonEnd"]))
                )
            elif row["Selection"] != "optional":
                records_by_title[row["Record"]].append((_millis(row["Start"]), chapter, number))
    if not groups:
        return {}
    # Reruns can move to a new chapter. Number them by regional release for
    # display only. The optional JP Cage never ran on the Global calendar.
    record_numbers = {
        (chapter, number): position
        for runs in records_by_title.values()
        if len(runs) > 1
        for position, (_, chapter, number) in enumerate(sorted(runs), 1)
    }
    records = "event_runs_jp.json" if region == "jp" else "event_runs.json"
    archived = json.loads((ROOT / records).read_bytes())["chapters"]
    variations = json.loads((ROOT / "variation_runs.json").read_bytes())

    def edition(chapter, number, row, total):
        record = "Shop" in row
        banner = int(row["Source banner"] if record else row["Banner"])
        if (region, chapter, number) == ("global", 512, 1):
            banner = 900  # The first Garden poster was overwritten by the second.
        source = None
        if record and str(chapter) in archived:
            source = archived[str(chapter)][number - 1]
        elif not record and number < total:
            source = variations[str(chapter)]
            if region == "jp":
                source = {**source, **source["jp"]}
        layout = tuple((difficulty, tuple(quests)) for difficulty, _, quests in (source or {}).get("layout", []) if quests)
        return Edition(
            chapter,
            number,
            total,
            _millis(row["Start" if record else "QuestStart"]),
            _millis(row["End" if record else "QuestEnd"]),
            banner,
            int(row.get("Shop", 0)),
            tuple(map(int, row.get("Medals", "").split())),
            tuple(sorted(summons.get((chapter, number), ()))),
            layout,
            row.get("Selection") == "optional",
            record_numbers.get((chapter, number)) if record else (number if total > 1 else None),
        )

    return {chapter: tuple(edition(chapter, n, rows[n], len(rows)) for n in range(1, len(rows) + 1)) for chapter, rows in groups.items()}


def _millis(value):
    return int(datetime.fromisoformat(value).timestamp() * 1000)
