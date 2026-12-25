"""Read-only search across the visual Archive's own indexes and text search.

Keep only display metadata here. Do not copy full scripts, photographs, models
or voice lists into a second search index, especially on phones.
"""

from __future__ import annotations

from collections import Counter
from typing import NamedTuple
from unicodedata import normalize
from urllib.parse import parse_qs, urlencode, urlsplit

from bunker_text import t

from . import catalogue, exhibits
from .content import plain


class Hit(NamedTuple):
    section: str
    title: str
    detail: str
    art: str
    href: str


def fold(value):
    """Casefold and collapse whitespace for search matching."""
    return " ".join(normalize("NFKC", str(value or "")).casefold().split())


def index(archive, collections, pictures, story, tracks, programmes):
    """Build the lightweight search index and record lookup from the Archive."""
    entries, records = [], {}

    def add(section, title, detail, art, href, *aliases):
        hit = Hit(section, title, detail, art or "", href)
        entries.append((hit, fold(title), fold(" ".join(str(v) for v in (detail, *aliases) if v))))
        return hit

    for shelves in (story["dialogue"], story["books"]):
        for part in shelves.values():
            label = next(b["label"] for b in collections["story"]["buckets"] if b["tab"] == part["tab"])
            for chapter in part["rows"]:
                add("story", chapter["title"], label + " · " + part["label"], chapter["art"], chapter["href"])

    roster = collections["characters"]["buckets"]
    for person in archive.characters():
        add("characters", person["name"], roster[0]["label"], person["icon"], "/characters/" + str(person["id"]), person["id"])
    for owner, costume in archive.costume_index():
        add("characters", costume["name"], owner, costume["portrait"], "/costume/" + costume["asset"], costume["asset"])
    for buddy in archive.companions(cards_only=True):
        add("characters", buddy["name"], roster[1]["label"], buddy["card"], "/companion/" + buddy["asset"], buddy["asset"])
    for bucket in roster[2:]:
        for family in bucket["groups"]:
            add("characters", family["label"], bucket["label"] + " · " + family["detail"], family["art"], family["href"], family["id"])

    for shelf in collections["records"]["buckets"]:
        tab = shelf["tab"]
        names = {group["id"]: group["label"] for group in shelf["groups"]}
        if tab == "weapons":
            items = ({"key": w["id"], "group": w["asset"][:5], "title": w["name"], "art": w["art"]} for w in archive.weapons())
        else:
            items = catalogue.records(archive, tab, pictures, [])
        for row in items:
            detail = " · ".join(filter(None, (shelf["label"], names.get(row["group"]))))
            link = shelf["href"] + "&" + urlencode({"entry": row["key"]})
            records[tab, row["key"]] = add("records", row["title"], detail, row["art"], link, row["key"])

    posters = collections["movies"]["pictures"]
    for reel in archive.movies():
        for movie in reel["items"]:
            name = movie["file"]
            add("movies", movie["title"], reel["name"], posters.get(name), "/movies?" + urlencode({"play": name}), name, movie.get("when"))

    for shelf in collections["gallery"]["buckets"]:
        for group in shelf["groups"]:
            for album in archive.gallery_images(shelf["tab"], group["id"]):
                for photo in album["items"]:
                    detail = " · ".join(dict.fromkeys(v for v in (group["label"], photo["section"]) if v))
                    add(
                        "gallery",
                        photo["title"],
                        detail,
                        photo["path"],
                        "/image?" + urlencode({"path": photo["path"]}),
                        shelf["label"],
                        photo["name"],
                    )

    for group in tracks:
        for track in group["items"]:
            add(
                "music",
                track["title"],
                group["name"],
                track["art"],
                "/music?" + urlencode({"track": track["key"]}),
                track["names"],
                *(place["name"] for place in track["places"]),
            )

    # Timeline duplicates the dated events, summons and shops.
    for shelf in collections["schedule"]["buckets"]:
        if shelf["tab"] == "timeline":
            continue
        for entry in programmes(shelf["tab"]):
            link = entry["href"] or shelf["href"] + "#" + entry["key"]
            add("schedule", entry["title"], entry["tag"] + " · " + entry["date"], entry["art"], link, entry["key"])
    return entries, records


def excerpt(value, query, width=140):
    """Show the matching phrase even deep inside a report or long line."""
    text = plain(value)
    pos = fold(text).find(query)
    if pos < 0 or pos + len(query) < width:
        return text
    start = max(0, pos - max(0, width - len(query)) // 3)
    return "…" + text[start : start + width].strip() + ("…" if start + width < len(text) else "")


def text_hits(archive, found, story, records, term):
    """Yield search hits from full-text results across stories and records."""
    lines = found["lines"]
    groups = {}
    if lines:
        placeholders = ",".join("?" for _ in lines)
        with archive.db() as db:
            groups = dict(db.execute("SELECT id, grp FROM scene WHERE id IN (" + placeholders + ")", [line["id"] for line in lines]))  # noqa: S608 - placeholders are generated '?' markers
    for row in lines:
        path = f"/story/main/{row['season']}/{row['chapter']}" if row["area"] == "main" else f"/story/{row['kind']}/{groups.get(row['id'])}"
        chapter = story["paths"].get(path, {})
        label = chapter.get("title") or row["title"] or row["name"]
        yield Hit("story", excerpt(row["text"], term), label, chapter.get("art", ""), f"/scene/{row['id']}")

    if not found["records"]:
        return
    exhibits.record_links(archive, found["records"])
    for row in found["records"]:
        params = parse_qs(urlsplit(row["href"]).query)
        tab = params["tab"][0]
        parent = records.get((tab, params.get("q", [""])[0]))
        yield Hit(
            "records",
            excerpt(row["value"], term),
            parent.title if parent else t("archive.menu.records"),
            parent.art if parent else "",
            parent.href if parent else row["href"],
        )


def search(archive, query, story, catalog, menu, params):
    """Filter catalog hits, add full-text matches, and build search page data."""
    term = fold(query).lstrip("#")
    entries, records = catalog
    exact, names, related = [], [], []
    if term:
        by_id = query.startswith("#")
        for hit, name, details in entries:
            if term == name or (by_id and term in details.rsplit(" ", 1)[-1].split("-")):
                exact.append(hit)
            elif term in name:
                names.append(hit)
            elif term in details:
                related.append(hit)
    hits = exact + names + related
    truncated = False
    if len(query) >= 2:
        raw = archive.search(query)
        truncated = any(len(rows) >= 60 for rows in raw.values())
        hits.extend(text_hits(archive, raw, story, records, term))
    counts = Counter(item.section for item in hits)
    sections = [("", t("pods.visual.common.all"), len(hits))] + [(key, label, counts[key]) for key, label, _ in menu]
    section = params.get("section", "")
    if section not in {s[0] for s in sections}:
        section = ""
    if section:
        hits = [hit for hit in hits if hit.section == section]

    def link(scope, page=1):
        search = {"q": query}
        if scope:
            search["section"] = scope
        if page > 1:
            search["p"] = page
        return "/search?" + urlencode(search)

    size = 24
    pages = max(1, (len(hits) + size - 1) // size)
    try:
        at = min(pages, max(1, int(params.get("p", 1))))
    except ValueError:
        at = 1
    options = [{"key": k, "label": label, "count": n, "href": link(k)} for k, label, n in sections]
    return {
        "scope": section,
        "truncated": truncated,
        "options": options,
        "at": at,
        "pages": pages,
        "matched": len(hits),
        "labels": {key: label for key, label, _ in menu},
        "hits": hits[(at - 1) * size : at * size],
        "previous": link(section, at - 1) if at > 1 else "",
        "following": link(section, at + 1) if at < pages else "",
    }
