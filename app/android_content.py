"""Content patcher › Content: which summons, Record and Variation events, and Bonus quests are open.

They are chosen per family (All, None) or one by one.

The patcher takes lists of IDs; the configuration (patcher/config.json) groups
them in sets: GACHA_PREM_1..5 are home-banner IDs (m_mom_banner), and
SHOPS_GACHA_n lists each of those summons' medal exchange in the same order;
EVENTS_REC_n are event chapters with their medal exchanges in SHOPS_EVENT_n,
also in order. The configuration determines which chapters are available.
The regional edition catalogue supplies each run's exchange or summon tiers.

choices: {"summons" | "record" | "variation" | "bonus": {"mode": "all" | "none" | "choose", "ids": [...]},
          "shops": {"summons": bool, "record": bool}}

The patcher opens and closes the home banners' summons only. The server offers
many more (weekly summons, multi-steps, those recovered from notices and banner
art), which no home banner opens: it lists them in summon-list.json beside the
save as it builds its catalog, and Summons lists them after the home banners,
keyed SUMMON_KEY + their summon id (apart from the home banners' MomBannerIds).
The server closes those left out by the choices Content writes to content.json
beside the save (server: masterdata/bunker_content_summons.go).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

import android_runtime as runtime
import bunker_ui
import patcher
import pod_file_cache
from archive import calendar_runs, editions
from archive.regions import event_poster_path, game_text
from archive.schedule import FOREVER, MEDAL_ITEMS, SHARED_MEDALS, day, event_title
from archive.words import said
from bunker_text import t
from lunar_base.web import config
from patcher.patch_masterdata import COPY_STEP, EARLIER_RUNS, TARGET_END_MS, parse_id_list
from tools import extract_names

# (family, configuration prefix, number of sets)
FAMILIES = (("summons", "GACHA_PREM", 5), ("record", "EVENTS_REC", 5), ("variation", "EVENTS_VAR", 4), ("bonus", "EVENTS_BONUS", 4))
EVENTS = ("record", "variation", "bonus")
MODES = ("all", "none", "choose")
_KEPT_TABLE_BYTES = 1 << 20  # a table this small stays read (see _table)
COSTUME, WEAPON = 1, 2
# The summons beyond the home banners: their key is SUMMON_KEY + summon id (summon ids stay under 10 million,
# MomBannerIds under 100,000). The server lists them in LIST_FILE and reads the choices from CHOICE_FILE.
SUMMON_KEY = 100_000_000
LIST_FILE, CHOICE_FILE = "summon-list.json", "content.json"
GACHA_DOMAIN = 1  # m_mom_banner.DestinationDomainType of a summon
FAR_FUTURE = 4_000_000_000_000  # a start this late (2096) is a placeholder: the server's "never" is 2099


def ids(cfg, key):
    """A configuration key's IDs in order ('1,2,10-20')."""
    from android_patcher import expand  # noqa: PLC0415 - avoids circular import with android_patcher

    return parse_id_list(expand(cfg, key)) if key in cfg else []


# Original JP chapter starts (20240405123139). Global parks these at 2099.
# The seven 2021 Golden Week quests opened together. The 2022 chapters
# opened separately and their IDs aren't chronological.
JP_BONUS_STARTS = {
    400001: 1616209200000,
    **dict.fromkeys(range(400003, 400010), 1619575200000),
    400010: 1628175600000,
    400014: 1651197600000,
    400015: 1651543200000,
    400016: 1651370400000,
    400017: 1651716000000,
    400046: 1680274800000,
}
JP_BONUS = set(JP_BONUS_STARTS)

# JP home and paired summon dates absent from the Global master. Launch
# and placement dates come from the calendar rules. The three Grab Bags
# have only a pool cutoff, so they have no release date.
JP_SUMMON_STARTS = {
    9100005: 1618884000000,
    9100030: 1619748000000,
    70: 1631584800000,
    80: 1632189600000,
    85: 1634868000000,
    9100095: 1634176800000,
    9100096: 1634176800000,
    9100097: 1634436000000,
    9100098: 1634436000000,
    136: 1642730400000,
    9100137: 1642730400000,
    146: 1645495200000,
    9100147: 1645495200000,
    160: 1647914400000,
    500001: 1637226000000,
    502001: 1638842400000,
    506001: 1640656800000,
}


def _catalogue_marker():
    """The regional marker survives opening, closing and replaying an event."""
    return next(
        (r["MomBannerId"] for r in _table("MomBanner") if r.get("BannerAssetName") == "limited_34" and r.get("MomBannerId") in (27, 32)),
        None,
    )


def global_catalogue():
    """Identify Global even when the installed events have been reopened."""
    return _catalogue_marker() == 32


def regional_editions():
    """The picker and the Archive use the same keys even after changing presets."""
    return editions.catalogue({27: "jp", 32: "global"}.get(_catalogue_marker()))


def optional_records():
    """The February 2021 Cage is a normal Record in Japan, but never ran on Global."""
    return {500} if global_catalogue() else set()


def optional_bonus():
    # The active table loses its 2099 start once selected. Identify the
    # region independently so re-opening the picker preserves check marks.
    """The optional Japanese bonus chapters currently marked in the active master data."""
    if not global_catalogue():
        return set()
    return {
        r["EventQuestChapterId"]
        for r in _table("EventQuestChapter")
        if r.get("EventQuestChapterId") in JP_BONUS and r.get("EventQuestType") == 9
    }


def earlier_ids(family):
    """Picker keys superseded by a later regional release, even before the first Deploy."""
    region = {27: "jp", 32: "global"}.get(_catalogue_marker())
    earlier = set(EARLIER_RUNS.get(region, {}).get(family, ()))
    if family == "summons":
        # The server can list a summon as a home or a supplementary entry.
        homes = {
            row["MomBannerId"]
            for row in _table("MomBanner")
            if row.get("DestinationDomainType") == GACHA_DOMAIN and row.get("DestinationDomainId") in earlier
        }
        return homes | {SUMMON_KEY + gacha for gacha in earlier}
    if family in ("record", "variation"):
        earlier.update(run.key for runs in regional_editions().values() for run in runs[:-1] if bool(run.shop) == (family == "record"))
    return earlier


def regional_options(family):
    """Regional extras outside the default catalogue, independent of reruns."""
    if family == "summons":
        return set(japanese_campaigns())
    if family == "record":
        return optional_records()
    if family == "bonus":
        return optional_bonus()
    return set()


def optional_ids(family):
    """Entries that require a deliberate selection, even when all ordinary entries are open."""
    return earlier_ids(family) | regional_options(family)


def record_preset(cfg, suffix):
    """Keep #500 and its exchange selectable in saved configs without opening them in Global presets."""
    from android_patcher import expand  # noqa: PLC0415 - circular import

    events, shops = expand(cfg, "EVENTS_REC_" + suffix), expand(cfg, "SHOPS_EVENT_" + suffix)
    if not optional_records():
        return events, shops
    return ", ".join(str(n) for n in parse_id_list(events) if n != 500), ", ".join(str(n) for n in parse_id_list(shops) if n != 6001)


def members(cfg, family):
    """[(id, set number, place in the set)] of a family, in the configuration's order."""
    prefix, sets = next((p, n) for f, p, n in FAMILIES if f == family)
    rows = [(item, n, place) for n in range(1, sets + 1) for place, item in enumerate(ids(cfg, f"{prefix}_{n}"))]
    if family == "bonus":
        rows.extend((i, 0, 0) for i in sorted(optional_bonus().difference(row[0] for row in rows)))
    return rows


def _save_dir():
    return config.GAME_DB_PATH.parent


def _server_list():
    """The server's LIST_FILE: {"summons": [...], "homes": [summon ids]}, or None until it has written it (as it starts)."""
    listed = runtime.read_json(_save_dir() / LIST_FILE)
    return listed if isinstance(listed, dict) and isinstance(listed.get("summons"), list) else None


def has_summon_list():
    """Deployment writes the server's additional summons beside this save."""
    return _server_list() is not None


def japanese_campaigns():
    """Picker key -> destination, validated against this master and server.

    Global and JP reuse the same three home IDs. A cached server response
    must not make a native summon on the JP master optional after a region switch.
    Keep existing choices across an update while the server list is missing.
    """
    rows = {r.get("MomBannerId"): r for r in _table("MomBanner")}

    def matches(home, destination, asset):
        row = rows.get(home, {})
        return (
            row.get("DestinationDomainType") == GACHA_DOMAIN
            and row.get("DestinationDomainId") == destination
            and row.get("BannerAssetName") == asset
        )

    global_master = matches(32, 34, "limited_34")
    if not global_master and not matches(27, 34, "limited_34"):
        return {}
    rules = runtime.read_json(Path(__file__).with_name("japanese_campaigns.json"))
    if not rules:
        return {}
    listed = _server_list()
    offers = (listed or {}).get("japanese")
    result = {}
    for offer in rules:
        home, dest, asset = offer.get("home"), offer["id"], offer["asset"]
        archive = offer.get("archive_home")
        if archive:
            if not matches(archive, dest, asset):
                continue
        elif not global_master:
            continue
        if listed is not None and not any(
            isinstance(r, dict) and (r.get("home"), r.get("id"), r.get("asset")) == (home, dest, asset)
            for r in (offers if isinstance(offers, list) else [])
        ):
            continue
        if not home or matches(home, dest, asset):
            result[home or SUMMON_KEY + dest] = dest
    return result


def home_summons(cfg, *, opening_all=False):
    """One selectable home per playable run. Preserve the original preset slots for paired shops.

    The presets predate some of the game's banners. Omitting those rows from a custom selection
    expires them, even if the player changed just one unrelated summon. Group reruns by the same
    art as the game's Premium tab, except the November unacquired pool.
    """
    found = members(cfg, "summons")
    listed = _server_list()
    catalogued = listed is not None and isinstance(listed.get("homes"), list)
    if not catalogued and not opening_all:
        return found
    banners = {r.get("MomBannerId"): r for r in _table("MomBanner")}
    if catalogued:
        offered = {i for i in listed["homes"] if isinstance(i, int) and i > 0}
        shown = offered | {s.get("id") for s in listed["summons"] if isinstance(s, dict) and isinstance(s.get("id"), int)}
        found = [m for m in found if m[0] not in banners or banners[m[0]].get("DestinationDomainId") in shown]
    else:
        # Updates can rebuild Everything before the server starts. Allow every
        # real gacha home then. Only the server decides which are selectable.
        offered = {
            r["DestinationDomainId"]
            for r in banners.values()
            if isinstance(r.get("DestinationDomainId"), int) and r["DestinationDomainId"] > 0
        }
    japanese = japanese_campaigns()
    permanent = set(ids(cfg, "GACHA_EVENT"))
    known = [banners[item] for item, _, _ in found if item in banners]
    links = {r.get("DestinationDomainId") for r in known}

    def run(row):
        art = row.get("BannerAssetName")
        return (art, row.get("DestinationDomainId") == 433)

    arts = {run(r) for r in known}
    for row in sorted(banners.values(), key=lambda r: (r.get("StartDatetime") or 0, r.get("MomBannerId") or 0)):
        item, link, art = row.get("MomBannerId"), row.get("DestinationDomainId"), row.get("BannerAssetName")
        if (
            row.get("DestinationDomainType") != GACHA_DOMAIN
            or link not in offered
            or link in links
            or item in permanent
            or not art
            or run(row) in arts
            or not isinstance(item, int)
            or not 0 < item < SUMMON_KEY
            or (item in japanese and opening_all)
            or ((row.get("StartDatetime") or 0) >= FAR_FUTURE and item not in japanese)
        ):
            continue
        found.append((item, 0, 0))
        links.add(link)
        arts.add(run(row))
    return found


def all_home_ids(cfg):
    """Keep the preset order (including parked rows) and include the server's other live homes."""
    # Keep the verified regional order before the first server start and
    # when switching out of replay. Custom configurations use the live picker.
    from android_patcher import _regional_banners, expand, original_banners  # noqa: PLC0415 - avoids circular import with android_patcher

    original = original_banners()
    if original:
        stock = _regional_banners(runtime.read_json(Path(patcher.__file__).with_name("config.json")))
        if all(ids(cfg, key) == ids(stock, key) for key in ("GACHA_PREM_ALL", "GACHA_EVENT")):
            homes = original[1][: -len(ids(stock, "GACHA_EVENT"))]
            # Both verified originals point home 539 at #433. The earlier
            # builder only included #410, which uses the same artwork.
            if 470 in homes and 539 not in homes and "limited_410" in original[0]:
                homes = [*homes, 539]
            return ", ".join(map(str, homes))
    extra = [str(item) for item, group, _ in home_summons(cfg, opening_all=True) if not group]
    return ", ".join([expand(cfg, "GACHA_PREM_ALL"), *extra])


def extra_summons(cfg):
    """The summons beyond the home banners that the server listed (LIST_FILE).

    Returns [{"key", "id", "asset", "medal", "start"}] in its order, but not those a home banner covers:
    its own summon, a rerun on its art (one summon per art is listed), and a paid-only twin of a summon
    the configuration never opens (the patcher keeps it closed). None until the server lists them.
    """
    listed = _server_list()
    if listed is None:
        return None
    items = listed["summons"]
    optional = japanese_campaigns()
    reserved = {r.get("id") for r in listed.get("japanese") or [] if isinstance(r, dict) and not r.get("home")}
    banners = {r.get("MomBannerId"): r for r in _table("MomBanner")}
    homes = [banners[item] for item, _, _ in home_summons(cfg) if item in banners]
    gachas = {r.get("DestinationDomainId") for r in homes}
    arts = {r.get("BannerAssetName") for r in homes if r.get("BannerAssetName")}
    out, seen = [], set()
    for item in items:
        gacha = item.get("id") if isinstance(item, dict) else None
        if not isinstance(gacha, int) or not 0 < gacha < SUMMON_KEY or gacha in seen:
            continue
        if gacha in reserved and SUMMON_KEY + gacha not in optional:
            continue
        seen.add(gacha)
        asset = item.get("asset") if isinstance(item.get("asset"), str) else ""
        follows = item.get("follows")
        separate = gacha in (9505061, 9505062, 9505071, 9505072)
        if gacha in gachas or (asset in arts and not separate) or (follows and follows not in gachas):
            continue
        medal = item.get("medal") if isinstance(item.get("medal"), int) else 0
        start = item.get("start") if isinstance(item.get("start"), int) else None
        out.append({"key": SUMMON_KEY + gacha, "id": gacha, "asset": asset, "medal": medal, "start": start})
    return out


def keys(cfg, family):
    """Every item a family's choices can hold.

    This is the configuration's items, then for summons the server's others (None while the server has
    not listed them).
    """
    if family == "summons":
        extra = extra_summons(cfg)
        return [item for item, _, _ in home_summons(cfg)] + [e["key"] for e in extra] if extra is not None else None
    runs = regional_editions() if family in ("record", "variation") else {}
    return [key for item, _, _ in members(cfg, family) for key in (item, *(r.key for r in runs.get(item, ())[:-1]))]


def server_choice(choices, cfg):
    """What content.json tells the server: the summons mode, and the summons open.

    Open with None or Choose: the chosen ones, the event summon's and the chosen home banners' summons,
    which the server leaves to the patcher unless it added them under a home banner's summon id.
    """
    summons = choices.get("summons") if isinstance(choices.get("summons"), dict) else {}
    mode = summons.get("mode") if summons.get("mode") in MODES else "all"
    chosen = [i for i in summons.get("ids") or [] if isinstance(i, int)] if mode == "choose" else []
    homes = {*(i for i in chosen if i < SUMMON_KEY), *ids(cfg, "GACHA_EVENT")}
    gachas = {
        r.get("DestinationDomainId")
        for r in _table("MomBanner")
        if r.get("MomBannerId") in homes and r.get("DestinationDomainType") == GACHA_DOMAIN
    }
    gachas |= {i - SUMMON_KEY for i in chosen if i >= SUMMON_KEY}
    selection = {"mode": mode, "open": sorted(g for g in gachas if isinstance(g, int))}
    optional = japanese_campaigns()
    requested = sorted({optional[i] for i in chosen if i in optional})
    if requested:
        selection["japanese"] = requested
    return {"summons": selection}


def publish(choices, cfg):
    """Write content.json for the game data the choices made, or remove it when choices is not a dict.

    The choices are as normal() left them, and as they are kept: a summon the server has not listed yet
    stays chosen. None means the game data is not Content's: a preset, the calendar, a restored copy.
    """
    path = _save_dir() / CHOICE_FILE
    if not isinstance(choices, dict):
        path.unlink(missing_ok=True)
        return
    runtime.write_json(path, server_choice(choices, cfg))


def everything():
    """Open each title's latest regular run and both shop types."""
    return {**{f: {"mode": "all", "ids": []} for f, _, _ in FAMILIES}, "shops": {"summons": True, "record": True}}


def story_only():
    """Return choices that open no events or summons, keeping both shops."""
    return {**{f: {"mode": "none", "ids": []} for f, _, _ in FAMILIES}, "shops": {"summons": True, "record": True}}


def normal(choices, cfg):
    """Choices as saved: known families and modes, IDs that belong to the family; "choose" with nothing is "none".

    A summon beyond the home banners stays chosen while the server's list is missing (it cannot be checked).
    """
    if not isinstance(choices, dict):
        raise TypeError(t("pods.patcher.not_object"))
    out = {}
    for family, _, _ in FAMILIES:
        entry = choices.get(family) if isinstance(choices.get(family), dict) else {}
        mode = entry.get("mode") if entry.get("mode") in MODES else "all"
        listed = keys(cfg, family)
        known = set(listed) if listed is not None else {item for item, _, _ in members(cfg, family)}
        if listed is None and family == "summons":
            # On update the patcher may run before the server has rebuilt summon-list.json.
            known.update(japanese_campaigns())
            known.update(
                r.get("MomBannerId")
                for r in _table("MomBanner")
                if r.get("DestinationDomainType") == GACHA_DOMAIN
                and r.get("BannerAssetName")
                and (r.get("StartDatetime") or 0) < FAR_FUTURE
            )

        def unlisted(i, listed=listed, family=family):
            return listed is None and family == "summons" and SUMMON_KEY < i < 2 * SUMMON_KEY

        chosen = sorted(
            {
                int(i)
                for i in entry.get("ids") or []
                if isinstance(i, (int, str)) and str(i).isdigit() and (int(i) in known or unlisted(int(i)))
            }
        )
        if mode == "choose" and not chosen:
            mode = "none"
        # A manually selected earlier run or JP-only entry must survive saving.
        optional = optional_ids(family)
        if (
            mode == "choose"
            and not optional.intersection(chosen)
            and known - optional <= set(chosen)
            and (listed is not None or not any(map(unlisted, chosen)))
        ):
            mode, chosen = "all", []
        out[family] = {"mode": mode, "ids": chosen if mode == "choose" else []}
    shops = choices.get("shops") if isinstance(choices.get("shops"), dict) else {}
    out["shops"] = {"summons": shops.get("summons", True) is not False, "record": shops.get("record", True) is not False}
    return out


def saved_choices(choices, cfg):
    """Recover explicitly selected chapters from the old grouped picker when their copies are still open."""
    saved = normal(choices, cfg)
    selected = [saved[f] for f in ("record", "variation") if saved[f]["mode"] == "choose"]
    if not selected or any(i >= editions.RUN_KEY for entry in selected for i in entry["ids"]):
        return saved
    active = {r["EventQuestChapterId"] for r in _table("EventQuestChapter") if r.get("EndDatetime") == TARGET_END_MS}
    regional = regional_editions()
    for entry in selected:
        earlier = []
        for chapter in entry["ids"]:
            periods = regional.get(chapter, ())
            if len(periods) > 1 and chapter + (len(periods) - 1) * COPY_STEP in active:
                earlier.extend(run.key for n, run in enumerate(periods[:-1]) if chapter + n * COPY_STEP in active)
        entry["ids"] = sorted(entry["ids"] + earlier)
    return saved


def from_preset(preset, cfg):
    """The choices that build the same lists as an older preset ("Full", "Gacha_3"; android_patcher.arguments).

    Every preset but a summon split kept all summons open; only the summon presets opened their exchanges.
    """
    from android_patcher import PRESETS, SPLITS  # noqa: PLC0415 - avoids circular import with android_patcher

    if preset not in dict(PRESETS + SPLITS):
        return None
    choices = {f: {"mode": "none", "ids": []} for f, _, _ in FAMILIES}
    choices["summons"] = {"mode": "all", "ids": []}
    family, _, index = preset.partition("_")
    names = {"Gacha": "summons", "Rec": "record", "Var": "variation", "Bonus": "bonus"}
    if preset == "Full":
        for f, _, _ in FAMILIES:
            choices[f] = {"mode": "all", "ids": []}
    elif family in names:
        key = names[family]
        # Legacy split presets explicitly selected all runs in their slots.
        excluded = regional_options(key)
        choices[key] = (
            {"mode": "choose", "ids": [i for i, n, _ in members(cfg, key) if n == int(index) and i not in excluded]}
            if index
            else {"mode": "all", "ids": []}
        )
        # Legacy Rec/Var presets installed every edition of each chapter.
        if key in ("record", "variation") and regional_editions():
            chapters = choices[key]["ids"] if index else [i for i, _, _ in members(cfg, key) if i not in excluded]
            runs = regional_editions()
            choices[key] = {"mode": "choose", "ids": [i for ch in chapters for i in (ch, *(r.key for r in runs.get(ch, ())[:-1]))]}
    shops = {"summons": preset == "Full" or family == "Gacha", "record": preset == "Full" or family == "Rec"}
    return {**choices, "shops": shops}


def label(choices):
    """The page's name for choices: Everything, Story only or Custom (pods.patcher.label.*)."""
    modes = {choices[f]["mode"] for f, _, _ in FAMILIES}
    if modes == {"all"} and all(choices["shops"].values()):
        return "everything"
    if modes == {"none"}:
        return "story_only"
    return "custom"


def counts(choices, cfg):
    """{family: (open, total)}."""
    out = {}
    for family, _, _ in FAMILIES:
        listed = keys(cfg, family)
        if listed is None:
            listed = [item for item, _, _ in home_summons(cfg)]
        total = len(listed)
        mode = choices[family]["mode"]
        default = total - len(set(listed).intersection(optional_ids(family)))
        out[family] = (default if mode == "all" else 0 if mode == "none" else len(choices[family]["ids"]), total)
    return out


def arguments(choices, cfg):
    """The patcher's arguments for choices (normal()); the same shape as android_patcher.arguments."""
    from android_patcher import expand, medal_exchanges, permanent_chapters  # noqa: PLC0415 - avoids circular import with android_patcher

    get = lambda key: expand(cfg, key)
    join = lambda *parts: ", ".join(p for p in parts if p)
    listed = lambda numbers: ", ".join(str(n) for n in numbers)
    events = get("EVENTS_MAIN")
    record_events, record_shops = record_preset(cfg, "ALL")
    # Keep the preset display order, even for a hand-edited configuration.
    records = parse_id_list(record_events)
    old_records, old_bonus = earlier_ids("record"), optional_ids("bonus")
    default_records = [i for i in records if i not in old_records]
    default_bonus = [i for i in ids(cfg, "EVENTS_BONUS_ALL") if i not in old_bonus]
    for family, prefix, _ in FAMILIES[1:]:
        mode = choices[family]["mode"]
        if mode == "all":
            if family == "record":
                events = join(events, listed(default_records))
            elif family == "bonus":
                events = join(events, listed(default_bonus))
            else:
                events = join(events, get(prefix + "_ALL"))
        elif mode == "choose":
            selected = choices[family]["ids"]
            if family in ("record", "variation"):
                # Only base chapters exist in the original master. Apply the
                # individual checkboxes after making the historical copies.
                selected = dict.fromkeys(i % editions.RUN_KEY for i in selected)
            events = join(events, listed(selected))
    summons = choices["summons"]["mode"]
    homes = [i for i in choices["summons"]["ids"] if i < SUMMON_KEY]  # the others are the server's (publish)
    # Keep the preset order and extra exchanges when opting into additional runs.
    optional = optional_ids("summons")
    full = summons == "all"
    if summons == "choose":
        selected = set(choices["summons"]["ids"])
        known = keys(cfg, "summons") if selected & optional else None
        if known is not None and set(known) - optional <= selected:
            full = True
            homes = [i for i in homes if i in optional]
    if full:
        standard = [i for i in parse_id_list(all_home_ids(cfg)) if i not in optional]
        banners = join(listed(standard), get("GACHA_EVENT"), listed(homes))
    else:
        banners = join(listed(homes), get("GACHA_EVENT"))
    shops = join(get("SHOPS_MAIN"), get("SHOPS_EXTRA"), listed(earlier_main_shops(cfg)))
    if choices["shops"]["summons"] and summons != "none":
        if full:
            # Lunar Tear opens more summons than the configuration lists (weekly ones, multi-steps): a summon
            # gives its shard only while its exchange is open (android_patcher.medal_exchanges).
            shops = join(shops, get("SHOPS_GACHA_ALL"), listed(medal_exchanges()))
        else:
            shops = join(shops, listed(summon_exchanges(cfg, choices["summons"]["ids"])))
    record = choices["record"]["mode"]
    earlier = any(i >= editions.RUN_KEY for family in ("record", "variation") for i in choices[family]["ids"])
    permanent = permanent_chapters()
    if permanent:
        events = join(events, listed(permanent))
    # Keep the full regional selection when adding optional JP entries.
    # A manually edited premium list remains an explicit selection.
    bonus = choices["bonus"]
    all_bonus = bonus["mode"] == "all" or (bonus["mode"] == "choose" and set(default_bonus) <= set(bonus["ids"]))
    open_all = (
        full
        and all_bonus
        and all(choices["shops"].values())
        and (record == "all" or (record == "choose" and set(default_records) <= set(choices["record"]["ids"])))
        and choices["variation"]["mode"] == "all"
    )
    if choices["shops"]["record"] and record != "none":
        chapters = default_records if record == "all" else choices["record"]["ids"]
        if open_all and not earlier:
            # Retain the builder's order and legacy exchanges for saved medals.
            current = record_shops if record == "all" else listed(paired_shops(cfg, "record", "SHOPS_EVENT", chapters))
            shops = join(shops, current, listed(record_exchanges(records if record == "all" else chapters)))
        else:
            exchanges = {r.key: r.shop for runs in regional_editions().values() for r in runs if r.shop}
            shops = join(
                shops,
                listed(exchanges[i] for i in chapters if i in exchanges),
                listed(paired_shops(cfg, "record", "SHOPS_EVENT", [i for i in chapters if i not in exchanges])),
            )
    args = [
        "--event-quests",
        events,
        "--banners",
        banners,
        "--premium-shops",
        get("SHOP_PREM"),
        "--exchange-shops",
        shops,
        "--exclude-consumables",
        get("CONSUMABLES_ALL"),
        "--rewrite-shop-content",
        join(get("SHOPCONTENT_COMP"), get("SHOPCONTENT_MEDAL")),
        "--rewrite-shop-count",
        get("SHOPCOUNT"),
        "--rewrite-shop-type",
        get("SHOPTYPE"),
    ]
    if open_all and stock_premium_shops(cfg):
        args.append("--all-premium-shops")
    if not earlier and (open_all or _catalogue_marker() in (27, 32)):
        args.append("--latest-events")
    return args


def stock_premium_shops(cfg):
    """Whether the premium shop selection still matches the stock preset."""
    stock = runtime.read_json(Path(patcher.__file__).with_name("config.json"), {})
    return bool(stock) and ids(cfg, "SHOP_PREM") == ids(stock, "SHOP_PREM")


def earlier_main_shops(cfg):
    # Original inventories used the same currencies but separate shop item IDs.
    # Honor a custom configuration that omits the corresponding current shop.
    """Earlier shop IDs whose original inventories should stay enabled beside current ones."""
    enabled = set(ids(cfg, "SHOPS_MAIN"))
    available = {s["ShopId"] for s in _table("Shop") if s.get("ShopGroupType") == 4}
    return [
        old
        for old, current in ((3001, 3002), (4001, 4002), (5003, 5010), (5008, 5009), (11001, 11002))
        if current in enabled and old in available and old not in enabled
    ]


def record_exchanges(chapters):
    """Every edition of the selected chapters, including the JP-only repeat runs."""
    from android_calendar import record_runs  # noqa: PLC0415 - avoids circular import with android_calendar/android_patcher

    selected = set(chapters)
    marker = next(
        (
            r.get("MomBannerId")
            for r in _table("MomBanner")
            if r.get("DestinationDomainId") == 34 and r.get("BannerAssetName") == "limited_34"
        ),
        None,
    )
    if marker not in (27, 32) or not selected:
        return []
    shops = {run["link_row"]["shop"] for key, rows in record_runs(marker == 27).items() if int(key) in selected for run in rows if run}
    # Three earlier shop IDs in the shared preset are first runs in JP.
    # Include the final exchanges there too, even after a previous rebuild.
    if marker == 27:
        shops.update(shop for chapter, shop in ((508, 6025), (511, 6027), (513, 6030)) if chapter in selected)
    return sorted(shops.intersection(s["ShopId"] for s in _table("Shop") if s.get("ShopGroupType") == 4))


def _shop_slots(cfg, family, prefix, chosen):
    """Yield each chosen item and its configured exchange in preset order."""
    wanted = set(chosen)
    groups = {}
    for item, n, place in members(cfg, family):
        if item not in wanted:
            continue
        if n not in groups:
            groups[n] = ids(cfg, f"{prefix}_{n}")
        if place < len(groups[n]):
            yield item, groups[n][place]


def paired_shops(cfg, family, prefix, chosen):
    """The shops listed in the same place as the chosen items (SHOPS_GACHA_n with GACHA_PREM_n, SHOPS_EVENT_n with EVENTS_REC_n)."""
    return [shop for _, shop in _shop_slots(cfg, family, prefix, chosen)]


# ---- What the page shows ------------------------------------------------------------------------


def _rows(stream):
    try:
        return tuple(r for r in json.loads(stream.read().decode("utf-8")) or [] if isinstance(r, dict))
    except (ValueError, TypeError):
        return ()


def _table(name):
    """A master data table's rows, to read and not to change: the same ones until the file changes.

    One opening of the page asks for MomBanner alone some ten times, and reading them was half its time.
    A large table (Costume is 10 MB) is read each time instead, as only one item's details ask for it.
    """
    path = config.MASTERDATA_DIR / f"EntityM{name}Table.json"
    try:
        small = path.stat().st_size <= _KEPT_TABLE_BYTES
    except OSError:
        return ()
    if small:
        return pod_file_cache.read(path, _rows) or ()
    return tuple(r for r in runtime.read_json(path, []) or [] if isinstance(r, dict))


def warm():
    """Read the tables the page itself reads, ahead of its first opening (bunker_warm)."""
    for name in ("MomBanner", "EventQuestChapter", "EventQuestSequence", "EventQuestSequenceGroup"):
        _table(name)
    # And the notice pack's thumbnails, which the page reads for a campaign whose art is not installed.
    import android_calendar  # noqa: PLC0415 - as catalogue, which imports it when it is asked

    android_calendar.campaign_thumb("ui/gacha/en/limited_0/banner.assetbundle")


def _records(kind):
    data = runtime.read_json(config.NAMES_DIR / f"{kind}.json", {}) or {}
    return {r["id"]: r for r in data.get("records", []) if isinstance(r, dict) and r.get("name_found") and isinstance(r.get("id"), int)}


def _names(kind):
    return {i: r["name"] for i, r in _records(kind).items()}


def _plain(name):
    # Some game names hold a line break, as itself or as the two characters "\\n".
    return re.sub(r"\s*(?:\n|\\n)\s*", " ", name).strip() if isinstance(name, str) else name


def _shard_title(name):
    """A summon named after its shard ("X Medal (Y Summons)") when nothing else names it."""
    if not name:
        return ""
    label = name[name.find("(") + 1 : name.rfind(")")] if "(" in name else re.sub(r" Medal$", "", name)
    return label if "summon" in label.lower() else f"{label} Summons"


def _summon_titles():
    """The Archive's summon titles (archive/summon_titles.json), read as UTF-8 on every system."""
    try:
        return json.loads((Path(__file__).with_name("archive") / "summon_titles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _game_titles():
    """The game text's summon titles ({"gacha.title.<art>": title}), as prepare_data keeps them beside the names.

    Stored in names/gacha_titles.json; until it has, read from the game's text; {} without either.
    """
    kept = runtime.read_json(config.NAMES_DIR / runtime.GAME_TITLES)
    if isinstance(kept, dict) and kept:
        return {k: v for k, v in kept.items() if isinstance(k, str) and isinstance(v, str)}
    try:
        return extract_names.load_bundle_entries(game_text(config.REVISIONS_DIR, extract_names), "gacha_title", [""])
    except (Exception, SystemExit):  # resolve_text_root exits when there is no text
        return {}


def _original_starts():
    """Use the Calendar's unshifted windows, including summons with parked home banners."""
    from android_calendar import original_banners  # noqa: PLC0415 - circular import

    if not getattr(config, "DATA_DIR", None) or not (config.DATA_DIR / "patcher/origin.bin.e").is_file():
        return {}
    try:
        return {entry.ref: entry.start for entry in original_banners() if entry.ref}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        # A partial import must still allow the player to use the picker.
        return {}


def _release_date(start):
    """Exclude dates used to force content open or park it outside the live service."""
    return start if isinstance(start, int) and calendar_runs.JP_LAUNCH <= start < FOREVER else None


def _label(tile, start, jp, *, number=None, ident=None):
    """Only repeated titles need a qualifier in the full name used for review and search."""
    parts = []
    if number is not None:
        parts.append(t("pods.patcher.event_run", n=number))
    elif ident is not None:
        parts.append(f"#{ident}")
    if start is not None:
        local = start + (9 if jp else -8) * 3600000
        tile["localStart"] = local
        date = said(day(local))
        if not parts:
            tile["dateLabel"] = date
            return
        parts.append(date)
    if parts:
        tile["runLabel"] = " · ".join(parts)
        tile["name"] += " · " + tile["runLabel"]


def _label_releases(tiles, releases, jp, paid=()):
    """Number dated appearances of a title. Simultaneous variants keep their IDs."""

    def by_title():
        groups = defaultdict(list)
        for tile in tiles:
            groups[tile["name"]].append(tile)
        return groups

    # Paid twins are separate offers, each with its own reruns.
    if paid:
        for title, group in by_title().items():
            if len({releases[r["id"]][0] in paid for r in group}) > 1 and "paid" not in title.lower():
                for tile in group:
                    if releases[tile["id"]][0] in paid:
                        tile["name"] += " · " + t("archive.schedule.paid_gems")

    for group in by_title().values():
        starts = [releases[r["id"]][1] for r in group]
        ordered = len(group) > 1 and None not in starts and len(set(starts)) == len(group)
        positions = {start: n for n, start in enumerate(sorted(starts), 1)} if ordered else {}
        for tile in group:
            ident, start = releases[tile["id"]]
            local_jp = jp or tile.get("jpBonus") or tile.get("japanese")
            if len(group) > 1 and not ordered:
                _label(tile, start, local_jp, ident=ident)
            else:
                _label(tile, start, local_jp, number=positions.get(start))


def _original_period(start, end, jp):
    offset = (9 if jp else -8) * 3600000  # original service dates in JST / PST
    return {
        "start": start,
        "end": end,
        "dates": t("archive.schedule.range", start=said(day(start + offset)), end=said(day(end + offset))),
    }


def _edition_tile(row, run, item_names, jp):
    """Each checkbox owns one run, its dates and its exact exchange or ticket volumes."""
    window = _original_period(run.start, run.end, jp or run.optional)
    art = event_poster_path(run.banner)
    detail = {**window, "art": art}
    if run.shop:
        medals = [_plain(item_names.get(item)) or f"#{item}" for item in run.medals]
        detail.update(shop=run.shop, exchange=t("archive.schedule.exchange") + f" #{run.shop} · " + ", ".join(medals))
    else:
        detail["summons"] = [
            {
                **_original_period(start, end, jp),
                "id": box,
                "art": f"ui/gacha/en/{asset}/banner.assetbundle",
                "ticket": ticket,
                "name": _plain(item_names.get(ticket)) or f"#{ticket}",
            }
            for box, ticket, asset, start, end in run.summons
        ]
    tile = dict(row, id=run.key, chapter=run.chapter, ref=f"/schedule/event/{run.key}", art=art, editions=[detail])
    _label(tile, run.start, jp or run.optional, number=run.display_number)
    return tile


def catalogue(cfg, *, browse=False):
    """{family: [{"id", "name", "art"}]} in the configuration's order; art is a bundle path for the timeline's art route."""
    titles = _summon_titles()
    fixed_titles, art_titles = titles.get("fixed", {}), titles.get("art", {})
    banners = {r["MomBannerId"]: r for r in _table("MomBanner")}
    banner_names, item_names = _names("gacha_banners"), _names("consumables")
    medals = summon_medals(banners)
    game_titles = _game_titles()

    def summon_name(gacha, asset, banner_name, medal_item):
        # As the Archive's summon_title: the fixed title where the game text has another summon's (the two Abstract
        # Ruler summons are swapped) or none, then the game text by the summon's art, so a paid-only twin is not
        # named by the shard it shares with its regular summon.
        keys = [asset] if asset else []
        keys += [f"limited_{gacha}", f"limited_{gacha:02d}"] if isinstance(gacha, int) and gacha > 0 else []
        game = next((v for v in (game_titles.get("gacha.title." + k) for k in keys) if v and v != "-"), "")
        return (
            fixed_titles.get(asset)
            or game
            or banner_name
            or art_titles.get(asset)
            or _shard_title(item_names.get(medal_item))
            or t("pods.patcher.summon_numbered", n=gacha)
        )

    out = {"summons": []}
    runs = {}  # tile id -> (summon id, when it first ran), to tell apart summons of the same name
    for item, _, _ in home_summons(cfg):
        row = banners.get(item, {})
        asset, gacha = row.get("BannerAssetName") or "", row.get("DestinationDomainId")
        name = summon_name(gacha or item, asset, banner_names.get(item), medals.get(gacha))
        runs[item] = (gacha or item, row.get("StartDatetime"))
        out["summons"].append(
            {
                "id": item,
                "name": _plain(name),
                "ref": f"/schedule/summon/{gacha}" if gacha else "",
                "art": f"ui/gacha/en/{asset}/mom_banner.assetbundle" if asset else "",
            }
        )
    # The server's other summons. Some have a home banner row of their own the configuration leaves out (the
    # server added them on its summon id): the game text names them by it.
    by_gacha = {}
    for row in sorted(banners.values(), key=lambda r: r.get("MomBannerId") or 0):
        if row.get("DestinationDomainType") == GACHA_DOMAIN:
            by_gacha.setdefault(row.get("DestinationDomainId"), row.get("MomBannerId"))
    for extra in extra_summons(cfg) or []:
        asset, gacha = extra["asset"], extra["id"]
        name = summon_name(gacha, asset, banner_names.get(by_gacha.get(gacha)), extra["medal"])
        runs[extra["key"]] = (gacha, extra.get("start"))
        out["summons"].append(
            {
                "id": extra["key"],
                "name": _plain(name),
                "ref": f"/schedule/summon/{gacha}" if gacha else "",
                "art": f"ui/gacha/en/{asset}/mom_banner.assetbundle" if asset else "",
            }
        )
    # A home banner can advertise the entire campaign. Use the individual
    # thumbnail for festival volumes and elemental summons.
    volume_art = set(titles.get("volume_art", ()))
    for tile in out["summons"]:
        if tile["art"] and tile["art"].split("/")[-2] in volume_art:
            tile["art"] = tile["art"].removesuffix("mom_banner.assetbundle") + "banner.assetbundle"
    listed = _server_list() or {}
    paid = {i for i in listed.get("paid") or [] if isinstance(i, int)}
    optional = japanese_campaigns()
    if optional:
        if browse:
            from android_calendar import available_banners, campaign_thumb  # noqa: PLC0415 - avoids circular import with android_calendar/android_patcher

            available = available_banners()
        rules = runtime.read_json(Path(__file__).with_name("japanese_campaigns.json"))
        terms = {r["id"]: r for r in rules}
        for row in out["summons"]:
            if row["id"] in optional:
                dest = optional[row["id"]]
                row["destination"] = dest
                if "record" in terms[dest]:
                    row["record"] = terms[dest]["record"]
                row["campaign"] = int(terms[dest]["asset"].rsplit("_", 1)[-1])
                row["paid"] = dest in paid
                row["japanese"] = terms[dest]["note"]
                row["name"] = t("pods.patcher.jp_only") + " · " + terms[dest]["title"]
                row["ref"] = ""  # no historical Global schedule entry
                if browse and row["art"] and not available(row["art"]) and not campaign_thumb(row["art"]):
                    # Keep the asset name for matching draw details even without a thumbnail.
                    row["artMissing"] = True
                runs[row["id"]] = (dest, terms[dest].get("jp_start"))
    marker = _catalogue_marker()
    jp = marker == 27
    starts = _original_starts() if marker else {}
    jp_starts = JP_SUMMON_STARTS.copy()
    if jp or optional:
        rules = calendar_runs.rules()
        for key in ("launch", "placements"):
            jp_starts.update({ident: start for ident, _, start, _ in rules[key]})
    for tile in out["summons"]:
        ident, start = runs[tile["id"]]
        start = _release_date(starts.get(tile["ref"], start))
        if start is None and (jp or tile.get("japanese")):
            start = jp_starts.get(ident)
        runs[tile["id"]] = ident, start
    _label_releases(out["summons"], runs, jp, paid)

    chapters = {r["EventQuestChapterId"]: r for r in _table("EventQuestChapter")}
    event_names = _names("event_quests")
    from android_patcher import RECORD_EDITIONS  # noqa: PLC0415 - avoids circular import with android_patcher

    earlier = {chapter for pairs in RECORD_EDITIONS.values() for chapter, _ in pairs}
    jp_bonus = optional_bonus()
    jp_records = optional_records()
    # Both daily quests share a game title and banner but drop tickets for different boxes.
    dream_quests = {400062: t("pods.patcher.dream_year_end"), 400063: t("pods.patcher.dream_third_anniversary")}
    regional = regional_editions()
    for family in EVENTS:
        out[family] = []
        for item, _, _ in members(cfg, family):
            banner = chapters.get(item, {}).get("BannerAssetId")
            name = _plain(event_names.get(item)) or t("pods.patcher.kind.event") + f" #{item}"
            row = {
                "id": item,
                "ref": f"/schedule/event/{item}",
                "name": event_title(name),
                "art": event_poster_path(banner),
            }
            if family == "bonus" and item in dream_quests:
                row["name"] = dream_quests[item]
            elif family == "bonus" and item in jp_bonus:
                row["jpBonus"] = True
                if not _plain(event_names.get(item)):
                    row["name"] = {
                        400001: "10 Millionth Download Quest",
                        400010: "Countdown Quest",
                        400046: "Enemy Academy April Fools’ Quest",
                    }.get(item, "NieR Day: Golden Week Special Quest" if item < 400010 else "Golden Week Challenge Quest")
            if family == "record" and item in earlier and item not in regional:
                row["name"] += f" · #{item}"
            if family == "record" and item in jp_records:
                row["jpOnly"] = True
                row["name"] = t("pods.patcher.jp_only") + " · " + row["name"]
            if family == "record" and item in regional:
                # Keep chapter IDs searchable in Classic without crowding the dated tiles.
                row["alias"] = f"{name} · #{item}"
            elif row["name"] != name:
                row["alias"] = name
            if family in ("record", "variation") and item in regional:
                out[family].extend(_edition_tile(row, run, item_names, jp) for run in reversed(regional[item]))
            else:
                out[family].append(row)
    bonuses = {}
    for tile in out["bonus"]:
        item = tile["id"]
        start = _release_date(starts.get(tile["ref"], chapters.get(item, {}).get("StartDatetime")))
        if item in jp_bonus or (jp and start is None):
            start = JP_BONUS_STARTS.get(item)
        bonuses[item] = item, start
    _label_releases(out["bonus"], bonuses, jp)
    for family, tiles in out.items():
        earlier = earlier_ids(family)
        for tile in tiles:
            if tile["id"] in earlier:
                tile["earlier"] = True
    if browse:
        import bunker_content  # noqa: PLC0415 - avoids circular import with bunker_content

        bunker_content.browse_info(out, runs, paid if isinstance(listed.get("paid"), list) else None, chapters, bonuses)
    return out


def _cards(possessions):
    """Costume and weapon cards for (type, id) pairs: portrait or icon, name, stars and the Archive page."""
    costumes, weapons = _records("costumes"), _records("weapons")
    costume_rows = {r["CostumeId"]: r for r in _table("Costume")}
    weapon_rows = {r["WeaponId"]: r for r in _table("Weapon")}
    characters = _names("characters")
    cards, seen = [], set()
    for kind, pid in possessions:
        if (kind, pid) in seen:
            continue
        seen.add((kind, pid))
        if kind == COSTUME and pid in costumes:
            asset, row = costumes[pid].get("costume_actor_asset_id"), costume_rows.get(pid, {})
            cards.append(
                {
                    "kind": "costume",
                    "id": pid,
                    "name": _plain(costumes[pid]["name"]),
                    "sub": characters.get(row.get("CharacterId"), ""),
                    "art": f"/decks/portrait/{pid}.png",
                    "link": f"/costume/{asset}" if asset else "",
                    "stars": (row.get("RarityType") or 0) // 10,
                }
            )
        elif kind == WEAPON and pid in weapons:
            row = weapon_rows.get(pid, {})
            cards.append(
                {
                    "kind": "weapon",
                    "id": pid,
                    "name": _plain(weapons[pid]["name"]),
                    "sub": t("pods.patcher.kind.weapon"),
                    "art": f"/decks/icon/weapon/{pid}.png",
                    "link": bunker_ui.entry("weapon", weapons[pid]),
                    "stars": (row.get("RarityType") or 0) // 10,
                }
            )
    return cards


def _shop_possessions(shop_ids):
    """(type, id) of everything the shops sell."""
    shops = {r["ShopId"]: r for r in _table("Shop")}
    cell_item = {r["ShopItemCellId"]: r["ShopItemId"] for r in _table("ShopItemCell")}
    groups = {}
    for r in _table("ShopItemCellGroup"):
        groups.setdefault(r["ShopItemCellGroupId"], []).append(r["ShopItemCellId"])
    contents = {}
    for r in _table("ShopItemContentPossession"):
        contents.setdefault(r["ShopItemId"], []).append((r["PossessionType"], r["PossessionId"]))
    found = []
    for shop in shop_ids:
        for cell in groups.get(shops.get(shop, {}).get("ShopItemCellGroupId"), []):
            found += contents.get(cell_item.get(cell), [])
    return found


def summon_medals(banners):
    """Use the same shared shards as the Archive, including summons without a direct shop link."""
    import bunker_content  # noqa: PLC0415 - avoids circular import with bunker_content

    medals = {r.get("ShopTransitionGachaId"): r.get("ConsumableItemId") for r in _table("GachaMedal")}
    for gacha, owner in SHARED_MEDALS.items():
        if owner in medals:
            medals.setdefault(gacha, medals[owner])
    for gacha, item in MEDAL_ITEMS.items():
        medals.setdefault(gacha, item)
    # Some shared medals only appear in the server's draw catalogue. Match
    # the artwork too so a cached row from another edition cannot replace one.
    draws = bunker_content.draw_catalogue()
    for banner in banners.values():
        gacha = banner.get("DestinationDomainId")
        draw = draws.get(str(gacha))
        if draw and draw["asset"] == banner.get("BannerAssetName") and draw["medal"]:
            medals.setdefault(gacha, draw["medal"])
    return medals


def summon_exchanges(cfg, chosen, *, include_event=True):
    """Open each chosen summon's actual medal shops, falling back to its preset slot when unknown."""
    homes = {i for i in chosen if i < SUMMON_KEY}
    if include_event:
        homes.update(ids(cfg, "GACHA_EVENT"))
    banners = {r["MomBannerId"]: r for r in _table("MomBanner") if r.get("MomBannerId") in homes}
    medals = summon_medals(banners)
    by_home = {i: medals.get(r.get("DestinationDomainId")) for i, r in banners.items()}
    selected = set(by_home.values())
    wanted = {i for i in chosen if i >= SUMMON_KEY}
    if wanted:
        selected.update(e["medal"] for e in extra_summons(cfg) or [] if e["key"] in wanted)
    selected -= {None, 0}
    shops = _medal_shops(selected)
    # Keep preset order for valid slots. A slot belonging to a different
    # currency (e.g. home 622) must not open a second, unrelated exchange.
    ordered = {}
    for home, slot in _shop_slots(cfg, "summons", "SHOPS_GACHA", homes):
        matches = shops.get(by_home.get(home))
        if not matches or slot in matches:
            ordered[slot] = None
    return [*ordered, *sorted(set().union(*shops.values()).difference(ordered))]


def _medal_shops(medals):
    """Index the selected currencies in a single pass, including shared exchanges."""
    if not medals:
        return {}
    items = {r["ShopItemId"]: r["PriceId"] for r in _table("ShopItem") if r.get("PriceType") == 1 and r.get("PriceId") in medals}
    cells = {r["ShopItemCellId"]: items[r["ShopItemId"]] for r in _table("ShopItemCell") if r.get("ShopItemId") in items}
    groups = {}
    for row in _table("ShopItemCellGroup"):
        if row.get("ShopItemCellId") in cells:
            groups.setdefault(row["ShopItemCellGroupId"], set()).add(cells[row["ShopItemCellId"]])
    shops = {}
    for row in _table("Shop"):
        for medal in groups.get(row.get("ShopItemCellGroupId"), ()):
            shops.setdefault(medal, set()).add(row["ShopId"])
    return shops


def _level(difficulty):
    names = {
        1: t("pods.patcher.level.normal"),
        2: t("pods.patcher.level.hard"),
        3: t("pods.patcher.level.very_hard"),
        4: t("pods.patcher.level.ex_hard"),
    }
    return names.get(difficulty) or t("pods.patcher.level.other", n=difficulty)


def _reward_kind(kind):
    """A first-clear reward's kind in words (PossessionType), or None for kinds the popup leaves out."""
    return {
        3: t("pods.patcher.reward.companion"),
        4: t("pods.patcher.reward.memoir"),
        6: t("pods.patcher.reward.item"),
        5: t("pods.patcher.reward.material"),
        13: t("pods.patcher.reward.key_item"),
    }.get(kind)


def _gems(kind):
    return {12: t("pods.patcher.reward.gems"), 11: t("pods.patcher.reward.paid_gems")}.get(kind)


# Match the game's model.PossessionType in server/internal/model/possession.go.
REWARD_NAMES = {3: "companions", 4: "parts", 6: "consumables", 5: "materials", 13: "important_items"}
GEM_KINDS = (12, 11)
REWARD_ORDER = {13: 0, 12: 1, 11: 2, 3: 3, 4: 4, 6: 5, 5: 6}


def quest_layout(entry, chapter, groups, sequences):
    """Read the chosen edition's layout, even when the installed base is an earlier copy."""
    group = chapter.get("EventQuestSequenceGroupId", 0)
    if "chapter" in entry:
        run = next(r for r in regional_editions()[entry["chapter"]] if r.key == entry["id"])
        if run.layout:
            return run.layout
        group %= COPY_STEP
    return [
        (g.get("DifficultyType"), sequences.get(g.get("EventQuestSequenceId"), ()))
        for g in sorted(groups.get(group, ()), key=lambda g: g.get("DifficultyType", 0))
    ]


def details(cfg, family, item):
    """What an item holds, for its popup: {"name", "art", "summary", "cards", "rewards"}."""
    rows = catalogue(cfg)[family]
    entry = next((e for e in rows if e["id"] == item), None)
    if entry is None:
        raise KeyError(item)
    out = {**entry, "summary": "", "cards": [], "rewards": []}
    if family == "summons":
        import bunker_content  # noqa: PLC0415 - avoids circular import with bunker_content

        shops = summon_exchanges(cfg, [item], include_event=False)
        out["cards"] = _cards(p for p in _shop_possessions(dict.fromkeys(shops)) if p[0] in (COSTUME, WEAPON))
        out.update(bunker_content.summon_info(entry, rows))
        return out
    base = entry.get("chapter", item)
    chapter = next((r for r in _table("EventQuestChapter") if r.get("EventQuestChapterId") == base), {})
    groups = {}
    for r in _table("EventQuestSequenceGroup"):
        groups.setdefault(r["EventQuestSequenceGroupId"], []).append(r)
    sequences = {}
    for r in _table("EventQuestSequence"):
        sequences.setdefault(r["EventQuestSequenceId"], []).append(r["QuestId"])
    quests = {r["QuestId"]: r for r in _table("Quest")}
    first = {}
    for r in _table("QuestFirstClearRewardGroup"):
        first.setdefault(r["QuestFirstClearRewardGroupId"], []).append(r)
    out["levels"], out["prizes"] = [], []
    levels, total, rewards = [], 0, {}
    for difficulty, found in quest_layout(entry, chapter, groups, sequences):
        total += len(found)
        level = _level(difficulty)
        levels.append(t("pods.patcher.level_count", level=level, n=len(found)))
        attempts = [quests.get(q, {}) for q in found]
        power = [q["RecommendedDeckPower"] for q in attempts if q.get("RecommendedDeckPower")]
        row = {"title": level, "n": len(found)}
        if power:
            row.update(low=min(power), high=max(power))
        if attempts and all(isinstance(q.get("Stamina"), int) for q in attempts):
            row["stamina"] = sum(q["Stamina"] for q in attempts)
        out["levels"].append(row)
        for quest in found:
            for reward in first.get(quests.get(quest, {}).get("QuestFirstClearRewardGroupId"), []):
                key = (reward["PossessionType"], reward["PossessionId"])
                rewards[key] = rewards.get(key, 0) + reward["Count"]
    if total:
        out["summary"] = t("pods.patcher.quests_summary", n=total, levels=", ".join(levels))
    possessions = [k for k in rewards if k[0] in (COSTUME, WEAPON)]
    if any(kind == 7 for kind, _ in rewards):
        enhanced = {r["CostumeEnhancedId"]: r["CostumeId"] for r in _table("CostumeEnhanced")}
        possessions += [(COSTUME, enhanced[i]) for k, i in rewards if k == 7 and i in enhanced]
    if family == "record":
        shops = [run["shop"] for run in entry.get("editions", ())] or paired_shops(cfg, "record", "SHOPS_EVENT", [item])
        possessions = [p for p in _shop_possessions(dict.fromkeys(shops)) if p[0] in (COSTUME, WEAPON)] + possessions
    out["cards"] = _cards(possessions)

    names = {kind: _names(source) for kind, source in REWARD_NAMES.items()}
    for (kind, pid), count in sorted(rewards.items(), key=lambda kv: (REWARD_ORDER.get(kv[0][0], 9), -kv[1])):
        if kind in GEM_KINDS:
            text = _gems(kind)
        elif _reward_kind(kind) and names[kind].get(pid):
            text = t("pods.patcher.reward.named", kind=_reward_kind(kind), name=_plain(names[kind][pid]))
        else:
            continue
        out["rewards"].append(t("pods.patcher.reward.count", reward=text, n=count) if count > 1 else text)
        family_name = {3: "companion", 4: "memoir", 6: "consumable", 5: "material", 13: "important"}.get(kind, "symbol")
        row = bunker_ui.names(family_name).get(pid, {}) if family_name != "symbol" else {}
        out["prizes"].append(
            {
                "name": text if kind in GEM_KINDS else _plain(names[kind][pid]),
                "family": family_name,
                "id": "gem" if kind in GEM_KINDS else pid,
                "link": bunker_ui.entry(family_name, row) if row else "",
                "n": count,
            }
        )
    out["rewards"] = out["rewards"][:6]
    return out
