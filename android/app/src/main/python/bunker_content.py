"""Read-only data for the visual Content views.

Keep the choices, calendar clock and interval arithmetic in the same modules
that apply them. This layer only adds presentation metadata and links.
"""
from collections import Counter, defaultdict

from bunker_text import t


def browse_info(catalogue, runs, paid, chapters):
    """Attach original dates and quest counts only to the visual picker, never to saved choices."""
    import android_content as c
    from archive.schedule import EARLIEST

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
    counts = Counter(r["EventQuestSequenceId"] for r in c._table("EventQuestSequence") if "EventQuestSequenceId" in r)
    groups = defaultdict(list)
    for group in c._table("EventQuestSequenceGroup"):
        groups[group.get("EventQuestSequenceGroupId")].append(group)
    for family in c.EVENTS:
        for row in catalogue[family]:
            chapter = chapters.get(row["id"], {})
            date(row, chapter.get("StartDatetime"))
            levels = groups.get(chapter.get("EventQuestSequenceGroupId"), ())
            if levels:
                row["levels"] = [c._level(n) for n in sorted({g["DifficultyType"] for g in levels if g.get("DifficultyType")})]
                row["quests"] = sum(counts[g.get("EventQuestSequenceId")] for g in levels)


def search_index(cfg, *, facets=False):
    """Join all shard and paired shops once, rather than loading a popup per banner."""
    import android_content as c

    banner = {r["MomBannerId"]: r.get("DestinationDomainId") for r in c._table("MomBanner")}
    medals = {r.get("ShopTransitionGachaId"): r["ConsumableItemId"] for r in c._table("GachaMedal")}
    prices = defaultdict(set)
    for r in c._table("ShopItem"):
        if r.get("PriceType") == 1:
            prices[r["PriceId"]].add(r["ShopItemId"])
    products = defaultdict(list)
    for r in c._table("ShopItemContentPossession"):
        kind = r["PossessionType"]
        if kind in (c.COSTUME, c.WEAPON):
            products[r["ShopItemId"]].append((kind, r["PossessionId"]))
    cells = {r["ShopItemCellId"]: r["ShopItemId"] for r in c._table("ShopItemCell")}
    groups = defaultdict(list)
    for r in c._table("ShopItemCellGroup"):
        groups[r["ShopItemCellGroupId"]].append(cells.get(r["ShopItemCellId"]))
    offers, exchanges = {}, defaultdict(list)
    for r in c._table("Shop"):
        ids = groups.get(r.get("ShopItemCellGroupId"), ())
        offers[r["ShopId"]] = [p for i in ids for p in products.get(i, ())]
        for i in ids:
            exchanges[i].append(r["ShopId"])

    def shops(medal):
        return {shop for i in prices.get(medal, ()) for shop in exchanges[i]} if medal else set()

    keys = {}
    pairs = {}
    for item, n, place in c.members(cfg, "summons"):
        if n not in pairs:
            pairs[n] = c.ids(cfg, "SHOPS_GACHA_" + str(n))
        keys[item] = shops(medals.get(banner.get(item)))
        if place < len(pairs[n]):
            keys[item].add(pairs[n][place])
    for r in c.extra_summons(cfg) or ():
        keys[r["key"]] = shops(r["medal"])
    characters = c._names("characters")
    actors = {r["CostumeId"]: characters.get(r.get("CharacterId"), "") for r in c._table("Costume")}
    names = {c.COSTUME: c._names("costumes"), c.WEAPON: c._names("weapons")}
    result = {}
    for item, found in keys.items():
        words, cast = set(), set()
        for shop in found:
            for kind, ident in offers.get(shop, ()):
                words.add(names[kind].get(ident, ""))
                if kind == c.COSTUME:
                    cast.add(actors.get(ident, ""))
        names_found = " ".join(sorted((words | cast) - {""}))
        result[item] = ({"text": names_found, "cast": sorted(cast - {""}), "equipment": bool(words)}
                        if facets else names_found)
    return result


def calendar_data(state, items, now):
    """The whole loop, in game milliseconds. Date formatting can shift independently."""
    import android_calendar as cal
    start, end = state["loopStart"], cal.loop_end(state)
    labels = cal.kind_names()
    available = cal.available_banners()
    rows = []
    for e in items:
        if e.kind not in (*cal.TIMELINE_KINDS, "pass") or e.start >= end or e.end <= start:
            continue
        rows.append([e.kind, e.name or (labels[e.kind][1] if e.kind in labels else ""),
                     e.start, e.end, e.ref, e.art if e.art and available(e.art) else ""])
    return {"now": now, "start": start, "end": end, "launch": cal.LAUNCH, "week": cal.week_of(state, now),
            "weeks": cal.LOOP_WEEKS, "loop": state["loop"], "original": bool(state.get("originalDates")),
            "day": cal.DAY, "labels": {k: labels[k][0] for k in cal.TIMELINE_KINDS}, "rows": rows}


def preview_page(request, state, items, now, view):
    import bunker_ui
    if not bunker_ui.enabled(request):
        return {}
    data = calendar_data(state, items, now)
    data["preview"] = view
    return {"chart": data}


def launch_banners(catalogue):
    """Only show art for summons known to run during the first calendar week."""
    import android_calendar as cal
    import android_content as c
    first = cal.LAUNCH + cal.WEEK
    banners = {r.get("MomBannerId") for r in c._table("MomBanner")
               if (r.get("StartDatetime") or first) < first and (r.get("EndDatetime") or 0) > cal.LAUNCH}
    return [r for r in catalogue.get("summons", ()) if r["id"] in banners and r["art"]][:4]


def remember_snapshot(backup, before, source_sha):
    """Associate only a verified label with a dated backup. Legacy snapshots can be unlabeled."""
    import android_runtime as runtime
    if isinstance(before, dict) and before.get("sha256") == source_sha and isinstance(before.get("label"), str):
        runtime.write_json(backup.with_suffix(".preview.json"), {k: before[k] for k in ("sha256", "label", "choices") if k in before})


def files():
    import android_patcher as p
    import android_runtime as runtime
    from web import config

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
                import android_content as c
                row["choices"] = c.from_preset(saved["label"], p.get_config())
        rows.append(row)
    return {"history": rows, "origin": info(p.folder() / "origin.bin.e"), "current": info(config.find_master_data_bin())}
