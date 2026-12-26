"""Stories the game draws live: pictures, words, voices and music on a timeline, not a movie file.

live_scenes.json (written by scripts/live_scenes.py) holds each part's timeline: which picture shows when and how
it fades, the music and sounds, and the cues where the timeline waits while lines are read. The words and voices
come from the Archive's own story lines, so they follow the game's language. static/stage.js plays the result.

Some Dark Memories chapters have a picture but no cues in the game's files, and a few others miss lines. Those are
read over the picture too, in the order of the text.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .content import rich

TABLE = Path(__file__).with_name("live_scenes.json")
# What the game's camera shows, and the size of a full picture, in the table's units. A picture is a little
# larger than the view, so its top and bottom are cut off, as in the game.
VIEW = (13.333, 7.5)
PICTURE = (0.0, 0.0, 13.64, 10.24)
NOISE = "2d/ev/common/texture/ev_noise.assetbundle"  # over Records only, as in the game
CHAPTER_CUE = 0.17  # where the game's own timelines start reading


@lru_cache(maxsize=1)
def table() -> dict[str, list[dict]]:
    """Every live-drawn story's timelines, by kind/group."""
    return json.loads(TABLE.read_text(encoding="utf-8"))


def available(kind: str, grp: str) -> bool:
    """Whether a story has a timeline to play."""
    return f"{kind}/{grp}" in table()


def _box(at) -> list[float]:
    """A picture's centre and size as left, top, width and height, in percent of the view."""
    x, y, wide, high = at
    return [round(100 * v, 2) for v in ((x - wide / 2) / VIEW[0] + 0.5, 0.5 - (y + high / 2) / VIEW[1], wide / VIEW[0], high / VIEW[1])]


def _chapter(key: str) -> int:
    """The chapter a character's line belongs to: EID_a01040_2160g_… is in chapter 2."""
    number = key.split("_")[2:3]
    return int(number[0][0]) if number and number[0][:1].isdigit() else 0


def _complete(cues: list, lines: dict, number: int) -> list:
    """A chapter's cues, with every line the game's timeline leaves out put back behind the line before it."""
    cues = [[time, list(keys)] for time, keys in cues] or [[CHAPTER_CUE, []]]
    read = {key for _, keys in cues for key in keys}
    own = [key for key in lines if _chapter(key) == number]
    for before, key in zip([None, *own], own, strict=False):
        if key not in read:
            keys = next((keys for _, keys in cues if before in keys), cues[0][1])
            keys.insert(keys.index(before) + 1 if before in keys else 0, key)
    return cues


def _cover(part: dict, start: float) -> str:
    """The picture in front once the first line is read; the game's plain colours, glows and shared backgrounds don't stand for a part."""
    own = [x for x in part["layers"] if x.get("art") and "blend" not in x and "/common/" not in x["art"]]
    showing = [x for x in own if x["on"][0][0] <= start and "at" not in x] or [x for x in own if "at" not in x] or own
    return showing[-1]["art"] if showing else ""


def parts(archive, kind: str, grp: str) -> list[dict]:
    """Every part of a story, ready to play, or [] when it isn't in the table or its lines aren't in the game files."""
    names = archive.speakers()
    with archive.db(localized=True) as db:
        lines = {
            r[0]: {"text": rich(r[1]), "speaker": names.get(r[2], r[2]) or "", "voice": archive.spoken(r[3]) or ""}
            for r in db.execute(
                "SELECT line.key, line.text, line.speaker, line.voice FROM line JOIN scene ON scene.id=line.scene "
                "WHERE scene.kind=? AND scene.grp=? ORDER BY scene.sort, scene.id, line.seq",
                (kind, grp),
            )
        }
        songs = {f"{track}_{part}": path for track, part, path in db.execute("SELECT track, part, path FROM music")}
    out = []
    for number, part in enumerate(table().get(f"{kind}/{grp}", []), 1):
        cues = part.get("cues", [])
        if kind != "vid":  # each part of a character's story is a chapter
            cues = _complete(cues, lines, number)
        cues = [[time, [lines[k] for k in keys if k in lines and lines[k]["text"]]] for time, keys in cues]
        cues = [c for c in cues if c[1]]
        if cues:
            out.append(
                {
                    "number": number,
                    "end": part["end"],
                    "cues": cues,
                    "count": sum(len(c[1]) for c in cues),
                    "layers": [
                        {
                            "art": x.get("art", ""),
                            "on": x["on"],
                            "fade": x.get("fade", []),
                            "box": _box(x.get("at", PICTURE)),
                            "look": "white" if x.get("white") else x.get("blend", ""),
                        }
                        for x in part["layers"]
                    ],
                    "music": [
                        [time, [[songs[s], level] for s, level in heard if s in songs], fade] for time, heard, fade in part.get("music", [])
                    ],
                    "sounds": part.get("sounds", []),
                    "grey": part.get("grey", []),
                    "cover": _cover(part, cues[0][0]),
                }
            )
    return out
