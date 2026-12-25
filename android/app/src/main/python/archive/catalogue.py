"""Browsing and deep links for the visual Archive.

The record's text key is its identity. Multiple stories can use the same
model and multiple items can have the same localized name.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from unicodedata import normalize
from urllib.parse import quote, urlencode

from bunker_text import t, t_count

from .content import prose
from .exhibits import debris_type


def _normal(text):
    return normalize("NFKC", text).strip().lower()


def _identifier(value):
    return str(int(value)) if value.isascii() and value.isdigit() and len(value) <= 16 else value


def _item(key, group, title, art, **kwargs):
    return dict(key=str(key), group=str(group), title=title, art=art, **kwargs)


def records(archive, tab, pictures, weapons):
    """List record rows for a tab across the archive shelves."""
    if tab == "weapons":
        rarities = archive.weapon_rarities()
        return [
            _item(
                w["id"],
                w["asset"][:5],
                w["name"],
                w["art"],
                subtitle=w["story_count"],
                rarity=rarities.get(w["id"]),
                asset=w["asset"],
                stories=w["stories"],
                model=w["has_model"],
            )
            for w in weapons
        ]
    if tab == "reports":
        master = {str(row.get("ReportId", row["ReportAssetId"])): row for row in archive.master("m_report")}
        rows = []
        for group, shelf in enumerate(archive.formatted_reports()):
            for row in shelf["items"]:
                ident = str(row["key"])
                entry = master.get(ident, {})
                image = pictures.get(f"report{entry.get('ReportAssetId')}_full")
                rows.append(
                    _item(
                        ident,
                        group,
                        row["title"],
                        image,
                        text=row["text"],
                        gallery=True,
                        character=entry.get("CharacterId"),
                        subtitle=shelf["character"],
                    )
                )
        return rows
    if tab == "archives":
        master = {
            str(row.get("CageMemoryId", row["CageMemoryAssetId"])): row["CageMemoryAssetId"] for row in archive.master("m_cage_memory")
        }
        return [
            _item(
                r["key"],
                r["season"],
                r["title"],
                pictures.get(f"cage_memory{master.get(str(r['key']))}_full"),
                text=prose(r["text"]),
                gallery=True,
                subtitle=t("archive.story.season", n=r["season"]),
            )
            for r in archive.lost_archives()
        ]
    if tab == "memoirs":
        return [
            _item(r["key"], i, r["title"], r["art"], text=prose(r["text"]), subtitle=g["name"])
            for i, g in enumerate(archive.memoirs())
            for r in g["items"]
        ]
    return [_item(r["key"], debris_type(r["key"]), r["title"], r["art"], text=prose(r["text"])) for r in archive.debris()]


def record_filter(archive, tab, keys, params, *, group="", members=None, entry=""):
    """Return the menu for this type/series and matching keys across all groups."""
    if tab == "weapons":
        rarities = archive.weapon_rarities()
        if not rarities:
            return None, keys
        name, label = "rarity", t("common.visual.rarity")
        by_rarity = defaultdict(set)
        for key in keys:
            by_rarity[rarities.get(key)].add(key)
        choices = [("", t("common.visual.all_rarities"), keys)]
        choices.extend((str(stars), f"{stars}★", by_rarity[stars]) for stars in sorted(set(by_rarity) - {None}))
        if None in by_rarity:
            choices.append(("unrated", t("archive.records.unrated"), by_rarity[None]))
    elif tab == "memoirs":
        events = archive.memoir_events()
        if not events:
            return None, keys
        name, label = "event", t("archive.records.event_filter")
        featured = set().union(*(items for _, items in events.values())) & keys
        choices = [
            ("", label, keys),
            ("any", t("archive.records.event_memoirs"), featured),
            ("none", t("archive.records.non_event"), keys - featured),
        ]
        choices.extend(
            (ident, title, items & keys) for ident, (title, items) in sorted(events.items(), key=lambda pair: _normal(pair[1][0]))
        )
    else:
        return None, keys

    base = "/records?" + urlencode({"tab": tab})
    scope = base + ("&" + urlencode({"group": group}) if group else "")
    options = []
    selected, allowed = "", keys
    for value, title, items in choices:
        count = len(items if members is None else items & members)
        if not count and value:
            continue
        suffix = "&" + urlencode({name: value}) if value else ""
        options.append({"value": value, "label": title, "count": count, "href": scope + suffix})
        # An explicit deep link wins over an old or incompatible filter.
        if value == params.get(name) and (not entry or entry in items):
            selected, allowed = value, items
    return {"name": name, "label": label, "options": options, "selected": selected}, allowed


def record_view(archive, section, tab, rows, params):
    """Render the Archive record browser or one record detail view."""
    group_labels = {
        "weapons": t("archive.visual.by_weapons"),
        "reports": t("archive.visual.by_reports"),
        "archives": t("archive.visual.by_archives"),
        "memoirs": t("archive.visual.by_memoirs"),
        "debris": t("archive.visual.by_debris"),
    }
    shelf = next(s for s in section["buckets"] if s["tab"] == tab).copy()
    groups = {s["id"]: s.copy() for s in shelf["groups"]}
    group = params.get("group", "")
    if group not in groups:
        group = ""
    for row in rows:
        row["category"] = groups.get(row["group"], {}).get("label", "")
        row["filter"] = " ".join(dict.fromkeys([row["title"], row["key"], row["category"], row.get("subtitle", "")]))
        if row.get("art") and row["group"] in groups and not groups[row["group"]].get("art"):
            groups[row["group"]]["art"] = row["art"]

    # Pod Programs and the classic Archive pass the item key in q. A search
    # typed into this view uses find so a numeric search stays a search.
    q = params.get("q", "").strip()
    key = params.get("entry", "") or q
    item = next((r for r in rows if _identifier(r["key"]) == _identifier(key)), None) if key else None
    if item and group != item["group"]:
        group = ""
    members = {r["key"] for r in rows if r["group"] == group} if group else None
    menu, allowed = record_filter(
        archive, tab, {r["key"] for r in rows}, params, group=group, members=members, entry=item["key"] if item else ""
    )
    if menu and menu["selected"]:
        suffix = "&" + urlencode({menu["name"]: menu["selected"]})
        shelf["href"] += suffix
        counts = Counter(r["group"] for r in rows if r["key"] in allowed)
        groups = {key: dict(g, count=counts[key], href=g["href"] + suffix) for key, g in groups.items() if counts[key]}
    query = params.get("find", q if not item else "")
    base = shelf["href"] + ("&" + urlencode({"group": group}) if group else "")
    shown = [r for r in rows if r["key"] in allowed and (not group or r["group"] == group)]
    for row in rows:
        row["href"] = base + "&" + urlencode({"entry": row["key"]})
    if not item:
        return {
            "options": section["buckets"],
            "shelf": shelf,
            "label": shelf["label"],
            "groups": list(groups.values()),
            "group": group,
            "rows": shown,
            "query": query,
            "all_count": len(allowed),
            "section": section,
            "record_filter": menu,
            "group_label": group_labels[tab],
        }
    if query:
        filtered = [r for r in shown if _normal(query) in _normal(r["filter"])]
        if item in filtered:
            shown = filtered
            tail = "&" + urlencode({"find": query})
            base += tail
            for row in shown:
                row["href"] += tail
    at = shown.index(item)
    related = [r for r in rows if r["key"] in allowed and r["group"] == item["group"]]
    others = related if tab in ("reports", "memoirs", "archives") and len(related) > 1 else []
    twins = [r for r in related if r is not item and r.get("asset") == item["asset"]] if item.get("asset") else []
    return {
        "item": item,
        "label": shelf["label"],
        "count": len(shown),
        "at": at + 1,
        "back": base + "&" + urlencode({"focus": item["key"]}),
        "prev": shown[at - 1]["href"] if at else "",
        "next": shown[at + 1]["href"] if at + 1 < len(shown) else "",
        "others": others,
        "twins": twins,
    }


def exchanges(archive, summons):
    """Reverse index of verified exchange and shop rewards.

    Older indexes only store the label. Never use a label shared by more than one asset.
    """
    names = archive.weapon_names()
    counts = Counter(names.values())
    lookup = {name: key for key, name in names.items() if name and name != "-" and counts[name] == 1}
    found = defaultdict(dict)

    def collect(shop, href, label):
        for sale in shop.get("items", []):
            for item in sale.get("gets", []):
                name = item.get("name")
                if not isinstance(name, str):
                    continue
                ident = lookup.get(name)
                if ident:
                    found[ident][href] = label

    for group in summons.tabs.get("summons", []):
        for banner in group["items"]:
            for shop in banner.get("shops", []):
                collect(shop, f"/schedule/summon/{banner['id']}", banner["title"])
    for group in archive.schedule("shops").tabs.get("shops", []):
        for shop in group["items"]:
            collect(shop, f"/schedule/shop/{shop['id']}", shop["name"])
    return {key: list(values.items()) for key, values in found.items()}


def album(section, tab, groups, label, folder, params):
    """One shelf per album. Keep each card and original variant accessible."""
    shelf = next(s for s in section["buckets"] if s["tab"] == tab)
    rows = []
    for group in groups:
        if folder:
            for frame in group["items"]:
                title = frame["title"] or frame["name"]
                subtitle = frame["section"] or label
                rows.append(
                    _item(
                        frame["path"],
                        folder,
                        title,
                        frame["path"],
                        subtitle=subtitle,
                        filter=" ".join([title, subtitle, frame["name"]]),
                        href="/image?path=" + quote(frame["path"]),
                    )
                )
        else:
            rows.append(
                _item(
                    group["id"],
                    "",
                    group["label"],
                    group["art"],
                    filter=group["label"],
                    subtitle=t_count("archive.gallery.image_count", group["count"]),
                    href=group["href"],
                )
            )
    return {
        "options": section["buckets"],
        "shelf": shelf,
        "label": label,
        "section": section,
        "groups": shelf["groups"],
        "group": folder,
        "all_count": len(shelf["groups"]),
        "group_label": t("archive.visual.albums"),
        "rows": rows,
        "query": params.get("find", params.get("q", "")),
        "story": f"/story/vid/{quote(folder)}" if tab == "events" and folder else "",
    }


def subjects(archive, story):
    """Full and card variants point to the same source text."""
    by_name = {}
    for tab, table, prefix, field in (
        ("reports", "m_report", "report", "Report"),
        ("archives", "m_cage_memory", "cage_memory", "CageMemory"),
    ):
        for row in archive.master(table):
            number = row[field + "AssetId"]
            ident = row.get(field + "Id", number)
            for suffix in ("_full", "_standard"):
                by_name[f"{prefix}{number}{suffix}"] = f"/records?tab={tab}&q={ident}"
    for book in story["written"].values():
        for i, entry in enumerate(book["entries"]):
            if entry["art"]:
                name = entry["art"].rsplit("/", 1)[-1].split(".", 1)[0]
                by_name.setdefault(name, f"{book['prefix']}/{i}")
    return by_name


def picture(image, story, links):
    """Resolve links and navigation for one gallery picture."""

    def goto(path):
        return "/image?path=" + quote(path) if path else ""

    tab, group = image["category"], image["grp"]
    href = links.get(image["name"], "")
    path = ""
    if tab == "events":
        path = "/story/vid/" + quote(group)
    if tab == "stills" and group.startswith("season"):
        path = f"/story/main/{group[6:]}/{image['sort']}"
    if path in story["paths"]:
        href = path
    label = t("archive.visual.record_read") if href.startswith("/records") else t("archive.visual.open_story")
    back = "/gallery/" + tab + "/" + quote(group)
    return {
        "image": image,
        "tab": tab,
        "prev": goto(image["previous"]),
        "next": goto(image["next"]),
        "back": back + "?" + urlencode({"focus": image["path"]}),
        "related": href,
        "link_label": label,
    }
