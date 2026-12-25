"""The soundtrack, its actual waveform and the scenes in which it was used."""

from __future__ import annotations

import sys
import wave
from array import array
from collections import Counter
from pathlib import Path

from bunker_text import t, t_count

from . import track_titles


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
            # A track the albums name goes by that title, with its number and the game it is from beside the part count.
            # Each of the three stays in one piece, so a narrow row breaks between them.
            number = t("archive.music.track", n=ident)
            label = track["title"] or number
            part_count = t_count("common.visual.part_count", len(track["parts"]))
            if track["title"]:
                part_count = " · ".join(v.replace(" ", "\u00a0") for v in (number, track["source"], part_count) if v)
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
                    "album": track["album"],
                    "places": places,
                    "count": length,
                    "art": cover,
                    "scene": art or "",
                    "parts": parts,
                    "names": " ".join((number, *track["names"])),
                    "part_label": part_count,
                    "place_label": t_count("archive.visual.locations", length),
                    "percent": round(100 * length / max(peak, 1), 1),
                }
            )
        output.append({"key": str(index), "name": group["name"], "items": items})
    return output, sources


def albums(groups):
    """The same tracks by the album that names them, in album order; last, the tracks on no album."""
    items = sorted((item for g in groups for item in g["items"]), key=lambda item: (track_titles.order(item["key"]), item["key"]))
    shelves = [
        {
            "key": str(index),
            "name": name or t("archive.music.other"),
            # The menu is narrow: there an album goes without the words every one of them ends in.
            "short": name.replace(" Original Soundtrack", "") or t("archive.music.other"),
            "game": game,
            "items": [i for i in items if i["album"] == name],
        }
        for index, (name, game) in enumerate((*track_titles.albums(), ("", "")))
    ]
    return [shelf for shelf in shelves if shelf["items"]]


def album_sections(sections):
    """The classic page's tracks by the album that names them, in album order; last, the tracks on no album."""
    tracks = sorted(
        (track for section in sections for track in section["tracks"]),
        key=lambda track: (track_titles.order(track["track"]), track["track"]),
    )
    shelves = [
        {"name": name or t("archive.music.other"), "tracks": [track for track in tracks if track["album"] == name]}
        for name in (*(name for name, _ in track_titles.albums()), "")
    ]
    return [shelf for shelf in shelves if shelf["tracks"]]


STATIC = Path(__file__).parent / "static"


def covered(file: str) -> bool:
    """Whether a cover is among this section's own files."""
    return bool(file) and (STATIC / file).is_file()


def album_plates(groups, exists=lambda path: False):
    """The albums as rows of pictures for the section's first page: this game's own, other games', and the rest.

    An album shows its cover. Without one, an album of another game shows the game's own picture of that crossover,
    where exists() finds the file, and any other a scene its music plays in.
    """
    own, borrowed, rest, shown = [], [], [], set()
    for shelf in albums(groups):
        # The picture of a scene its music plays in: the one most of its tracks share, and one no earlier album shows.
        scenes = [scene for scene, _ in Counter(i["scene"] for i in shelf["items"] if i["scene"]).most_common()]
        picture = next((scene for scene in scenes if scene not in shown), "") or next((i["art"] for i in shelf["items"] if i["art"]), "")
        part, files = track_titles.art(shelf["name"])
        official = next((path for path in files if exists(path)), "")
        shown.add(picture)
        cover = track_titles.cover(shelf["name"])
        tile = {
            "name": shelf["short"],
            "href": "/music?album=" + shelf["key"],
            "detail": t_count("archive.music.track_count", len(shelf["items"])),
            "art": official or picture,
            # The card shows the part of a crossover picture that has no words on it.
            "part": part if official else "",
            "cover": cover if covered(cover) else "",
            "background": None,
            "model": None,
            "months": None,
        }
        real = "Original Soundtrack" in shelf["name"]
        (rest if not real else borrowed if shelf["game"] else own).append(tile)
    rows = (
        (t("archive.visual.albums_own"), own, 1),
        # Three to a line: the page sizes its pictures by the lines it holds.
        (t("archive.visual.albums_borrowed"), borrowed, -(-len(borrowed) // 3)),
        (t("archive.visual.albums_other"), rest, 1),
    )
    return [{"label": label, "tiles": tiles, "lines": lines} for label, tiles, lines in rows if tiles]


def listing(groups, params):
    """Return the filtered soundtrack rows and the selected group or album for a listing view."""
    group, album, key = params.get("group", ""), params.get("album", ""), params.get("track")
    shelves = albums(groups)
    shelf = next((s for s in shelves if s["key"] == album), None)
    if shelf or not any(g["key"] == group for g in groups):
        group = ""
    if shelf:
        # On an album's page the line over the title names the album, not where the track is first heard.
        rows = [{**item, "section": shelf["name"]} for item in shelf["items"]]
    else:
        rows = [item for g in groups if not group or g["key"] == group for item in g["items"]]
    at = next((i for i, r in enumerate(rows) if r["key"] == key), 0)
    return {"groups": groups, "group": group, "albums": shelves, "album": shelf["key"] if shelf else "", "rows": rows, "at": at}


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
