"""Shared dates for the Calendar chart, its launch preview and Archive links."""

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def rules():
    """The generated calendar summon rules."""
    return json.loads((Path(__file__).parent.parent / "calendar_summons.json").read_bytes())


JP_LAUNCH = 1613527200000
GALA_END = 1694397599000
PARKED_RERUNS = {159: 3110399000, 414: 1123199000}
JP_WEEKS = {10016: "limited_10016", 10107: "limited_10094", 10108: "limited_10095"}
RERUN_TITLES = {10107: "Weekly Summons A · Lars", 10108: "Weekly Summons B · Griff"}


def run_title(ident, t):
    """Titles for runs sharing art. The Archive stores a translation reference until display."""
    if ident == 970010:
        return t("ingame.summons.choice_happy_home")
    if ident == 970011:
        return t("ingame.summons.choice_sun_moon")
    return RERUN_TITLES.get(ident)


def event_history(region):
    """Event quest chapter rows recorded for one region, or empty when unavailable."""
    if not region:
        return {}
    filename = "calendar_history_jp.json" if region == "jp" else "calendar_history.json"
    path = Path(__file__).parent.parent / filename
    if not path.is_file():
        return {}
    return json.loads(path.read_bytes())["tables"]["m_event_quest_chapter"]["rows"]


def date_ranges(final, lost, keep_runs=False):
    """The (start, end) ranges a row opens in a loop.

    One that ends up open for good opens from its first run, unless keep_runs (an Abyss Tower, which reran before it
    stayed); otherwise every run it had, in order.
    """
    start, end = final
    if not lost:
        return [final]
    if keep_runs:
        return [tuple(run) for run in lost]
    if 946684800000 <= start < 1717200000000 <= end:
        return [(min([start] + [run[0] for run in lost]), end)]
    return [tuple(run) for run in lost]


def region(banners):
    # Same region markers as the server. Partial and legacy tables can
    # still show their own ads without gaining unrelated fixed dates.
    """The region named by the selected region marker banner, or None."""
    for b in banners:
        if b.get("DestinationDomainType") == 1 and b.get("DestinationDomainId") == 34 and b.get("BannerAssetName") == "limited_34":
            return {27: "jp", 32: "global"}.get(b.get("MomBannerId"))
    return None


def schedule(native, banners, jp, offset, medals):
    """Resolve window precedence before deriving twins.

    Inputs and results are keyed by destination ID. Native rows already include the loop shift.
    """
    data = rules()
    runs = dict(native)
    # Mama’s Dream is a dated ticket box on the Event tab, separate
    # from the chapter-linked event boxes.
    for b in banners:
        ident = b["DestinationDomainId"]
        if (
            ident in (200001, 200002, 200003)
            and b["DestinationDomainType"] == 1
            and b["BannerAssetName"] == f"common_{ident}"
            and b["StartDatetime"] - offset < b["EndDatetime"] - offset < 1717200000000
        ):
            runs[ident] = b["BannerAssetName"], b["StartDatetime"], b["EndDatetime"]
    if jp:
        # Override inactive placeholders (especially #93), then prefer archived windows.
        for ident, asset, start, end in data["placements"]:
            runs[ident] = asset, start + offset, end + offset
        for ident, asset, start, end in data["launch"]:
            runs[ident] = asset, start + offset, end + offset
        # These four banners retained their art but use a regional server ID.
        for row in banners:
            ident = row["DestinationDomainId"]
            asset = row["BannerAssetName"]
            start, end = row["StartDatetime"], row["EndDatetime"]
            if row["DestinationDomainType"] != 1 or not (JP_LAUNCH <= start - offset < end - offset < 1717200000000):
                continue
            if 95 <= ident <= 98 and asset == f"limited_{ident}":
                runs[9100000 + ident] = asset, start, end
            elif data["homes"].get(str(ident)) == [row["MomBannerId"], asset]:
                runs[ident] = asset, start, end
        if 534 in runs and runs[534][:2] == ("limited_534", 1690815600000 + offset):
            runs[534] = "limited_534", runs[534][1], GALA_END + offset
        if 11 in runs and runs[11][0] == "limited_11":
            runs[11] = "limited_05", *runs[11][1:]
        for twin, source in ((9100137, 136), (9100147, 146)):
            if source in runs:
                runs[twin] = f"limited_{twin % 1000}", *runs[source][1:]
    else:
        for key, (start, end) in data["notices"].items():
            ident = int(key)
            if ident in runs:
                runs[ident] = runs[ident][0], start + offset, end + offset

    for n in data["offers"]:
        ident, asset = n["id"], n["asset"]
        # As in addNewSummonsFor, native medal windows win over both a
        # notice-only duplicate and a twin pointing at a shorter campaign.
        if ident in medals and ident in runs:
            continue
        if jp and (ident == 9000011 or (n.get("global_only") and not n.get("jp_start"))):
            continue
        pair = n.get("jp_pair") if jp else None
        pair = pair or n.get("pair")
        if jp and pair == 9000082 and pair not in native:
            pair = 139
        if pair in native:
            runs[ident] = asset, *runs[pair][1:]
        elif not jp or "jp_start" in n:
            prefix = "jp_" if jp else ""
            start, end = n.get(prefix + "start"), n.get(prefix + "end")
            if start and end and start < end < 1717200000000:
                runs[ident] = asset, start + offset, end + offset + n.get("grace", 0)
    return runs
