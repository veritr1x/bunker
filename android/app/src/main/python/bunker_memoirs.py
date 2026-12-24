"""Memoirs displayed by Variation quests, shared by the Archive and Pod Programs."""

from __future__ import annotations

from collections import defaultdict


def variation_groups(parts, display_items, chapters):
    """Map chapter ids to distinct memoir groups in the game's display order."""
    group_for = {p["PartsId"]: p["PartsGroupId"] for p in parts}
    displayed = defaultdict(dict)
    for row in sorted(display_items, key=lambda r: r.get("SortOrder", 0)):
        if row["PossessionType"] == 4 and row["PossessionId"] in group_for:
            displayed[row["EventQuestDisplayItemGroupId"]][group_for[row["PossessionId"]]] = None
    for chapter in chapters:
        if chapter["EventQuestType"] == 2:
            groups = displayed.get(chapter["EventQuestDisplayItemGroupId"])
            if groups:
                yield chapter["EventQuestChapterId"], tuple(groups)


def event_sets(standard):
    """Resolve the featured pieces to their grantable four-star variants.

    Two crossover chapters reuse pieces from different series. Those panels
    must not advertise a shared bonus, or change the series of an owned piece.
    """
    from archive.schedule import event_title  # noqa: PLC0415 - lazy import keeps Archive content free of UI dependencies
    from bunker_text import t  # noqa: PLC0415 - lazy import keeps Archive content free of UI dependencies
    from bunker_ui import _table, names  # noqa: PLC0415 - lazy import keeps Archive content free of UI dependencies

    parts = _table("Parts")
    variants = {p["PartsGroupId"]: p["PartsId"] for p in parts if p["RarityType"] == 40 and p["PartsInitialLotteryId"] == 1}
    series = {s["series_id"]: s for s in standard}
    sets = {p["PartsGroupId"]: series[p["PartsSeriesId"]] for p in _table("PartsGroup") if p["PartsSeriesId"] in series}
    titles, pieces = names("event"), names("memoir")
    result = []
    for chapter, groups in variation_groups(parts, _table("EventQuestDisplayItemGroup"), _table("EventQuestChapter")):
        if len(groups) != 3 or any(g not in variants or g not in sets for g in groups):
            continue
        title = titles.get(chapter, {}).get("name")
        if not title:
            title = t("archive.schedule.numbered", kind=t("archive.schedule.variation"), n=chapter)
        same = len({sets[g]["series_id"] for g in groups}) == 1
        info = sets[groups[0]] if same else {}
        memoirs = [
            {
                "group_id": g,
                "part_id": variants[g],
                "series": sets[g]["name"],
                "name": pieces.get(variants[g], {}).get("name") or f"#{g}",
            }
            for g in groups
        ]
        result.append(
            {
                "id": chapter,
                "name": event_title(title),
                "event": True,
                "series_id": info.get("series_id"),
                "bonus_2": info.get("bonus_2", ""),
                "bonus_3": info.get("bonus_3", ""),
                "memoirs": memoirs,
            }
        )
    return sorted(result, key=lambda s: s["name"].casefold())


def inventory_names(standard):
    """Index owned pieces by exact part id across every rarity and lottery variant."""
    from bunker_ui import _table, names  # noqa: PLC0415 - lazy import keeps Archive content free of UI dependencies

    series = {s["series_id"]: s["name"] for s in standard}
    groups = {p["PartsGroupId"]: series.get(p["PartsSeriesId"], "") for p in _table("PartsGroup")}
    labels = names("memoir")
    return {
        p["PartsId"]: (groups.get(p["PartsGroupId"], ""), labels[p["PartsId"]]["name"])
        for p in _table("Parts")
        if labels.get(p["PartsId"], {}).get("name")
    }
