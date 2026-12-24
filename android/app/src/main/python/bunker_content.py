"""Read-only data for the visual Content views.

Keep the choices, calendar clock and interval arithmetic in the same modules
that apply them. This layer only adds presentation metadata and links.
"""

from collections import Counter, defaultdict
from functools import lru_cache

from bunker_text import t


@lru_cache(maxsize=1)
def _draws(path, changed):
    import android_runtime  # noqa: PLC0415 - deferred until saved draw data is read

    data = android_runtime.read_json(path)
    if not isinstance(data, dict):
        return {}

    def valid(draw):
        return (
            isinstance(draw, dict)
            and draw.get("currency") in (1, 2, 3)
            and isinstance(draw.get("n"), int)
            and draw["n"] > 0
            and isinstance(draw.get("price"), int)
            and draw["price"] >= 0
            and all(isinstance(draw.get(k, 0), int) for k in ("item", "step", "stars", "fixed", "limit"))
            and isinstance(draw.get("guarantee", ""), str)
            and isinstance(draw.get("bonuses", []), list)
        )

    # This file is optional. A damaged entry must not break browsing every other banner.
    result = {}
    for key, row in data.items():
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("asset"), str)
            or not row["asset"]
            or not isinstance(row.get("medal", 0), int)
        ):
            continue
        info = {"asset": row["asset"], "medal": row.get("medal"), "only": row.get("only") is True}
        for field in ("costumes", "weapons"):
            ids = row.get(field)
            info[field] = [i for i in ids if isinstance(i, int)] if isinstance(ids, list) else []
        phases = row.get("draws")
        info["draws"] = [p for p in phases if valid(p)] if isinstance(phases, list) else []
        result[key] = info
    return result


def draw_catalogue():
    """The optional server snapshot. Older servers still have exchange and event data."""
    import android_content as c  # noqa: PLC0415 - deferred until the draw catalogue is read

    path = c._save_dir() / "summon-details.json"  # noqa: SLF001 - shared read-only android_content helpers
    try:
        return _draws(path, path.stat().st_mtime_ns)
    except OSError:
        return {}


def summon_info(entry, rows):
    """Read the actual summon, separately from the shard shop shared by multiple banners."""
    import android_content as c  # noqa: PLC0415 - deferred until summon details are read
    from bunker_ui import entry as archive_entry  # noqa: PLC0415 - deferred until summon details are read
    from bunker_ui import names  # noqa: PLC0415 - deferred until summon details are read

    data = draw_catalogue()

    def lookup(row):
        # An optional Global entry has no historical schedule URL.
        destination = row.get("destination") or row.get("ref", "").rsplit("/", 1)[-1]
        detail = data.get(str(destination))
        # On region or data changes, never display the previous banner's prices.
        if isinstance(detail, dict) and detail.get("asset") and detail["asset"] in row.get("art", "").split("/"):
            return detail
        return {}

    info = lookup(entry)
    if not info:
        return {}

    def reward(kind, pid, count):
        if not all(isinstance(v, int) and v > 0 for v in (kind, pid, count)):
            return None
        family = {5: "material", 6: "consumable"}.get(kind)
        row = names(family).get(pid) if family else None
        if row and row.get("name_found"):
            return {"name": c._plain(row["name"]), "family": family, "id": pid, "link": archive_entry(family, row), "n": count}  # noqa: SLF001 - shared read-only android_content helpers
        return None

    featured = c._cards([(c.COSTUME, i) for i in info.get("costumes", [])] + [(c.WEAPON, i) for i in info.get("weapons", [])])  # noqa: SLF001 - shared read-only android_content helpers
    if entry.get("japanese"):
        for card in featured:
            card["name"] = c._plain(card["name"])  # noqa: SLF001 - shared read-only android_content helpers
    medal = info.get("medal")
    related = [
        {"id": r["id"], "name": r["name"], "ref": r["ref"]}
        for r in rows
        if medal and r["id"] != entry["id"] and lookup(r).get("medal") == medal
    ]
    shard = names("consumable").get(medal, {})
    draws = []
    for draw in info.get("draws", []):
        bonuses = [
            reward(b.get("PossessionType"), b.get("PossessionId"), b.get("Count")) for b in draw.get("bonuses", []) if isinstance(b, dict)
        ]
        ticket = names("consumable").get(draw.get("item"), {}) if draw["currency"] == 1 else {}
        draws.append({**draw, "bonuses": [item for item in bonuses if item], "ticket": c._plain(ticket.get("name") or "")})  # noqa: SLF001 - shared read-only android_content helpers
    return {
        "draws": draws,
        "featured": featured,
        "only": bool(info.get("only")),
        "shared": related,
        "shard": c._plain(shard.get("name")) if shard.get("name_found") else "",  # noqa: SLF001 - shared read-only android_content helpers
    }


def browse_info(catalogue, runs, paid, chapters):
    """Attach original dates and quest counts only to the visual picker, never to saved choices."""
    import android_content as c  # noqa: PLC0415 - deferred until browse metadata is built
    from archive.schedule import EARLIEST  # noqa: PLC0415 - deferred until browse metadata is built

    def date(row, start):
        # Several unused rows carry a year-2099 sentinel. Leave them undated.
        if isinstance(start, int) and EARLIEST < start < c.FAR_FUTURE:
            row["start"] = start

    for row in catalogue["summons"]:
        gacha, start = runs[row["id"]]
        date(row, start)
        if paid is not None and row["ref"]:
            row["paid"] = gacha in paid

    # Count each sequence once. Opening the details of every event would
    # read all of the first-clear rewards over a hundred times.
    counts = Counter(r["EventQuestSequenceId"] for r in c._table("EventQuestSequence") if "EventQuestSequenceId" in r)  # noqa: SLF001 - shared read-only android_content helpers
    groups = defaultdict(list)
    for group in c._table("EventQuestSequenceGroup"):  # noqa: SLF001 - shared read-only android_content helpers
        groups[group.get("EventQuestSequenceGroupId")].append(group)
    for family in c.EVENTS:
        for row in catalogue[family]:
            chapter = chapters.get(row["id"], {})
            date(row, chapter.get("StartDatetime"))
            levels = groups.get(chapter.get("EventQuestSequenceGroupId"), ())
            if levels:
                row["levels"] = [c._level(n) for n in sorted({g["DifficultyType"] for g in levels if g.get("DifficultyType")})]  # noqa: SLF001 - shared read-only android_content helpers
                row["quests"] = sum(counts[g.get("EventQuestSequenceId")] for g in levels)


def search_index(cfg, *, facets=False):
    """Join all shard and paired shops once, rather than loading a popup per banner."""
    import android_content as c  # noqa: PLC0415 - deferred until the search index is built

    banner = {r["MomBannerId"]: r for r in c._table("MomBanner")}  # noqa: SLF001 - shared read-only android_content helpers
    medals = c.summon_medals()
    prices = defaultdict(set)
    for r in c._table("ShopItem"):  # noqa: SLF001 - shared read-only android_content helpers
        if r.get("PriceType") == 1:
            prices[r["PriceId"]].add(r["ShopItemId"])
    products = defaultdict(list)
    for r in c._table("ShopItemContentPossession"):  # noqa: SLF001 - shared read-only android_content helpers
        kind = r["PossessionType"]
        if kind in (c.COSTUME, c.WEAPON):
            products[r["ShopItemId"]].append((kind, r["PossessionId"]))
    cells = {r["ShopItemCellId"]: r["ShopItemId"] for r in c._table("ShopItemCell")}  # noqa: SLF001 - shared read-only android_content helpers
    groups = defaultdict(list)
    for r in c._table("ShopItemCellGroup"):  # noqa: SLF001 - shared read-only android_content helpers
        groups[r["ShopItemCellGroupId"]].append(cells.get(r["ShopItemCellId"]))
    offers, exchanges = {}, defaultdict(list)
    for r in c._table("Shop"):  # noqa: SLF001 - shared read-only android_content helpers
        ids = groups.get(r.get("ShopItemCellGroupId"), ())
        offers[r["ShopId"]] = [p for i in ids for p in products.get(i, ())]
        for i in ids:
            exchanges[i].append(r["ShopId"])

    def shops(medal):
        return {shop for i in prices.get(medal, ()) for shop in exchanges[i]} if medal else set()

    keys, sources = {}, {}
    pairs = {}
    for item, n, place in c.home_summons(cfg):
        if n not in pairs:
            pairs[n] = c.ids(cfg, "SHOPS_GACHA_" + str(n))
        home = banner.get(item, {})
        gacha = home.get("DestinationDomainId")
        sources[item] = (gacha, home.get("BannerAssetName"))
        keys[item] = shops(medals.get(gacha))
        if place < len(pairs[n]):
            keys[item].add(pairs[n][place])
    for r in c.extra_summons(cfg) or ():
        sources[r["key"]] = (r["id"], r["asset"])
        keys[r["key"]] = shops(r["medal"])
    characters = c._names("characters")  # noqa: SLF001 - shared read-only android_content helpers
    actors = {r["CostumeId"]: characters.get(r.get("CharacterId"), "") for r in c._table("Costume")}  # noqa: SLF001 - shared read-only android_content helpers
    names = {c.COSTUME: c._names("costumes"), c.WEAPON: c._names("weapons")}  # noqa: SLF001 - shared read-only android_content helpers
    draws = draw_catalogue()
    result = {}
    for item, found in keys.items():
        words, cast = set(), set()
        for shop in found:
            for kind, ident in offers.get(shop, ()):
                words.add(names[kind].get(ident, ""))
                if kind == c.COSTUME:
                    cast.add(actors.get(ident, ""))
        gacha, asset = sources[item]
        info = draws.get(str(gacha)) or {}
        if not asset or info.get("asset") != asset:
            info = {}
        featured = {actors.get(i, "") for i in info.get("costumes", [])}
        lineup = {names[c.COSTUME].get(i, "") for i in info.get("costumes", [])}
        lineup.update(names[c.WEAPON].get(i, "") for i in info.get("weapons", []))
        names_found = " ".join(sorted((words | cast | featured | lineup) - {""}))
        result[item] = {"text": names_found, "cast": sorted(cast - {""}), "equipment": bool(words)} if facets else names_found
        if facets and info:
            phases = info.get("draws", [])
            result[item].update(
                featured=sorted(featured - {""}),
                steps=any(p.get("step") for p in phases),
                ticket=any(p.get("currency") == 1 for p in phases),
                free=any(p.get("price") == 0 for p in phases),
            )
    return result


def calendar_data(state, items, now):
    """The whole loop, in game milliseconds. Date formatting can shift independently."""
    import android_calendar as cal  # noqa: PLC0415 - deferred until calendar data is built

    start, end = state["loopStart"], cal.loop_end(state)
    labels = cal.kind_names()
    available = cal.available_banners()
    rows = []
    for e in items:
        if e.kind not in (*cal.TIMELINE_KINDS, "pass") or e.start >= end or e.end <= start:
            continue
        rows.append(
            [
                e.kind,
                e.name or (labels[e.kind][1] if e.kind in labels else ""),
                e.start,
                e.end,
                e.ref,
                e.art if e.art and available(e.art) else "",
            ]
        )
    return {
        "now": now,
        "start": start,
        "end": end,
        "launch": cal.launch_of(state),
        "week": cal.week_of(state, now),
        "weeks": cal.loop_weeks(state),
        "loop": state["loop"],
        "original": bool(state.get("originalDates")),
        "day": cal.DAY,
        "labels": {k: labels[k][0] for k in cal.TIMELINE_KINDS},
        "rows": rows,
    }


def preview_page(request, state, items, now, view):
    """Render the calendar preview page when the visual calendar is enabled."""
    import bunker_ui  # noqa: PLC0415 - deferred until the calendar preview is rendered

    if not bunker_ui.enabled(request):
        return {}
    data = calendar_data(state, items, now)
    data["preview"] = view
    return {"chart": data}


def launch_banners(items, real=None):
    """Intersect the original runs with the first half-open calendar week.

    A banner already open at the start belongs here even if it began earlier.
    """
    import android_calendar as cal  # noqa: PLC0415 - deferred until launch banners are computed

    real = cal.now_ms() if real is None else real
    state = cal.new_state(real)
    now = cal.original(state, cal.game_now(state, real))
    start = cal.launch_of(state)
    end = start + cal.WEEK
    labels, available = cal.kind_names(), cal.available_banners()
    rows = []
    for e in sorted(items, key=lambda e: (e.start, e.end, e.ref)):
        if e.kind not in ("summon", "event") or e.start >= end or e.end <= start or e.end <= e.start:
            continue
        rows.append(
            {
                "kind": e.kind,
                "name": e.name or labels[e.kind][1],
                "ref": e.ref,
                "art": e.art if e.art and available(e.art) else "",
                "start": e.start,
                "end": e.end,
            }
        )
    return {"now": now, "start": start, "end": end, "rows": rows, "labels": {k: labels[k][0] for k in ("summon", "event")}}


def remember_snapshot(backup, before, source_sha):
    """Associate only a verified label with a dated backup. Legacy snapshots can be unlabeled."""
    import android_runtime as runtime  # noqa: PLC0415 - deferred until a snapshot is remembered

    if isinstance(before, dict) and before.get("sha256") == source_sha and isinstance(before.get("label"), str):
        runtime.write_json(backup.with_suffix(".preview.json"), {k: before[k] for k in ("sha256", "label", "choices") if k in before})


def files():
    """List saved master-data snapshots with their verified labels and choices."""
    import android_patcher as p  # noqa: PLC0415 - deferred until snapshot files are listed
    import android_runtime as runtime  # noqa: PLC0415 - deferred until snapshot files are listed
    from lunar_base.web import config  # noqa: PLC0415 - uses runtime-configured Lunar Base web config

    def info(path):
        try:
            st = path.stat()
        except OSError:
            return None
        return {"name": path.name, "size": st.st_size, "modified": int(st.st_mtime * 1000)}

    rows = []
    for path in p.master_history():
        row = info(path)
        if not row:
            continue
        saved = runtime.read_json(path.with_suffix(".preview.json"))
        if isinstance(saved, dict) and isinstance(saved.get("label"), str):
            row["label"] = p.shown_label(saved["label"]) if saved["label"] != p.CUSTOM else t("pods.patcher.label.custom")
            if saved["label"] == p.CUSTOM and isinstance(saved.get("choices"), dict):
                row["choices"] = saved["choices"]
            else:
                import android_content as c  # noqa: PLC0415 - deferred until a preset snapshot is decoded

                row["choices"] = c.from_preset(saved["label"], p.get_config())
        rows.append(row)
    return {"history": rows, "origin": info(p.folder() / "origin.bin.e"), "current": info(config.find_master_data_bin())}
