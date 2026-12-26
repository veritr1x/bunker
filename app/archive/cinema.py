"""Local movie browsing. Read the MP4 movie header without loading a film into memory."""

from __future__ import annotations

import contextlib
import json
import struct
from functools import lru_cache
from urllib.parse import quote, urlencode

from bunker_text import t


def _box(stream, start, end, target):
    # Skip over mdat, including in clips with the movie header at the end.
    for _ in range(80):
        if start + 8 > end:
            break
        stream.seek(start)
        size, kind = struct.unpack(">I4s", stream.read(8))
        offset = 8
        if size == 1:
            (size,) = struct.unpack(">Q", stream.read(8))
            offset = 16
        if size == 0:
            size = end - start
        if size < offset or start + size > end:
            break
        if kind == target:
            return start + offset, start + size
        start += size
    return 0, 0


@lru_cache(maxsize=512)
def duration(folder, name, size):
    """Format mvhd duration in whole seconds. Missing metadata never blocks playback."""
    result = ""
    if name and "/" not in name and "\\" not in name and name.endswith(".mp4"):
        try:
            location = (folder / name).resolve()
            if location.parent == folder.resolve():
                with location.open("rb") as stream:
                    start, end = _box(stream, 0, size, b"moov")
                    start, end = _box(stream, start, end, b"mvhd")
                    rate = length = None
                    maximum = 0
                    if end - start >= 20:
                        stream.seek(start)
                        version = stream.read(1)
                        if version == b"\x00":
                            stream.seek(start + 12)
                            rate, length = struct.unpack(">II", stream.read(8))
                            maximum = 0xFFFFFFFF
                        elif version == b"\x01" and end - start >= 32:
                            stream.seek(start + 20)
                            rate, length = struct.unpack(">IQ", stream.read(12))
                            maximum = 0xFFFFFFFFFFFFFFFF
                    if rate and length and length != maximum:
                        seconds = max(1, length // rate)
                        result = f"{seconds // 60}:{seconds % 60:02d}"
        except (OSError, struct.error, ValueError):
            result = ""
    return result


def _lengths(path):
    """The lengths reels has read from the films, {file: [size, length]}, as it keeps them beside the index."""
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def reels(archive, section, groups, current, params):
    """Build the movie browser list or the selected movie detail view."""
    options = section["buckets"][0]
    group = params.get("group", "")
    if group not in {str(i) for i in range(len(groups))}:
        group = ""
    if current:
        group = next(str(i) for i, g in enumerate(groups) if current in g["items"])
    query = params.get("find", params.get("q", ""))
    items = []
    lengths_path = archive.db_path.with_name("movie-lengths.json")
    lengths = _lengths(lengths_path)
    known = dict(lengths)
    for i, shelf in enumerate(groups):
        if group and str(i) != group:
            continue
        for m in shelf["items"]:
            name = m["file"]
            # A video inside the app may have to be copied out of it first.
            inside = archive.movie_path(name) if m.get("shape") else None
            # Asking the file means opening it, and the list has every film: slow the first time in a run.
            kept = known.get(name)
            if isinstance(kept, list) and kept[:1] == [m["size"]] and len(kept) == 2 and isinstance(kept[1], str):
                duration_label = kept[1]
            else:
                duration_label = duration(inside.parent if inside else archive.revision / "resources", name, m["size"])
                if duration_label:
                    lengths[name] = [m["size"], duration_label]
            parts = [duration_label, m.get("when", ""), t("archive.movies.size", mb=round(m["size"] / 1048576, 1))]
            items.append(
                dict(
                    m,
                    art=section["pictures"].get(name, ""),
                    key=name,
                    href="/movies?" + urlencode({"play": name}),
                    group=str(i),
                    url="/media/movie/" + quote(name),
                    subtitle=" · ".join(p for p in parts if p),
                    filter=" ".join([m["title"], shelf["name"], m.get("when", ""), name]),
                )
            )
    if lengths != known:
        with contextlib.suppress(OSError):
            pending = lengths_path.with_name("." + lengths_path.name + ".tmp")
            pending.write_text(json.dumps(lengths), encoding="utf-8")
            pending.replace(lengths_path)
    if not current:
        return {
            "section": section,
            "label": section["title"],
            "groups": options["groups"],
            "group": group,
            "options": [options],
            "shelf": options,
            "rows": items,
            "query": query,
            "group_label": section["title"],
            "all_count": sum(len(g["items"]) for g in groups),
        }
    if query:
        shown = [r for r in items if query.strip().lower() in r["filter"].lower()]
        if any(row["file"] == current["file"] for row in shown):
            items = shown
            for row in items:
                row["href"] += "&" + urlencode({"find": query})
        else:
            query = ""
    at = next(i for i, item in enumerate(items) if item["file"] == current["file"])
    back = {"group": group, "focus": current["file"]}
    if query:
        back["find"] = query
    return {
        "current": items[at],
        "label": groups[int(group)]["name"],
        "at": at + 1,
        "count": len(items),
        "rows": items,
        "prev": items[at - 1]["href"] if at else "",
        "next": items[at + 1]["href"] if at + 1 < len(items) else "",
        "back": "/movies?" + urlencode(back),
    }
