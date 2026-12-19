"""Content patcher › Content: which summons, Record and Variation events and
Bonus quests are open, chosen per family (All, None) or one by one.

The patcher takes lists of IDs; the configuration (patcher/config.json) groups
them in sets: GACHA_PREM_1..5 are home-banner IDs (m_mom_banner), and
SHOPS_GACHA_n lists each of those summons' medal exchange in the same order;
EVENTS_REC_n are event chapters with their medal exchanges in SHOPS_EVENT_n,
also in order. The page's choices ("choices" below) are turned into those
lists here, so the configuration stays the one source of IDs.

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

import os
import re
import threading
from collections import OrderedDict
from pathlib import Path

import android_runtime as runtime
import bunker_text
from bunker_text import t
import pod_file_cache
from web import config

# (family, configuration prefix, number of sets)
FAMILIES = (("summons", "GACHA_PREM", 5), ("record", "EVENTS_REC", 5), ("variation", "EVENTS_VAR", 4), ("bonus", "EVENTS_BONUS", 4))
EVENTS = ("record", "variation", "bonus")
MODES = ("all", "none", "choose")
COSTUME, WEAPON = 1, 2
# The summons beyond the home banners: their key is SUMMON_KEY + summon id (summon ids stay under 10 million,
# MomBannerIds under 100,000). The server lists them in LIST_FILE and reads the choices from CHOICE_FILE.
SUMMON_KEY = 100_000_000
LIST_FILE, CHOICE_FILE = "summon-list.json", "content.json"
GACHA_DOMAIN = 1  # m_mom_banner.DestinationDomainType of a summon
FAR_FUTURE = 4_000_000_000_000  # a start this late (2096) is a placeholder: the server's "never" is 2099


def ids(cfg, key):
    """A configuration key's IDs in order ('1,2,10-20')."""
    from android_patcher import expand
    from patcher.patch_masterdata import parse_id_list
    return parse_id_list(expand(cfg, key)) if key in cfg else []


def members(cfg, family):
    """[(id, set number, place in the set)] of a family, in the configuration's order."""
    prefix, sets = next((p, n) for f, p, n in FAMILIES if f == family)
    return [(item, n, place) for n in range(1, sets + 1) for place, item in enumerate(ids(cfg, f"{prefix}_{n}"))]


def _save_dir():
    return config.GAME_DB_PATH.parent


def _server_list():
    """The server's LIST_FILE: {"summons": [...], "homes": [summon ids]}, or None until it has written it (as it starts)."""
    listed = pod_file_cache.read_json(_save_dir() / LIST_FILE)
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
        return (row.get("DestinationDomainType") == GACHA_DOMAIN and
                row.get("DestinationDomainId") == destination and row.get("BannerAssetName") == asset)

    if not matches(32, 34, "limited_34"):
        return {}
    rules = pod_file_cache.read_json(Path(__file__).with_name("japanese_campaigns.json"))
    if not rules:
        return {}
    listed = _server_list()
    offers = (listed or {}).get("japanese")
    result = {}
    for offer in rules:
        home, dest, asset = offer.get("home"), offer["id"], offer["asset"]
        if listed is not None and not any(isinstance(r, dict) and
                (r.get("home"), r.get("id"), r.get("asset")) == (home, dest, asset)
                for r in (offers if isinstance(offers, list) else [])):
            continue
        if not home or matches(home, dest, asset):
            result[home or SUMMON_KEY + dest] = dest
    return result


def home_summons(cfg, *, opening_all=False):
    """One selectable home per live banner. Preserve the original preset slots for paired shops.

    The presets predate some of the game's banners. Omitting those rows from a custom selection
    expires them, even if the player changed just one unrelated summon. Group reruns by the same
    art as the game's Premium tab, preferring the configured home, then the first real run.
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
        offered = {r["DestinationDomainId"] for r in banners.values()
                   if isinstance(r.get("DestinationDomainId"), int) and r["DestinationDomainId"] > 0}
    japanese = japanese_campaigns()
    permanent = set(ids(cfg, "GACHA_EVENT"))
    known = [banners[item] for item, _, _ in found if item in banners]
    links = {r.get("DestinationDomainId") for r in known}
    arts = {r.get("BannerAssetName") for r in known}
    for row in sorted(banners.values(), key=lambda r: (r.get("StartDatetime") or 0, r.get("MomBannerId") or 0)):
        item, link, art = row.get("MomBannerId"), row.get("DestinationDomainId"), row.get("BannerAssetName")
        if (row.get("DestinationDomainType") != GACHA_DOMAIN or link not in offered or link in links or item in permanent
                or not art or art in arts or not isinstance(item, int) or not 0 < item < SUMMON_KEY
                or (item in japanese and opening_all)
                or ((row.get("StartDatetime") or 0) >= FAR_FUTURE and item not in japanese)):
            continue
        found.append((item, 0, 0))
        links.add(link)
        arts.add(art)
    return found


def all_home_ids(cfg):
    """Keep the preset order (including parked rows) and include the server's other live homes."""
    from android_patcher import expand
    # Keep the verified regional order before the first server start and
    # when switching out of replay. Custom configurations use the live picker.
    import patcher
    from android_patcher import original_banners, _regional_banners
    original = original_banners()
    if original:
        stock = _regional_banners(pod_file_cache.read_json(Path(patcher.__file__).with_name("config.json")))
        if all(ids(cfg, key) == ids(stock, key) for key in ("GACHA_PREM_ALL", "GACHA_EVENT")):
            return ", ".join(map(str, original[1][:-len(ids(stock, "GACHA_EVENT"))]))
    extra = [str(item) for item, group, _ in home_summons(cfg, opening_all=True) if not group]
    return ", ".join([expand(cfg, "GACHA_PREM_ALL"), *extra])


def extra_summons(cfg):
    """[{"key", "id", "asset", "medal", "start"}]: the summons beyond the home banners the server listed (LIST_FILE),
    in its order, but those a home banner covers: its own summon, a rerun on its art (one summon per art is
    listed), and a paid-only twin of a summon the configuration never opens (the patcher keeps it closed).
    None until the server has listed them."""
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
        if gacha in gachas or asset in arts or (follows and follows not in gachas):
            continue
        medal = item.get("medal") if isinstance(item.get("medal"), int) else 0
        start = item.get("start") if isinstance(item.get("start"), int) else None
        out.append({"key": SUMMON_KEY + gacha, "id": gacha, "asset": asset, "medal": medal, "start": start})
    return out


def keys(cfg, family):
    """Every item a family's choices can hold: the configuration's, then for summons the server's others
    (None for those while the server has not listed them)."""
    if family == "summons":
        extra = extra_summons(cfg)
        return [item for item, _, _ in home_summons(cfg)] + [e["key"] for e in extra] if extra is not None else None
    return [item for item, _, _ in members(cfg, family)]


def server_choice(choices, cfg):
    """What content.json tells the server: the summons mode, and the summons open with None or Choose (the
    chosen ones, the event summon's and the chosen home banners' summons, which the server leaves to the patcher
    unless it added them under a home banner's summon id)."""
    summons = choices.get("summons") if isinstance(choices.get("summons"), dict) else {}
    mode = summons.get("mode") if summons.get("mode") in MODES else "all"
    chosen = [i for i in summons.get("ids") or [] if isinstance(i, int)] if mode == "choose" else []
    homes = {*(i for i in chosen if i < SUMMON_KEY), *ids(cfg, "GACHA_EVENT")}
    gachas = {r.get("DestinationDomainId") for r in _table("MomBanner")
              if r.get("MomBannerId") in homes and r.get("DestinationDomainType") == GACHA_DOMAIN}
    gachas |= {i - SUMMON_KEY for i in chosen if i >= SUMMON_KEY}
    selection = {"mode": mode, "open": sorted(g for g in gachas if isinstance(g, int))}
    optional = japanese_campaigns()
    requested = sorted({optional[i] for i in chosen if i in optional})
    if requested:
        selection["japanese"] = requested
    return {"summons": selection}


def publish(choices, cfg):
    """Writes content.json for the game data the choices made (as normal() left them, and as they are kept:
    a summon the server has not listed yet stays chosen), or removes it (None: the game data is not Content's:
    a preset, the calendar, a restored copy)."""
    path = _save_dir() / CHOICE_FILE
    if not isinstance(choices, dict):
        path.unlink(missing_ok=True)
        return
    runtime.write_json(path, server_choice(choices, cfg))


def everything():
    return {**{f: {"mode": "all", "ids": []} for f, _, _ in FAMILIES}, "shops": {"summons": True, "record": True}}


def story_only():
    return {**{f: {"mode": "none", "ids": []} for f, _, _ in FAMILIES}, "shops": {"summons": True, "record": True}}


def normal(choices, cfg):
    """choices as saved: known families and modes, IDs that belong to the family; "choose" with nothing is "none".
    A summon beyond the home banners stays chosen while the server's list is missing (it cannot be checked)."""
    if not isinstance(choices, dict):
        raise ValueError(t("pods.patcher.not_object"))
    out = {}
    for family, _, _ in FAMILIES:
        entry = choices.get(family) if isinstance(choices.get(family), dict) else {}
        mode = entry.get("mode") if entry.get("mode") in MODES else "all"
        listed = keys(cfg, family)
        known = set(listed) if listed is not None else {item for item, _, _ in members(cfg, family)}
        if listed is None and family == "summons":
            # On update the patcher may run before the server has rebuilt summon-list.json.
            known.update(japanese_campaigns())
            known.update(r.get("MomBannerId") for r in _table("MomBanner")
                         if r.get("DestinationDomainType") == GACHA_DOMAIN and r.get("BannerAssetName")
                         and (r.get("StartDatetime") or 0) < FAR_FUTURE)
        unlisted = lambda i: listed is None and family == "summons" and SUMMON_KEY < i < 2 * SUMMON_KEY
        chosen = sorted({int(i) for i in entry.get("ids") or [] if isinstance(i, (int, str)) and str(i).isdigit()
                         and (int(i) in known or unlisted(int(i)))})
        if mode == "choose" and not chosen:
            mode = "none"
        # "Everything" never opts into a JP only summon. Selecting all
        # ordinary entries can still be stored as All, even after this upgrade.
        optional = set(japanese_campaigns()) if family == "summons" else set()
        if (mode == "choose" and not optional.intersection(chosen) and known - optional <= set(chosen)
                and (listed is not None or not any(map(unlisted, chosen)))):
            mode, chosen = "all", []
        out[family] = {"mode": mode, "ids": chosen if mode == "choose" else []}
    shops = choices.get("shops") if isinstance(choices.get("shops"), dict) else {}
    out["shops"] = {"summons": shops.get("summons", True) is not False, "record": shops.get("record", True) is not False}
    return out


def from_preset(preset, cfg):
    """The choices that build the same lists as an older preset ("Full", "Gacha_3"; android_patcher.arguments).
    Every preset but a summon split kept all summons open; only the summon presets opened their exchanges."""
    from android_patcher import PRESETS, SPLITS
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
        choices[key] = {"mode": "choose", "ids": [i for i, n, _ in members(cfg, key) if n == int(index)]} if index else {"mode": "all", "ids": []}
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
    """{family: (open, total)}"""
    out = {}
    for family, _, _ in FAMILIES:
        listed = keys(cfg, family)
        total = len(listed if listed is not None else members(cfg, family))
        mode = choices[family]["mode"]
        default = total
        if family == "summons" and listed is not None:
            default -= len(set(listed).intersection(japanese_campaigns()))
        out[family] = (default if mode == "all" else 0 if mode == "none" else len(choices[family]["ids"]), total)
    return out


def arguments(choices, cfg):
    """The patcher's arguments for choices (normal()); the same shape as android_patcher.arguments."""
    from android_patcher import expand, medal_exchanges, permanent_chapters
    get = lambda key: expand(cfg, key)
    join = lambda *parts: ", ".join(p for p in parts if p)
    listed = lambda numbers: ", ".join(str(n) for n in numbers)
    events = get("EVENTS_MAIN")
    for family, prefix, _ in FAMILIES[1:]:
        mode = choices[family]["mode"]
        if mode == "all":
            events = join(events, get(prefix + "_ALL"))
        elif mode == "choose":
            events = join(events, listed(choices[family]["ids"]))
    summons = choices["summons"]["mode"]
    homes = [i for i in choices["summons"]["ids"] if i < SUMMON_KEY]  # the others are the server's (publish)
    # Adding a JP only summon to Everything must also keep the extra
    # medal exchanges and the original preset order, including reruns.
    full = summons == "all"
    if summons == "choose":
        selected = set(choices["summons"]["ids"])
        optional = set(japanese_campaigns())
        known = keys(cfg, "summons") if selected & optional else None
        if known is not None and set(known) - optional <= selected:
            full = True
            homes = [i for i in homes if i in optional]
    banners = join(all_home_ids(cfg) if full else listed(homes) if summons == "choose" else "",
                   get("GACHA_EVENT"), listed(homes) if full and summons == "choose" else "")
    shops = join(get("SHOPS_MAIN"), get("SHOPS_EXTRA"))
    if choices["shops"]["summons"] and summons != "none":
        if full:
            shops = join(shops, get("SHOPS_GACHA_ALL"))
        else:
            # Only the chosen summons' exchanges, and the event summon's: each one's paired shop and the
            # shops selling for its medal or shard (a rerun or a multi-step gives the same one).
            shops = join(shops, listed(paired_shops(cfg, "summons", "SHOPS_GACHA", choices["summons"]["ids"])),
                         listed(summon_exchanges(cfg, choices["summons"]["ids"])))
        if full:
            # Lunar Tear opens more summons than the configuration lists (weekly ones, multi-steps): a summon
            # gives its shard only while its exchange is open (android_patcher.medal_exchanges).
            shops = join(shops, listed(medal_exchanges()))
    record = choices["record"]["mode"]
    if choices["shops"]["record"] and record != "none":
        shops = join(shops, get("SHOPS_EVENT_ALL") if record == "all" else listed(paired_shops(cfg, "record", "SHOPS_EVENT", choices["record"]["ids"])))
    permanent = permanent_chapters()
    if permanent:
        events = join(events, listed(permanent))
    return ["--event-quests", events, "--banners", banners, "--premium-shops", get("SHOP_PREM"), "--exchange-shops", shops,
            "--exclude-consumables", get("CONSUMABLES_ALL"), "--rewrite-shop-content", join(get("SHOPCONTENT_COMP"), get("SHOPCONTENT_MEDAL")),
            "--rewrite-shop-count", get("SHOPCOUNT"), "--rewrite-shop-type", get("SHOPTYPE")]


def paired_shops(cfg, family, prefix, chosen):
    """The shops listed in the same place as the chosen items (SHOPS_GACHA_n with GACHA_PREM_n, SHOPS_EVENT_n with EVENTS_REC_n)."""
    wanted = set(chosen)
    found = []
    for item, n, place in members(cfg, family):
        shops = ids(cfg, f"{prefix}_{n}")
        if item in wanted and place < len(shops):
            found.append(shops[place])
    return found


# ---- What the page shows ------------------------------------------------------------------------

def _table(name):
    rows = pod_file_cache.read_json(config.MASTERDATA_DIR / f"EntityM{name}Table.json", [])
    return [r for r in rows or [] if isinstance(r, dict)]


def _records(kind):
    data = pod_file_cache.read_json(config.NAMES_DIR / f"{kind}.json", {}) or {}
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
    label = name[name.find("(") + 1:name.rfind(")")] if "(" in name else re.sub(r" Medal$", "", name)
    return label if "summon" in label.lower() else f"{label} Summons"


def _summon_titles():
    """The Archive's summon titles (archive/summon_titles.json), read as UTF-8 on every system."""
    data = pod_file_cache.read_json(Path(__file__).with_name("archive") / "summon_titles.json", {})
    return data if isinstance(data, dict) else {}


def _game_titles():
    """The game text's summon titles ({"gacha.title.<art>": title}), as prepare_data keeps them beside the names
    (names/gacha_titles.json); until it has, read from the game's text; {} without either."""
    kept = pod_file_cache.read_json(config.NAMES_DIR / runtime.GAME_TITLES)
    if isinstance(kept, dict) and kept:
        return {k: v for k, v in kept.items() if isinstance(k, str) and isinstance(v, str)}
    try:
        from tools import extract_names
        from archive.regions import game_text
        text_root = game_text(config.REVISIONS_DIR, extract_names)
        extract_names.invalidate_bundle_entries(text_root, "gacha_title", [""])
        return extract_names.load_bundle_entries(text_root, "gacha_title", [""])
    except (Exception, SystemExit):  # resolve_text_root exits when there is no text
        return {}


def _told_apart(tiles, runs, paid):
    """Summons that share a name (a paid-only twin the game text names as its regular summon, the weekly summons,
    reruns) are told apart: a paid-only one beside others by its paid gems, then each by the month it first ran,
    or its day where the month is shared too, or its summon number where no date tells them apart.
    runs: tile id -> (summon id, when it first ran); paid: the summon ids that take paid gems only."""
    from collections import Counter
    from archive.schedule import LAUNCH, day, month_short
    from archive.words import said  # the Archive's dates are references, put in words here

    def start(tile):
        at = runs[tile["id"]][1]
        return at if isinstance(at, int) and LAUNCH <= at < FAR_FUTURE else None

    def unique(group, label):
        labels = [said(label(start(tile))) if start(tile) else "" for tile in group]
        shared = Counter(labels)
        return [x if x and shared[x] == 1 else "" for x in labels]

    def split(tiles):
        groups = {}
        for tile in tiles:
            groups.setdefault(tile["name"], []).append(tile)
        return [group for group in groups.values() if len(group) > 1]

    for group in split(tiles):
        if len({runs[tile["id"]][0] in paid for tile in group}) > 1 and "paid" not in group[0]["name"].lower():
            for tile in group:
                if runs[tile["id"]][0] in paid:
                    tile["name"] += " · " + t("archive.schedule.paid_gems")
    for group in split(tiles):
        for tile, by_month, by_day in zip(group, unique(group, month_short), unique(group, day)):
            tile["name"] += " · " + (by_month or by_day or t("pods.patcher.summon_numbered", n=runs[tile["id"]][0]))


_catalogue_lock = threading.Lock()
_catalogue_cache: dict = OrderedDict()
_CATALOGUE_MAX = 8
_CATALOGUE_NAMES = ("gacha_banners", "consumables", "event_quests")
_CATALOGUE_TABLES = ("MomBanner", "GachaMedal", "EventQuestChapter", "EventQuestSequence", "EventQuestSequenceGroup")


def _file_version(path: Path):
    return pod_file_cache.version(path)


def _remember(cache: OrderedDict, key, value, limit: int = 64) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > limit:
        cache.popitem(last=False)


_game_text_cache_lock = threading.Lock()
_game_text_topology: OrderedDict = OrderedDict()
_game_text_files_cache: OrderedDict = OrderedDict()
_game_text_candidates: OrderedDict = OrderedDict()


def _shallow_dir_key(directory: Path):
    """Names and metadata of one directory's direct children (no recursion)."""
    entries = [("", _file_version(directory))]
    try:
        with os.scandir(directory) as scan:
            children = sorted((entry.name, Path(entry.path)) for entry in scan)
    except (OSError, RuntimeError):
        children = []
    for name, path in children:
        entries.append((name, _file_version(path)))
    return tuple(entries)


def _game_text_child_dirs(root: Path):
    """Top-level child directories of a text root, reused while root metadata is unchanged."""
    key = (os.fspath(root), _file_version(root))
    with _game_text_cache_lock:
        cached = _game_text_topology.get(key)
        if cached is not None:
            _game_text_topology.move_to_end(key)
            return cached
    children = []
    try:
        with os.scandir(root) as scan:
            for entry in scan:
                try:
                    is_dir = entry.is_dir(follow_symlinks=True)
                except (OSError, RuntimeError):
                    is_dir = False
                if is_dir:
                    children.append(Path(entry.path))
    except (OSError, RuntimeError):
        children = []
    result = tuple(sorted(children, key=lambda path: path.name))
    with _game_text_cache_lock:
        _remember(_game_text_topology, key, result)
    return result


def _game_text_dir_files(directory: Path, version):
    key = (os.fspath(directory), version)
    with _game_text_cache_lock:
        cached = _game_text_files_cache.get(key)
        if cached is not None:
            _game_text_files_cache.move_to_end(key)
            return cached
    names = []
    if version is not None:
        try:
            with os.scandir(directory) as scan:
                names = sorted(entry.name for entry in scan if entry.name.endswith(".assetbundle"))
        except (OSError, RuntimeError):
            names = []
    result = tuple(names)
    with _game_text_cache_lock:
        _remember(_game_text_files_cache, key, result)
    return result


def _game_text_bundle_root(root: Path):
    entries = [("bundle", _file_version(root / "gacha_title.assetbundle"))]
    directory = root / "gacha_title"
    directory_version = _file_version(directory)
    entries.append(("dir", directory_version))
    for name in _game_text_dir_files(directory, directory_version):
        entries.append((name, _file_version(directory / name)))
    return tuple(entries)


def _game_text_key():
    """Shallow snapshot of the game-text inputs used when gacha_titles.json is absent/empty.

    Directory topology and bundle-file name lists are cached under the directory
    metadata they came from; warm keys only stat the revision/text roots, direct
    child directories and the few exact gacha_title files (no bundle walk)."""
    try:
        from archive.regions import game_text
        revisions = Path(config.REVISIONS_DIR)
    except (AttributeError, TypeError):
        return ()
    entries = [("revisions", _file_version(revisions)), ("zero", _file_version(revisions / "0"))]
    for platform in ("", "android", "ios"):
        base = revisions / "0" / platform / "assetbundle" if platform else revisions / "0" / "assetbundle"
        entries.extend((f"{platform}:assetbundle", _file_version(base), f"{platform}:text", _file_version(base / "text")))
        for language in ("en", "ja", "ko"):
            entries.append((f"{platform}:{language}", _file_version(base / "text" / language)))
    try:
        from tools import extract_names
        root = Path(game_text(revisions, extract_names))
    except (Exception, SystemExit):
        return tuple(entries)
    entries.append(("root", _file_version(root)))
    children = _game_text_child_dirs(root)
    child_versions = tuple((child.name, _file_version(child)) for child in children)
    entries.append(("children", child_versions))
    candidate_roots = [root, root / "possession"]
    for child, (_, child_version) in zip(children, child_versions):
        key = (os.fspath(child), child_version)
        with _game_text_cache_lock:
            cached = _game_text_candidates.get(key)
            if cached is not None:
                _game_text_candidates.move_to_end(key)
        if cached is None:
            try:
                is_candidate = (child / "gacha_title.assetbundle").is_file() or (child / "gacha_title").is_dir()
            except (OSError, RuntimeError):
                is_candidate = False
            with _game_text_cache_lock:
                _remember(_game_text_candidates, key, is_candidate, limit=256)
            cached = is_candidate
        if cached:
            candidate_roots.append(child)
    seen = set()
    for candidate in candidate_roots:
        text = os.fspath(candidate)
        if text in seen:
            continue
        seen.add(text)
        entries.append((text, _game_text_bundle_root(candidate)))
    return tuple(entries)


def _optional_art_assets(optional) -> set[str]:
    assets: set[str] = set()
    if not optional:
        return assets
    dests = {value for value in optional.values() if isinstance(value, int)}
    rules = pod_file_cache.read_json(Path(__file__).with_name("japanese_campaigns.json"))
    if isinstance(rules, list):
        for offer in rules:
            if isinstance(offer, dict) and isinstance(offer.get("id"), int) and offer["id"] in dests \
                    and isinstance(offer.get("asset"), str):
                assets.add(offer["asset"])
    listed = _server_list() or {}
    for offer in listed.get("japanese") or []:
        if not isinstance(offer, dict) or not isinstance(offer.get("asset"), str):
            continue
        offer_id, offer_home = offer.get("id"), offer.get("home")
        if (isinstance(offer_id, int) and offer_id in dests) or (isinstance(offer_home, int) and offer_home in optional):
            assets.add(offer["asset"])
    for item in listed.get("summons") or []:
        if isinstance(item, dict) and isinstance(item.get("id"), int) and SUMMON_KEY + item["id"] in optional \
                and isinstance(item.get("asset"), str):
            assets.add(item["asset"])
    for row in _table("MomBanner"):
        banner_id = row.get("MomBannerId") if isinstance(row, dict) else None
        if isinstance(banner_id, int) and banner_id in optional and isinstance(row.get("BannerAssetName"), str):
            assets.add(row["BannerAssetName"])
    return assets


def _art_key(optional):
    """Shallow snapshots of the banner art and campaign-thumb inputs for actual optional rows."""
    assets = _optional_art_assets(optional)
    try:
        from android_archive import revision_root
        asset_parent = Path(config.ASSETS_DIR).parent
        revision = revision_root(asset_parent)
    except (AttributeError, TypeError):
        return ()
    root = revision / "assetbundle"
    entries = [
        ("assets", _file_version(asset_parent / "assets")),
        ("revisions", _shallow_dir_key(asset_parent / "assets" / "revisions")),
        ("revision", _shallow_dir_key(revision)),
        ("root", _file_version(root)),
        ("ui", _file_version(root / "ui")),
        ("gacha", _file_version(root / "ui" / "gacha")),
    ]
    for language in ("en", "ja", "ko"):
        language_dir = root / "ui" / "gacha" / language
        entries.append((language, _file_version(language_dir)))
        for asset in sorted(assets):
            for name in ("mom_banner.assetbundle", "banner.assetbundle"):
                entries.append((f"{language}:{asset}:{name}", _file_version(language_dir / asset / name)))
    campaign_art = Path(__file__).with_name("campaign_art")
    entries.append(("campaign-art", _shallow_dir_key(campaign_art)))
    for asset in sorted(assets):
        entries.append((f"campaign-thumb:{asset}", _file_version(campaign_art / (asset + ".png"))))
    return tuple(entries)


def _art_functions():
    try:
        import android_calendar
        return android_calendar.available_banners, android_calendar.campaign_thumb
    except (AttributeError, ImportError, SystemExit):
        return ()


def _game_text_functions():
    try:
        from tools import extract_names
        from archive.regions import game_text
        return extract_names.load_bundle_entries, game_text
    except (AttributeError, ImportError, SystemExit):
        return ()


def _catalogue_key(cfg, browse: bool):
    cfg_hash = pod_file_cache.stable_value_hash(cfg)
    paths = [Path(__file__).with_name("japanese_campaigns.json"),
             Path(__file__).with_name("archive") / "summon_titles.json",
             config.NAMES_DIR / runtime.GAME_TITLES,
             _save_dir() / LIST_FILE]
    paths += [config.NAMES_DIR / f"{kind}.json" for kind in _CATALOGUE_NAMES]
    paths += [config.MASTERDATA_DIR / f"EntityM{name}Table.json" for name in _CATALOGUE_TABLES]
    try:
        paths.append(Path(config.ASSETS_DIR))
    except (AttributeError, TypeError):
        pass
    kept = pod_file_cache.read_json(config.NAMES_DIR / runtime.GAME_TITLES)
    game_text_key = None if isinstance(kept, dict) and kept else (_game_text_key(), _game_text_functions())
    optional = japanese_campaigns() if browse else None
    art_key = (_art_key(optional), _art_functions()) if optional else None
    return (
        bool(browse), cfg_hash, bunker_text.language(), bunker_text.revision(),
        tuple(pod_file_cache.file_key(path) for path in paths),
        game_text_key, art_key,
        _game_titles, _names, _table, _server_list,
        japanese_campaigns, home_summons, extra_summons, summon_medals,
    )


def catalogue(cfg, *, browse=False):
    """{family: [{"id", "name", "art"}]} in the configuration's order; art is a bundle path for the timeline's art route."""
    key = _catalogue_key(cfg, browse)
    with _catalogue_lock:
        if key in _catalogue_cache:
            _catalogue_cache.move_to_end(key)
            return _catalogue_cache[key]
    out = _build_catalogue(cfg, browse=browse)
    with _catalogue_lock:
        _catalogue_cache[key] = out
        _catalogue_cache.move_to_end(key)
        while len(_catalogue_cache) > _CATALOGUE_MAX:
            _catalogue_cache.popitem(last=False)
    return out


def _build_catalogue(cfg, *, browse=False):
    from archive.schedule import event_title

    titles = _summon_titles()
    FIXED_TITLES, ART_TITLES = titles.get("fixed", {}), titles.get("art", {})
    banners = {r["MomBannerId"]: r for r in _table("MomBanner")}
    banner_names, item_names = _names("gacha_banners"), _names("consumables")
    medals = summon_medals()
    game_titles = _game_titles()

    def summon_name(gacha, asset, banner_name, medal_item):
        # As the Archive's summon_title: the fixed title where the game text has another summon's (the two Abstract
        # Ruler summons are swapped) or none, then the game text by the summon's art, so a paid-only twin is not
        # named by the shard it shares with its regular summon.
        keys = [asset] if asset else []
        keys += [f"limited_{gacha}", f"limited_{gacha:02d}"] if isinstance(gacha, int) and gacha > 0 else []
        game = next((v for v in (game_titles.get("gacha.title." + k) for k in keys) if v and v != "-"), "")
        return (FIXED_TITLES.get(asset) or game or banner_name or ART_TITLES.get(asset)
                or _shard_title(item_names.get(medal_item)) or t("pods.patcher.summon_numbered", n=gacha))

    out = {"summons": []}
    runs = {}  # tile id -> (summon id, when it first ran), to tell apart summons of the same name
    for item, _, _ in home_summons(cfg):
        row = banners.get(item, {})
        asset, gacha = row.get("BannerAssetName") or "", row.get("DestinationDomainId")
        name = summon_name(gacha or item, asset, banner_names.get(item), medals.get(gacha))
        runs[item] = (gacha or item, row.get("StartDatetime"))
        out["summons"].append({"id": item, "name": _plain(name), "ref": f"/schedule/summon/{gacha}" if gacha else "",
                               "art": f"ui/gacha/en/{asset}/mom_banner.assetbundle" if asset else ""})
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
        out["summons"].append({"id": extra["key"], "name": _plain(name), "ref": f"/schedule/summon/{gacha}" if gacha else "",
                               "art": f"ui/gacha/en/{asset}/mom_banner.assetbundle" if asset else ""})
    listed = _server_list() or {}
    paid = {i for i in listed.get("paid") or [] if isinstance(i, int)}
    _told_apart(out["summons"], runs, paid)
    optional = japanese_campaigns()
    if optional:
        if browse:
            from android_calendar import available_banners, campaign_thumb
            available = available_banners()
        rules = pod_file_cache.read_json(Path(__file__).with_name("japanese_campaigns.json"))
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
                runs[row["id"]] = (dest, None)
    chapters = {r["EventQuestChapterId"]: r for r in _table("EventQuestChapter")}
    event_names = _names("event_quests")
    for family in EVENTS:
        out[family] = []
        for item, _, _ in members(cfg, family):
            banner = chapters.get(item, {}).get("BannerAssetId")
            name = _plain(event_names.get(item)) or t("pods.patcher.kind.event") + f" #{item}"
            row = {"id": item, "ref": f"/schedule/event/{item}", "name": event_title(name),
                   "art": f"ui/quest/en/banner/event_banner_{banner:03d}.assetbundle" if banner else ""}
            if browse and row["name"] != name:
                row["alias"] = name
            out[family].append(row)
    if browse:
        import bunker_content
        bunker_content.browse_info(out, runs, paid if isinstance(listed.get("paid"), list) else None, chapters)
    return out


def _cards(possessions):
    """Costume and weapon cards for (type, id) pairs: portrait or icon, name, stars and the Archive page."""
    from bunker_ui import entry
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
            cards.append({"kind": "costume", "id": pid, "name": costumes[pid]["name"], "sub": characters.get(row.get("CharacterId"), ""),
                          "art": f"/decks/portrait/{pid}.png", "link": f"/costume/{asset}" if asset else "", "stars": (row.get("RarityType") or 0) // 10})
        elif kind == WEAPON and pid in weapons:
            row = weapon_rows.get(pid, {})
            cards.append({"kind": "weapon", "id": pid, "name": weapons[pid]["name"], "sub": t("pods.patcher.kind.weapon"),
                          "art": f"/decks/icon/weapon/{pid}.png", "link": entry("weapon", weapons[pid]),
                          "stars": (row.get("RarityType") or 0) // 10})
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


def summon_medals():
    """Use the same shared shards as the Archive, including summons without a direct shop link."""
    from archive.schedule import MEDAL_ITEMS, SHARED_MEDALS
    medals = {r.get("ShopTransitionGachaId"): r.get("ConsumableItemId") for r in _table("GachaMedal")}
    for gacha, owner in SHARED_MEDALS.items():
        if owner in medals:
            medals.setdefault(gacha, medals[owner])
    for gacha, item in MEDAL_ITEMS.items():
        medals.setdefault(gacha, item)
    return medals


def summon_shops(item):
    """The medal exchanges a summon's shard buys in (its home banner's summon, m_gacha_medal)."""
    banner = next((r for r in _table("MomBanner") if r.get("MomBannerId") == item), {})
    medal = summon_medals().get(banner.get("DestinationDomainId"))
    return medal_shops(medal)


def summon_exchanges(cfg, chosen):
    """The exchanges selling for the medals and shards of the chosen summons (home banners and the server's
    others) and of the event summon, which is always open."""
    homes = {*(i for i in chosen if i < SUMMON_KEY), *ids(cfg, "GACHA_EVENT")}
    gachas = {r.get("DestinationDomainId") for r in _table("MomBanner") if r.get("MomBannerId") in homes}
    medals = {m for g, m in summon_medals().items() if g in gachas}
    wanted = {i for i in chosen if i >= SUMMON_KEY}
    if wanted:
        medals |= {e["medal"] for e in extra_summons(cfg) or [] if e["key"] in wanted}
    medals -= {None, 0}
    if not medals:
        return []
    items = {r["ShopItemId"] for r in _table("ShopItem") if r.get("PriceType") == 1 and r.get("PriceId") in medals}
    cells = {r["ShopItemCellId"] for r in _table("ShopItemCell") if r.get("ShopItemId") in items}
    groups = {r["ShopItemCellGroupId"] for r in _table("ShopItemCellGroup") if r.get("ShopItemCellId") in cells}
    return sorted(r["ShopId"] for r in _table("Shop") if r.get("ShopItemCellGroupId") in groups and isinstance(r.get("ShopId"), int))


def medal_shops(medal):
    """The exchanges selling for a medal (its consumable item)."""
    if not medal:
        return []
    items ={r["ShopItemId"] for r in _table("ShopItem") if r.get("PriceType") == 1 and r.get("PriceId") == medal}
    cells = {r["ShopItemCellId"] for r in _table("ShopItemCell") if r.get("ShopItemId") in items}
    groups = {r["ShopItemCellGroupId"] for r in _table("ShopItemCellGroup") if r.get("ShopItemCellId") in cells}
    return sorted(r["ShopId"] for r in _table("Shop") if r.get("ShopItemCellGroupId") in groups)


def _level(difficulty):
    names = {1: t("pods.patcher.level.normal"), 2: t("pods.patcher.level.hard"),
             3: t("pods.patcher.level.very_hard"), 4: t("pods.patcher.level.ex_hard")}
    return names.get(difficulty) or t("pods.patcher.level.other", n=difficulty)


def _reward_kind(kind):
    """A first-clear reward's kind in words (PossessionType), or None for kinds the popup leaves out."""
    return {3: t("pods.patcher.reward.companion"), 4: t("pods.patcher.reward.memoir"), 6: t("pods.patcher.reward.item"),
            5: t("pods.patcher.reward.material"), 13: t("pods.patcher.reward.key_item")}.get(kind)


def _gems(kind):
    return {12: t("pods.patcher.reward.gems"), 11: t("pods.patcher.reward.paid_gems")}.get(kind)


# Match the game's model.PossessionType in server/internal/model/possession.go.
REWARD_NAMES = {3: "companions", 4: "parts", 6: "consumables", 5: "materials", 13: "important_items"}
GEM_KINDS = (12, 11)
REWARD_ORDER = {13: 0, 12: 1, 11: 2, 3: 3, 4: 4, 6: 5, 5: 6}


def details(cfg, family, item):
    """What an item holds, for its popup: {"name", "art", "summary", "cards", "rewards"}."""
    rows = catalogue(cfg)[family]
    entry = next((e for e in rows if e["id"] == item), None)
    if entry is None:
        raise KeyError(item)
    out = {**entry, "summary": "", "cards": [], "rewards": []}
    if family == "summons":
        import bunker_content
        if item >= SUMMON_KEY:
            medal = next((e["medal"] for e in extra_summons(cfg) or [] if e["key"] == item), 0)
            shops = medal_shops(medal)
        else:
            shops = summon_shops(item) + paired_shops(cfg, "summons", "SHOPS_GACHA", [item])
        out["cards"] = _cards(p for p in _shop_possessions(dict.fromkeys(shops)) if p[0] in (COSTUME, WEAPON))
        out.update(bunker_content.summon_info(entry, rows))
        return out
    chapter = next((r for r in _table("EventQuestChapter") if r.get("EventQuestChapterId") == item), {})
    groups = [r for r in _table("EventQuestSequenceGroup") if r.get("EventQuestSequenceGroupId") == chapter.get("EventQuestSequenceGroupId")]
    sequences = {}
    for r in _table("EventQuestSequence"):
        sequences.setdefault(r["EventQuestSequenceId"], []).append(r["QuestId"])
    quests = {r["QuestId"]: r for r in _table("Quest")}
    first = {}
    for r in _table("QuestFirstClearRewardGroup"):
        first.setdefault(r["QuestFirstClearRewardGroupId"], []).append(r)
    out["levels"], out["prizes"] = [], []
    levels, total, rewards = [], 0, {}
    for group in sorted(groups, key=lambda g: g["DifficultyType"]):
        found = sequences.get(group["EventQuestSequenceId"], [])
        total += len(found)
        level = _level(group["DifficultyType"])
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
        possessions = [p for p in _shop_possessions(paired_shops(cfg, "record", "SHOPS_EVENT", [item])) if p[0] in (COSTUME, WEAPON)] + possessions
    out["cards"] = _cards(possessions)
    from bunker_ui import entry as archive_entry, names as archive_names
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
        row = archive_names(family_name).get(pid, {}) if family_name != "symbol" else {}
        out["prizes"].append({"name": text if kind in GEM_KINDS else _plain(names[kind][pid]),
                              "family": family_name, "id": "gem" if kind in GEM_KINDS else pid,
                              "link": archive_entry(family_name, row) if row else "", "n": count})
    out["rewards"] = out["rewards"][:6]
    return out
