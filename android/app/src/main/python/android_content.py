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
"""
from __future__ import annotations

import re
from pathlib import Path

import android_runtime as runtime
from bunker_text import t
from web import config

# (family, configuration prefix, number of sets)
FAMILIES = (("summons", "GACHA_PREM", 5), ("record", "EVENTS_REC", 5), ("variation", "EVENTS_VAR", 4), ("bonus", "EVENTS_BONUS", 4))
EVENTS = ("record", "variation", "bonus")
MODES = ("all", "none", "choose")
COSTUME, WEAPON = 1, 2


def ids(cfg, key):
    """A configuration key's IDs in order ('1,2,10-20')."""
    from android_patcher import expand
    from patcher.patch_masterdata import parse_id_list
    return parse_id_list(expand(cfg, key)) if key in cfg else []


def members(cfg, family):
    """[(id, set number, place in the set)] of a family, in the configuration's order."""
    prefix, sets = next((p, n) for f, p, n in FAMILIES if f == family)
    return [(item, n, place) for n in range(1, sets + 1) for place, item in enumerate(ids(cfg, f"{prefix}_{n}"))]


def everything():
    return {**{f: {"mode": "all", "ids": []} for f, _, _ in FAMILIES}, "shops": {"summons": True, "record": True}}


def story_only():
    return {**{f: {"mode": "none", "ids": []} for f, _, _ in FAMILIES}, "shops": {"summons": True, "record": True}}


def normal(choices, cfg):
    """choices as saved: known families and modes, IDs that belong to the family; "choose" with nothing is "none"."""
    if not isinstance(choices, dict):
        raise ValueError(t("pods.patcher.not_object"))
    out = {}
    for family, _, _ in FAMILIES:
        entry = choices.get(family) if isinstance(choices.get(family), dict) else {}
        mode = entry.get("mode") if entry.get("mode") in MODES else "all"
        known = {item for item, _, _ in members(cfg, family)}
        chosen = sorted({int(i) for i in entry.get("ids") or [] if isinstance(i, (int, str)) and str(i).isdigit() and int(i) in known})
        if mode == "choose" and not chosen:
            mode = "none"
        if mode == "choose" and len(chosen) == len(known):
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
        total = len(members(cfg, family))
        mode = choices[family]["mode"]
        out[family] = (total if mode == "all" else 0 if mode == "none" else len(choices[family]["ids"]), total)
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
    banners = join(get("GACHA_PREM_ALL") if summons == "all" else listed(choices["summons"]["ids"]) if summons == "choose" else "",
                   get("GACHA_EVENT"))
    shops = join(get("SHOPS_MAIN"), get("SHOPS_EXTRA"))
    if choices["shops"]["summons"] and summons != "none":
        if summons == "all":
            shops = join(shops, get("SHOPS_GACHA_ALL"))
        else:
            shops = join(shops, listed(paired_shops(cfg, "summons", "SHOPS_GACHA", choices["summons"]["ids"])))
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
    return [r for r in runtime.read_json(config.MASTERDATA_DIR / f"EntityM{name}Table.json", []) or [] if isinstance(r, dict)]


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
    label = name[name.find("(") + 1:name.rfind(")")] if "(" in name else re.sub(r" Medal$", "", name)
    return label if "summon" in label.lower() else f"{label} Summons"


def _summon_titles():
    """The Archive's summon titles (archive/summon_titles.json), read as UTF-8 on every system."""
    import json
    try:
        return json.loads((Path(__file__).with_name("archive") / "summon_titles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def catalogue(cfg):
    """{family: [{"id", "name", "art"}]} in the configuration's order; art is a bundle path for the timeline's art route."""
    titles = _summon_titles()
    FIXED_TITLES, ART_TITLES = titles.get("fixed", {}), titles.get("art", {})
    banners = {r["MomBannerId"]: r for r in _table("MomBanner")}
    banner_names, item_names = _names("gacha_banners"), _names("consumables")
    medals = {r["ShopTransitionGachaId"]: r for r in _table("GachaMedal")}
    out = {"summons": []}
    for item, _, _ in members(cfg, "summons"):
        row = banners.get(item, {})
        asset, gacha = row.get("BannerAssetName") or "", row.get("DestinationDomainId")
        name = (banner_names.get(item) or FIXED_TITLES.get(asset) or ART_TITLES.get(asset)
                or _shard_title(item_names.get(medals.get(gacha, {}).get("ConsumableItemId")))
                or t("pods.patcher.summon_numbered", n=gacha or item))
        out["summons"].append({"id": item, "name": _plain(name), "art": f"ui/gacha/en/{asset}/mom_banner.assetbundle" if asset else ""})
    chapters = {r["EventQuestChapterId"]: r for r in _table("EventQuestChapter")}
    event_names = _names("event_quests")
    for family in EVENTS:
        out[family] = []
        for item, _, _ in members(cfg, family):
            banner = chapters.get(item, {}).get("BannerAssetId")
            out[family].append({"id": item, "name": _plain(event_names.get(item)) or t("pods.patcher.kind.event") + f" #{item}",
                                "art": f"ui/quest/en/banner/event_banner_{banner:03d}.assetbundle" if banner else ""})
    return out


def _cards(possessions):
    """Costume and weapon cards for (type, id) pairs: portrait or icon, name, stars and the Archive page."""
    from urllib.parse import quote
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
            cards.append({"kind": "costume", "name": costumes[pid]["name"], "sub": characters.get(row.get("CharacterId"), ""),
                          "art": f"/decks/portrait/{pid}.png", "link": f"/costume/{asset}" if asset else "", "stars": (row.get("RarityType") or 0) // 10})
        elif kind == WEAPON and pid in weapons:
            row = weapon_rows.get(pid, {})
            cards.append({"kind": "weapon", "name": weapons[pid]["name"], "sub": t("pods.patcher.kind.weapon"),
                          "art": f"/decks/icon/weapon/{pid}.png", "link": "/records?tab=weapons&q=" + quote(weapons[pid]["name"], safe=""),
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


def summon_shops(item):
    """The medal exchanges a summon's shard buys in (its home banner's summon, m_gacha_medal)."""
    banner = next((r for r in _table("MomBanner") if r.get("MomBannerId") == item), {})
    medal = next((r["ConsumableItemId"] for r in _table("GachaMedal") if r.get("ShopTransitionGachaId") == banner.get("DestinationDomainId")), None)
    if medal is None:
        return []
    items = {r["ShopItemId"] for r in _table("ShopItem") if r.get("PriceType") == 1 and r.get("PriceId") == medal}
    cells = {r["ShopItemCellId"] for r in _table("ShopItemCell") if r.get("ShopItemId") in items}
    groups = {r["ShopItemCellGroupId"] for r in _table("ShopItemCellGroup") if r.get("ShopItemCellId") in cells}
    return sorted(r["ShopId"] for r in _table("Shop") if r.get("ShopItemCellGroupId") in groups)


def _level(difficulty):
    names = {1: t("pods.patcher.level.normal"), 2: t("pods.patcher.level.hard"), 3: t("pods.patcher.level.very_hard")}
    return names.get(difficulty) or t("pods.patcher.level.other", n=difficulty)


def _reward_kind(kind):
    """A first-clear reward's kind in words (PossessionType), or None for kinds the popup leaves out."""
    return {3: t("pods.patcher.reward.companion"), 5: t("pods.patcher.reward.memoir"), 6: t("pods.patcher.reward.item"),
            7: t("pods.patcher.reward.material"), 8: t("pods.patcher.reward.key_item")}.get(kind)


def _gems(kind):
    return {12: t("pods.patcher.reward.gems"), 13: t("pods.patcher.reward.paid_gems")}.get(kind)


REWARD_NAMES = {3: "companions", 5: "parts", 6: "consumables", 7: "materials", 8: "important_items"}
GEM_KINDS = (12, 13)
REWARD_ORDER = {8: 0, 12: 1, 13: 2, 3: 3, 5: 4, 6: 5, 7: 6}


def details(cfg, family, item):
    """What an item holds, for its popup: {"name", "art", "summary", "cards", "rewards"}."""
    entry = next((e for e in catalogue(cfg)[family] if e["id"] == item), None)
    if entry is None:
        raise KeyError(item)
    out = {**entry, "summary": "", "cards": [], "rewards": []}
    if family == "summons":
        shops = summon_shops(item) + paired_shops(cfg, "summons", "SHOPS_GACHA", [item])
        out["cards"] = _cards(p for p in _shop_possessions(dict.fromkeys(shops)) if p[0] in (COSTUME, WEAPON))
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
    levels, total, rewards = [], 0, {}
    for group in sorted(groups, key=lambda g: g["DifficultyType"]):
        found = sequences.get(group["EventQuestSequenceId"], [])
        total += len(found)
        level = _level(group["DifficultyType"])
        levels.append(t("pods.patcher.level_count", level=level, n=len(found)))
        for quest in found:
            for reward in first.get(quests.get(quest, {}).get("QuestFirstClearRewardGroupId"), []):
                key = (reward["PossessionType"], reward["PossessionId"])
                rewards[key] = rewards.get(key, 0) + reward["Count"]
    if total:
        out["summary"] = t("pods.patcher.quests_summary", n=total, levels=", ".join(levels))
    possessions = [k for k in rewards if k[0] in (COSTUME, WEAPON)]
    if family == "record":
        possessions = [p for p in _shop_possessions(paired_shops(cfg, "record", "SHOPS_EVENT", [item])) if p[0] in (COSTUME, WEAPON)] + possessions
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
    out["rewards"] = out["rewards"][:6]
    return out
