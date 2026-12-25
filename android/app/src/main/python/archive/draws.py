"""Read-only costume links from the pinned player's draw rules and Archive index."""

import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from bunker_text import t

from .schedule import EARLIEST, FOREVER, SUMMON_WORD, Schedule, day
from .words import resolve


@lru_cache(maxsize=1)
def catalogue():
    # Generated offline by scripts/archive_catalogue/catalogue.py. No save, session,
    # or live server is required to look up the two original game editions.
    """The offline costume catalogue for both game editions."""
    return json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))


def edition(archive):
    # The first event banner points to a different chapter on the two
    # masters. UI language and the language of the installed art can differ.
    """The draw edition (global or jp) identified by the archive's first event banner."""
    target = next(
        (
            r.get("DestinationDomainId")
            for r in archive.master("m_mom_banner")
            if r.get("MomBannerId") == 1 and r.get("DestinationDomainType") == 21
        ),
        None,
    )
    return {17: "global", 10: "jp"}.get(target)


@lru_cache(maxsize=2)
def index(region):
    """Costume draw appearances by edition, with the date each costume entered the pools."""
    if not region:
        return {}, {}
    data = catalogue()
    since = {int(k): v for k, v in data[region + "_since"].items()}
    banners = data["global"]
    if region == "jp":
        banners = {**banners, **data["jp_changes"]}
    by_costume = defaultdict(dict)
    for number, banner in banners.items():
        if not banner:
            continue
        # One result per destination, including paid twins. A specific
        # lineup takes precedence over a shared general pool entry.
        for group in ("pool", "selection", "featured"):
            ids = banner.get(group, ())
            for ident in since if ids is True else ids:
                by_costume[ident][int(number)] = (group, banner)
    return dict(by_costume), since


def weapon_rows(archive, available):
    """Catalog roots only. Evolved copies and replacement stories share the model."""
    ids = {row["WeaponId"] for row in archive.master("m_catalog_weapon")}
    names = archive.weapon_names()
    items = {}
    for row in archive.master("m_weapon"):
        if row["WeaponId"] not in ids or row["WeaponCategoryType"] != 1:
            continue
        kind = row["WeaponType"]
        key = f"wp{kind:03d}{row['AssetVariationId']:03d}"
        if 1 <= kind <= 6 and names.get(key) not in (None, "", "-"):
            items[key] = {"id": row["WeaponId"], "asset": key, "kind": kind, "name": names[key], "stars": row["RarityType"] // 10}
    present = available(items)
    return sorted((row for asset, row in items.items() if asset in present), key=lambda r: (-r["stars"], r["name"], r["asset"]))


def equipment(archive, ident, rows):
    """Weapon type names and the paired costume metadata for one edition slot."""
    words = archive.texts("ui.Outgame.WeaponType.")
    names = ("1H Sword", "Spear", "2H Sword", "Fists", "Staff", "Gun")
    types = {n: words.get(f"ui.Outgame.WeaponType.{n}") or name for n, name in enumerate(names, 1)}
    pair = catalogue()["pairs"].get(str(ident))
    skill = next((r["SkillfulWeaponType"] for r in archive.master("m_costume") if r["CostumeId"] == ident), 0)
    return {"rows": rows, "paired": pair, "preferred": skill if skill in types else 0, "types": types}


def descriptions(archive, stored, region):
    """Resolve localized names, art and real schedule links once per edition/language."""
    schedule = {item["id"]: item for g in stored.listing("summons") for item in g["items"]}
    names = Schedule(
        archive.master,
        lambda p: archive.texts(p) if p in ("gacha.title.", "consumable_item.name.") else {},
        lambda p: (archive.revision / "assetbundle" / p).is_file(),
    )
    result = {}
    by_costume, _ = index(region)
    for matches in by_costume.values():
        for number, (_, banner) in matches.items():
            if number in result:
                continue
            entry = schedule.get(number, {})
            asset = banner["asset"]
            folder = f"ui/gacha/en/{asset}"
            art = entry.get("art") or names.art(folder + "/mom_banner.assetbundle", folder + "/banner.assetbundle")
            generic = t("archive.schedule.numbered", kind=resolve(SUMMON_WORD), n=number)
            title = banner.get("optional") or entry.get("title") or resolve(names.summon_title(number, asset))
            parent = schedule.get(banner.get("follows"), {})
            if not title or title == generic:
                title = parent.get("title") or generic
            if banner.get("ticket"):
                title = resolve(names.item(6, banner["ticket"])["name"]) or title
            # The date of the banner describes its run. It is not evidence
            # that a later costume was already in the pool on opening day.
            first = entry.get("first", FOREVER)
            if first >= FOREVER:
                first = banner.get("start", parent.get("first", FOREVER))
            runs = [r["label"] for r in entry.get("runs", ()) if r["ran"]]
            if banner.get("optional"):
                first, runs = FOREVER, []
            dated = EARLIEST < first < FOREVER
            result[number] = {
                "number": number,
                "title": title,
                "art": art,
                "asset": asset,
                "date": runs[0] if runs else resolve(day(first)) if dated else "",
                "first": first if dated else FOREVER,
                "paid": banner.get("paid", False),
                "ticket": bool(banner.get("ticket")),
                "optional": bool(banner.get("optional")),
                "href": f"/schedule/summon/{number}" if entry else "",
            }
    return result


def appearances(ident, region, info):
    """Everything that features one costume in the selected edition."""
    by_costume, since = index(region)
    rows = []
    for number, (group, banner) in by_costume.get(ident, {}).items():
        rows.append(dict(info[number], group=group, **conditions(ident, banner)))
    order = ("featured", "selection", "pool")
    rows.sort(key=lambda r: (order.index(r["group"]), r["first"], r["number"]))
    counts = {group: sum(row["group"] == group for row in rows) for group in order}
    joined = since.get(ident)
    return {"rows": rows, "counts": counts, "since": resolve(day(joined)) if joined and EARLIEST < joined < FOREVER else ""}


def conditions(ident, banner):
    """The banner's step and ownership conditions for a costume."""
    return {"steps": [step for step, ids in banner.get("steps", {}).items() if ident in ids], "unowned": ident in banner.get("unowned", ())}


def lineup(archive, region, number, origin=None):
    """Show the same matches in the other direction, separate from exchange stock."""
    by_costume, _ = index(region)
    if not by_costume:
        return {}
    groups = defaultdict(list)
    for person, costume in archive.costume_index():
        ident = costume["costume_id"]
        match = by_costume.get(ident, {}).get(number)
        if match:
            group, banner = match
            row = dict(person=person, costume=costume, selected=costume["asset"] == origin, **conditions(ident, banner))
            if row["selected"]:
                groups[group].insert(0, row)
            else:
                groups[group].append(row)
    return dict(groups)
