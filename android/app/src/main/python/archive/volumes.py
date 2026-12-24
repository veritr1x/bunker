"""Link the indexed scripts to the corresponding written recollections and original art."""

from __future__ import annotations

from urllib.parse import quote

from bunker_text import t

from .content import kind_name

# Numeric library sections are the stable values stored by index.library_entries.
LIBRARY = {0: "1", 1: "2", 2: "3", 3: "vid", 4: "cid", 5: "lid", 6: "eid"}


def _label(*parts):
    return " · ".join(dict.fromkeys(p for p in parts if p))


def _row(key, title, heading, subtitle, href, art, count, note="", **extra):
    return dict(key=key, title=title, heading=heading, subtitle=subtitle, href=href, art=art, total=count, note=note, **extra)


def _volume(tab, key, label, rows):
    href = f"/story?tab={tab}&group={key}"
    peak = max((r["total"] for r in rows), default=0)
    for i, row in enumerate(rows):
        row.update(
            back=href,
            section=label,
            at=i + 1,
            count=len(rows),
            prev=rows[i - 1]["href"] if i else "",
            next=rows[i + 1]["href"] if i + 1 < len(rows) else "",
            percent=round(100 * row["total"] / max(1, peak), 1),
        )
    return {"tab": tab, "key": key, "label": label, "rows": rows, "href": href, "partner": ""}


def shelves(archive, pictures, art):
    """Match within each volume by full heading, never by list position.

    Several prologues and interludes have dialogue but no Library entry.
    """
    dialogue, books, paths, written = {}, {}, {}, {}
    cast = {p["name"]: p for p in archive.characters()}
    events = {e["title"]: e for group in archive.schedule("events").listing("events") for e in group["items"]}
    for season in archive.main_chapters():
        number = season["season"]
        label = t("archive.story.season_named", n=number, title=season["title"])
        rows = []
        for chapter in season["chapters"]:
            href = f"/story/main/{number}/{chapter['chapter']}"
            title = _label(chapter["number"], chapter["title"])
            # Keep all chapters reachable if this revision has no dedicated still.
            image = pictures.get(href) or art.get(("stills", f"season{number}"))
            rows.append(
                _row(
                    str(number),
                    title,
                    chapter["number"],
                    chapter["title"],
                    href,
                    image,
                    chapter["lines"],
                    chapter["preview"],
                    scenes=chapter["scenes"],
                )
            )
        dialogue[str(number)] = _volume("main", str(number), label, rows)

    for kind in ("cid", "eid", "lid", "sid", "vid"):
        rows = []
        for entry in archive.sub_groups(kind):
            title = entry["title"] or entry["grp"].upper()
            href = f"/story/{kind}/{quote(entry['grp'])}"
            person = cast.get(title) if kind != "vid" else None
            event = events.get(title) if kind == "vid" else None
            related = f"/characters/{person['id']}" if person else (f"/schedule/event/{event['id']}" if event else "")
            rows.append(
                _row(
                    kind,
                    title,
                    title,
                    "",
                    href,
                    pictures.get(href),
                    entry["lines"],
                    entry["preview"],
                    scenes=entry["scenes"],
                    related=related,
                    icon=person and person.get("icon"),
                )
            )
        if rows:
            dialogue[kind] = _volume("side" if kind == "sid" else "sub", kind, kind_name(kind), rows)
    for group in dialogue.values():
        paths.update((row["href"], row) for row in group["rows"])

    for volume in archive.recollections():
        number = volume["section"]
        key = LIBRARY.get(number)
        source = dialogue.get(key)
        indexed = {r["title"]: r for r in source["rows"]} if source else {}
        rows = []
        for idx, heading in enumerate(volume["headings"]):
            items = heading["items"]
            if not items:
                continue
            name = heading["name"] or t("archive.story.other")
            match = indexed.get(name, {})
            href = f"/library/{number}/{idx}/0"
            if match:
                match["partner"] = href
            image = next((item["art"] for item in items if item["art"]), match.get("art"))
            row = _row(
                key,
                name,
                match.get("heading", name),
                match.get("subtitle", ""),
                href,
                image,
                len(items),
                entries=items,
                partner=match.get("href"),
                icon=match.get("icon"),
                related=match.get("related"),
                prefix=href.rsplit("/", 1)[0],
            )
            rows.append(row)
            written[(number, idx)] = row
        if rows:
            book = _volume("recollections", str(number), volume["name"], rows)
            books[str(number)] = book
            if source:
                book["partner"] = source["href"]
                source["partner"] = book["href"]
    with archive.db() as db:
        voices = dict(db.execute("SELECT scene,count(*) FROM line WHERE voice != '' GROUP BY scene"))
    return {"dialogue": dialogue, "books": books, "paths": paths, "written": written, "voices": voices}


def listing(index, tab, group):
    """Return the volumes, selection and partner link for a story shelf view."""
    reading = tab == "recollections"
    options = index["books" if reading else "dialogue"]
    current = options.get(group)
    if current and current["tab"] != tab:
        current = None
    volumes = [current] if current else [v for v in options.values() if v["tab"] == tab]
    if not volumes:
        volumes = list(options.values())
    partner = current["partner"] if current else ("/story?tab=main" if reading else "/story?tab=recollections")
    return {
        "options": list(options.values()),
        "volumes": volumes,
        "current": current,
        "written": reading,
        "partner": partner,
        "total": sum(len(v["rows"]) for v in volumes),
    }


def chapter_scenes(index, scenes):
    """Add voice counts and relative line peaks to chapter scenes."""
    peak = max((s["lines"] for s in scenes), default=0)
    return [dict(s, voices=index["voices"].get(s["id"], 0), percent=round(100 * s["lines"] / max(1, peak), 1)) for s in scenes]


def entry(index, number, volume, at):
    """Return one written recollection entry with its neighbour links."""
    chapter = index["written"].get((number, volume))
    if not chapter or not 0 <= at < chapter["total"]:
        return None
    count = chapter["total"]
    base = chapter["prefix"]
    return {
        "chapter": chapter,
        "item": chapter["entries"][at],
        "at": at + 1,
        "count": count,
        "prev": f"{base}/{at - 1}" if at else "",
        "next": f"{base}/{at + 1}" if at + 1 < count else "",
    }
