"""The soundtrack, its actual waveform and the scenes in which it was used."""

from __future__ import annotations

import sys
import wave
from array import array

from bunker_text import t, t_count


def _locations(archive, story):
    labels = {
        "cid": t("archive.music.character_quest"),
        "eid": t("archive.story.dark_memories"),
        "lid": t("archive.story.recollections_of_dusk"),
        "sid": t("archive.music.side_story"),
    }
    lookup = {}
    for kind, volume in story["dialogue"].items():
        for chapter in volume["rows"]:
            name = chapter["heading"]
            if kind in labels:
                section = archive.music_section(5 if kind == "sid" else 3)
                name = t("archive.music.place", title=name, kind=labels[kind])
            elif kind == "vid":
                section = archive.music_section(4)
            else:
                section = volume["label"]
            lookup[section, name] = chapter
    return lookup


def tracks(archive, story, pictures):
    """Build the grouped soundtrack listing and its source audio paths."""
    lookup = _locations(archive, story)
    output, sources = [], {}
    for index, group in enumerate(archive.music()):
        items = []
        peak = max((len(r["places"]) for r in group["tracks"]), default=0)
        for track in group["tracks"]:
            ident = track["track"]
            places, art = [], ""
            for entry in track["where"]:
                for name in entry["places"]:
                    chapter = lookup.get((entry["name"], name), {})
                    places.append({"name": name, "section": entry["name"], "href": chapter.get("href", "")})
                    art = art or chapter.get("art")
            label = t("archive.music.track", n=ident)
            length = len(places)
            parts = []
            for p in track["parts"]:
                part = str(p["part"])
                sources[ident, part] = p["path"]
                parts.append({"part": part, "label": t("archive.music.part", n=p["part"]), "path": p["path"]})
            cover = art or pictures.get("photo3026203" if group["name"] == archive.music_section(6) else "photo3020302")
            items.append(
                {
                    "key": ident,
                    "title": label,
                    "group": str(index),
                    "section": group["name"],
                    "places": places,
                    "count": length,
                    "art": cover,
                    "parts": parts,
                    "part_label": t_count("common.visual.part_count", len(parts)),
                    "place_label": t_count("archive.visual.locations", length),
                    "percent": round(100 * length / max(peak, 1), 1),
                }
            )
        output.append({"key": str(index), "name": group["name"], "items": items})
    return output, sources


def listing(groups, params):
    """Return the filtered soundtrack rows and selected group for a listing view."""
    group, key = params.get("group", ""), params.get("track")
    if not any(g["key"] == group for g in groups):
        group = ""
    rows = [item for g in groups if not group or g["key"] == group for item in g["items"]]
    at = next((i for i, r in enumerate(rows) if r["key"] == key), 0)
    return {"groups": groups, "group": group, "rows": rows, "at": at}


def waveform(source):
    """Summarize the same PCM used for iOS playback in bounded chunks.

    Only the tiny normalized envelope is sent to the web view.
    """
    result = []
    with wave.open(str(source), "rb") as stream:
        frames, rate = stream.getnframes(), stream.getframerate()
        if not frames or not rate or stream.getsampwidth() != 2:
            raise ValueError("Invalid PCM format")
        count = min(frames, 192)
        for i in range(count):
            width = (i + 1) * frames // count - i * frames // count
            # Wide bins need only a representative set of samples to draw
            # the overview. Bound the memory and work even for a long song.
            frames_read = min(width, 8192)
            raw = array("h", stream.readframes(frames_read))
            if sys.byteorder == "big":
                raw.byteswap()
            result.append(max((abs(n) for n in raw[:: max(1, len(raw) // 1024) | 1]), default=0))
            if width > frames_read:
                stream.setpos((i + 1) * frames // count)
    high = max(1, *result)
    return {"seconds": round(frames / rate, 3), "peaks": [round(v * 100 / high) for v in result]}
