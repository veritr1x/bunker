"""Dated live-service content for the Archive's Schedule pages.

Covers summons, events, shops, home banners and the rest, with their original dates from the master data.
The index keeps the Schedule it works out, so its words are references (words.t) that Stored puts in the
language chosen when a page reads them.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from . import calendar_runs, editions
from .memo import memo
from .regions import (
    CAMPAIGN_DOORS,
    EVENT_TITLE_FALLBACKS,
    HOME_BANNERS,
    JP_HOME_TITLES,
    SUMMON_IMAGES,
    art_variants,
    event_bundles,
    event_campaign,
    home_bundle,
)
from .words import number, resolve, t, t_count

LAUNCH = int(datetime(2021, 7, 28, 2, tzinfo=UTC).timestamp() * 1000)  # global launch
# Dates from June 2024 on are placeholders: the service ended in April 2024.
FOREVER = int(datetime(2024, 6, 1, tzinfo=UTC).timestamp() * 1000)
DAY = 24 * 60 * 60 * 1000
EARLIEST = int(datetime(2000, 1, 2, tzinfo=UTC).timestamp() * 1000)

# Tables the Schedule reads; the index keeps them (index.MASTER_TABLES).
TABLES = (
    "m_mom_banner",
    "m_gacha_medal",
    "m_event_quest_chapter",
    "m_event_quest_sequence_group",
    "m_event_quest_sequence",
    "m_quest",
    "m_event_quest_labyrinth_season",
    "m_shop",
    "m_shop_item",
    "m_shop_item_cell",
    "m_shop_item_cell_group",
    "m_shop_item_cell_term",
    "m_shop_item_content_possession",
    "m_shop_item_limited_stock",
    "m_consumable_item",
    "m_material",
    "m_important_item",
    "m_weapon",
    "m_parts",
    "m_parts_group",
    "m_thought",
    "m_costume_enhanced",
    "m_companion_enhanced",
    "m_login_bonus",
    "m_pvp_season",
    "m_big_hunt_schedule",
    "m_mission_pass",
    "m_quest_campaign",
    "m_quest_campaign_effect_group",
    "m_enhance_campaign",
    "m_omikuji",
    "m_comeback_campaign",
    "m_event_quest_guerrilla_free_open",
)

TABS = (
    ("timeline", t("archive.schedule.timeline")),
    ("summons", t("archive.schedule.summons")),
    ("events", t("archive.schedule.events")),
    ("shops", t("archive.schedule.shops")),
    ("banners", t("archive.schedule.banners")),
    ("other", t("archive.schedule.other")),
)
EVENT_TYPES = {
    1: t("archive.schedule.record"),
    2: t("archive.schedule.variation"),
    3: t("archive.schedule.remnant"),
    4: t("archive.schedule.daily"),
    5: t("archive.schedule.guerrilla"),
    6: t("archive.schedule.character_quest"),
    7: t("archive.schedule.character_quest"),
    8: t("archive.schedule.hidden"),
    9: t("archive.schedule.special"),
    10: t("archive.schedule.abyss_tower"),
    11: t("archive.schedule.chambers_of_dusk"),
    12: t("archive.schedule.fate_board"),
}
SHOP_TYPES = {
    1: t("archive.schedule.gems"),
    3: t("archive.schedule.item_shop"),
    4: t("archive.schedule.exchange"),
    5: t("archive.schedule.recovery"),
    6: t("archive.schedule.recovery"),
    7: t("archive.schedule.packs"),
    9: t("archive.schedule.mission_packs"),
    10: t("archive.schedule.mamas_choice"),
    11: t("archive.schedule.monthly_pass"),
}
SUMMON, SHOP = 1, 2  # home banner targets with a page in the Archive
BANNER_TARGETS = {
    SUMMON: t("archive.schedule.summon"),
    SHOP: t("archive.schedule.shop"),
    21: t("archive.schedule.link"),
    22: t("archive.schedule.missions"),
    23: t("archive.schedule.announcement"),
    27: t("archive.schedule.panel_mission"),
}
# The server's medal links (server/internal/masterdata/gacha.go): summons sharing another summon's
# medal, and summons whose medal is known only by its shard item.
SHARED_MEDALS = {46: 45, 151: 150}
MEDAL_ITEMS = {
    401: 8087,
    501: 8168,
    535: 8192,
    541: 8192,
    542: 8192,
    543: 8193,
    549: 8197,
    550: 8197,
    555: 8203,
    556: 8203,
    582: 8222,
    583: 8222,
    585: 8222,
    510001: 8030,
    513001: 8033,
    515001: 8045,
    536001: 8110,
    537001: 8133,
    9000035: 8021,
}
# Summon titles where the game text is wrong (limited_416 and limited_417's are swapped,
# limited_428's names the summon a month later) or Japanese only ("fixed"), and summons whose title is
# drawn into the banner art only, read from ui/gacha/en/<asset>/mom_banner ("art"). Keyed by banner
# asset; the server's summon_rules.json "titles" holds the fixed list. Game content: summon_titles.json.
_TITLES = json.loads(Path(__file__).with_name("summon_titles.json").read_text(encoding="utf-8"))
FIXED_TITLES, ART_TITLES = _TITLES["fixed"], _TITLES["art"]
UNDATED = t("archive.schedule.undated")
# Words that go inside other texts ("Quest 12", "Launch – 8 Sep 2021").
ITEM, SHOP_WORD, SUMMON_WORD = t("archive.schedule.item"), t("archive.schedule.shop"), t("archive.schedule.summon")
QUEST, DIFFICULTY, TYPE = t("archive.schedule.quest"), t("archive.schedule.difficulty"), t("archive.schedule.type")
LAUNCH_DAY = t("archive.schedule.launch")
QUEST_CAMPAIGNS = {
    1: t("archive.schedule.increased_drop_rate"),
    2: t("archive.schedule.increased_drops"),
    3: t("archive.schedule.half_stamina"),
    4: t("archive.schedule.gold_up"),
    5: t("archive.schedule.drop_bonus"),
}


def event_title(name: str) -> str:
    """Show the full English banner title when the in-game chapter list abbreviates it."""
    prefix = re.match(r"^Variation: ([ABCGT])\. ", name)
    if not prefix:
        return name
    words = {"A": "Aurora", "B": "Blazing", "C": "Cascading", "G": "Gloomy", "T": "Tempestuous"}
    return f"Variation: {words[prefix[1]]} {name[prefix.end() :]}"


def _month_name(number: int, short: bool) -> str:
    if short:
        return (
            t("common.month_short.jan"),
            t("common.month_short.feb"),
            t("common.month_short.mar"),
            t("common.month_short.apr"),
            t("common.month_short.may"),
            t("common.month_short.jun"),
            t("common.month_short.jul"),
            t("common.month_short.aug"),
            t("common.month_short.sep"),
            t("common.month_short.oct"),
            t("common.month_short.nov"),
            t("common.month_short.dec"),
        )[number - 1]
    return (
        t("archive.date.january"),
        t("archive.date.february"),
        t("archive.date.march"),
        t("archive.date.april"),
        t("archive.date.may"),
        t("archive.date.june"),
        t("archive.date.july"),
        t("archive.date.august"),
        t("archive.date.september"),
        t("archive.date.october"),
        t("archive.date.november"),
        t("archive.date.december"),
    )[number - 1]


def day(ms: int) -> str:
    """A day (a reference: 28 Jul 2021)."""
    at = datetime.fromtimestamp(ms / 1000, UTC)
    return t("archive.date.day", day=at.day, month=_month_name(at.month, True), year=at.year)


def month(ms: int, launch=LAUNCH) -> str:
    """A month (a reference: July 2021)."""
    return datetime.fromtimestamp(max(ms, launch) / 1000, UTC).strftime("%Y-%m")


JST_OFFSET = 9 * 60 * 60 * 1000


def home_date(start, end):
    """Match the Japanese notice dates without moving the game's timestamps."""
    return t("archive.schedule.range", start=day(start + JST_OFFSET), end=day(end + JST_OFFSET)) + " JST"


def month_label(key: str) -> str:
    """A month (a reference: July 2021)."""
    at = datetime.strptime(key, "%Y-%m").replace(tzinfo=UTC)
    return t("archive.date.month", month=_month_name(at.month, False), year=at.year)


def month_short(ms: int) -> str:
    """A month, short (a reference: Jul 2021)."""
    at = datetime.fromtimestamp(ms / 1000, UTC)
    return t("archive.date.month", month=_month_name(at.month, True), year=at.year)


def when(start: int, end: int, launch: int = LAUNCH) -> dict:
    """A date range as the pages show it, its label a reference.

    Content from before global launch is there from launch and an end past the service is none. A start past it is the game
    data's placeholder (most are 19 Aug to 16 Sep 2099): the row's real dates are not in the data, which does not mean it
    never ran.
    """
    if start >= FOREVER:
        label = t("archive.schedule.no_date")
    elif end >= FOREVER:
        label = t("archive.schedule.from_launch_no_end") if start < launch else t("archive.schedule.from_no_end", start=day(start))
    else:
        label = t("archive.schedule.range", start=LAUNCH_DAY if start < launch else day(start), end=day(end))
    return {"start": start, "end": end, "label": label, "ran": start < FOREVER, "limited": start < FOREVER and end < FOREVER}


def away(days: int, rewards: int) -> str:
    """A welcome back campaign (a reference: Away 30 days: 7 days of rewards)."""
    gone, given = t_count("archive.schedule.away_days", days), t_count("archive.schedule.reward_days", rewards)
    return t("archive.schedule.away", away=gone, rewards=given)


def span(start: int, end: int) -> dict:
    """when(), in words."""
    return resolve(when(start, end))


class Stored:
    """The Schedule's tabs as the index keeps them, in words when read."""

    def __init__(self, tabs: dict):
        self.tabs = tabs

    def __getattr__(self, tab):
        """Return a callable resolving the named stored tab; reject unknown tab names."""
        if tab not in dict(TABS):
            raise AttributeError(tab)
        return lambda: resolve(self.tabs[tab])

    def listing(self, tab: str) -> list[dict]:
        """Translate the fields the tab displays.

        A shop's inventory, a summon's shops and an event's quest list are translated when their detail
        pages open.
        """

        def entry(item):
            summary = item.copy()
            if tab == "shops":
                summary["item_count"] = len(summary.pop("items", ()))
            elif tab == "events":
                summary.pop("levels", None)
                summary.pop("boxes", None)
                summary["season_count"] = len(summary.pop("seasons", None) or ())
            else:
                summary.pop("shops", None)
                summary.pop("medal", None)
            return summary

        groups = self.tabs[tab]
        if tab in ("shops", "events", "summons"):
            groups = [{**g, "items": [entry(item) for item in g["items"]]} for g in groups]
        return resolve(groups)

    def find(self, tab: str, ident: int) -> dict | None:
        return resolve(next((i for g in self.tabs[tab] for i in g["items"] if i["id"] == ident), None))

    @classmethod
    def worked_out(cls, schedule: Schedule) -> Stored:
        """Every tab of a Schedule, as the index keeps them."""
        return cls({tab: getattr(schedule, tab)() for tab, _ in TABS})


def with_additional_summons(archive, stored: Stored, path: Path) -> Stored:
    """Surface the server's bannerless summons without changing the historical index.

    The optional catalogue beside the save lists paid twins and multi-steps. It gives their
    opening time only. A shared exchange is used only when the medal item actually matches.
    """
    try:
        catalogue = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return stored
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("summons"), list):
        return stored
    official = stored.tabs["summons"]
    indexed = {s["id"]: s for group in official for s in group["items"]}
    paid = catalogue.get("paid")
    paid = {i for i in paid if type(i) is int} if isinstance(paid, list) else set()
    medals = {m["ConsumableItemId"]: m["ShopTransitionGachaId"] for m in archive.master("m_gacha_medal")}
    names = Schedule(
        archive.master,
        lambda p: archive.texts(p) if p == "gacha.title." else {},
        lambda p: (archive.revision / "assetbundle" / p).is_file(),
    )
    added = {}
    for row in catalogue["summons"]:
        if not isinstance(row, dict):
            continue
        ident, asset, start = row.get("id"), row.get("asset"), row.get("start")
        if type(ident) is not int or not 0 < ident < 10_000_000 or ident in indexed or ident in added:
            continue
        if not isinstance(asset, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", asset):
            continue
        folder = f"ui/gacha/en/{asset}"
        art = names.art(folder + "/mom_banner.assetbundle", folder + "/banner.assetbundle")
        hero = names.art(folder + "/banner.assetbundle") or art
        if asset in _TITLES.get("volume_art", ()):
            # The home panel advertises the entire festival across volumes.
            art = hero
        title = names.summon_title(ident, asset) or t("archive.schedule.numbered", kind=SUMMON_WORD, n=ident)
        exchange = indexed.get(medals.get(row["medal"])) if type(row.get("medal")) is int else None
        follows = indexed.get(row["follows"]) if type(row.get("follows")) is int else None
        related = follows or exchange
        dated = type(start) is int and EARLIEST < start < FOREVER
        added[ident] = {
            "id": ident,
            "title": title,
            "asset": asset,
            "art": art,
            "hero": hero,
            "additional": True,
            "paid": ident in paid,
            "related": {"id": related["id"], "title": related["title"]} if related else None,
            "opening": day(start) if dated else "",
            "first": start if dated else FOREVER,
            "runs": [],
            "exchange": False,
            "ran": dated,
            "english": bool(art),
            "shops": exchange["shops"] if exchange else [],
            "medal": exchange["medal"] if exchange else None,
        }
    if not added:
        return stored
    extra = {
        "key": "additional",
        "label": t("common.visual.extra_summons"),
        "items": sorted(added.values(), key=lambda s: (s["first"], s["id"])),
    }
    return Stored({**stored.tabs, "summons": [*official, extra]})


class Schedule:
    """Build Schedule data from master rows, text lookups, and asset availability.

    master(table) -> rows, text(prefix) -> {key: value}, has(path) -> whether assetbundle/<path> exists;
    costumes and companions are the assets the Archive has pages for.
    """

    def __init__(self, master, texts, has, weapon_names=None, costumes=(), companions=()):
        self.m, self.has = master, has
        self.region = calendar_runs.region(master("m_mom_banner"))
        self.launch = calendar_runs.JP_LAUNCH if self.region == "jp" else LAUNCH
        self.t = defaultdict(dict)
        for prefix in (
            "gacha.title.",
            "quest.event.chapter_title.",
            "quest.name.",
            "shop.name.",
            "shop.item.name.",
            "consumable_item.name.",
            "material.name.",
            "important_item.name.",
            "costume.name.",
            "companion.name.",
            "parts.group.name.",
            "thought.name.",
            "loginbonus.title.",
            "pvp.season.name.",
        ):
            self.t[prefix] = texts(prefix)
        self.weapon_names = weapon_names or {}
        self.costumes, self.companions = set(costumes), set(companions)
        self.index = lambda table, key: {r[key]: r for r in self.m(table)}

    def text(self, prefix: str, key, default: str = "") -> str:
        value = self.t[prefix].get(prefix + str(key), "")
        return value if value and value != "-" else default

    def art(self, *paths) -> str:
        for path in art_variants(*paths):
            if self.has(path):
                return path
        if paths and (match := re.fullmatch(r"ui/gacha/en/([^/]+)/(?:mom_)?banner[.]assetbundle", paths[0])):
            card = SUMMON_IMAGES.get(match[1])
            if card:
                return card.name
        return ""

    # ---- Items ------------------------------------------------------------------
    def item(self, kind: int, ident: int, count: int = 1) -> dict:
        """A possession by type and id: its name, and a link when the Archive has a page for it."""
        name, link = "", ""
        asset = lambda row, prefix, skeleton="ActorSkeletonId": f"{prefix}{row[skeleton]:03d}{row['AssetVariationId']:03d}"
        key = lambda row: f"{row['AssetCategoryId']:03d}{row['AssetVariationId']:03d}"
        if kind in (1, 7):
            costume_id = self.costume_enhanced.get(ident, {}).get("CostumeId", ident) if kind == 7 else ident
            row = self.costume_rows.get(costume_id)
            if row:
                a = asset(row, "ch")
                name, link = self.text("costume.name.", a), f"/costume/{a}" if a in self.costumes else ""
        elif kind in (2, 8):
            row = self.weapons.get(ident)
            if row:
                name = self.weapon_names.get(asset(row, "wp" if row["WeaponCategoryType"] == 1 else "mw", "WeaponType"), "")
        elif kind in (3, 9):
            companion_id = self.companion_enhanced.get(ident, {}).get("CompanionId", ident) if kind == 9 else ident
            row = self.companion_rows.get(companion_id)
            if row:
                a = asset(row, "cm")
                name, link = self.text("companion.name.", a), f"/companion/{a}" if a in self.companions else ""
        elif kind in (4, 10):
            group = self.parts_groups.get(self.parts.get(ident, {}).get("PartsGroupId"), {})
            name = self.text("parts.group.name.", group.get("PartsGroupAssetId", 0))
        elif kind == 5 and ident in self.materials:
            name = self.text("material.name.", key(self.materials[ident]))
        elif kind == 6 and ident in self.consumables:
            name = self.text("consumable_item.name.", key(self.consumables[ident]))
        elif kind == 13 and ident in self.important:
            name = self.text("important_item.name.", key(self.important[ident]))
        elif kind == 14 and ident in self.thoughts:
            name = self.text("thought.name.", f"{self.thoughts[ident]['ThoughtAssetId']:06d}")
        elif kind in (11, 12):
            name = t("archive.schedule.paid_gems") if kind == 11 else t("archive.schedule.gems")
        elif kind == 15:
            name = t("archive.schedule.mission_pass_points")
        elif kind == 16:
            name = t("archive.schedule.premium_item")
        kinds = {
            1: t("archive.schedule.costume"),
            2: t("archive.schedule.weapon"),
            3: t("archive.schedule.companion"),
            4: t("archive.schedule.memoir"),
            5: t("archive.schedule.material"),
            6: t("archive.schedule.item"),
            7: t("archive.schedule.costume"),
            8: t("archive.schedule.weapon"),
            9: t("archive.schedule.companion"),
            10: t("archive.schedule.memoir"),
            13: t("archive.schedule.key_item"),
            14: t("archive.schedule.debris"),
        }
        return {
            "name": name or t("archive.schedule.numbered", kind=kinds.get(kind, ITEM), n=ident),
            "count": count,
            "link": link,
            "enhanced": kind in (7, 8, 9, 10),
        }

    def __getattr__(self, name):
        """Lazily build and cache id-to-row lookups for known master tables."""
        # Lookups built on first use: id -> row.
        tables = {
            "costume_rows": ("m_costume", "CostumeId"),
            "costume_enhanced": ("m_costume_enhanced", "CostumeEnhancedId"),
            "companion_rows": ("m_companion", "CompanionId"),
            "companion_enhanced": ("m_companion_enhanced", "CompanionEnhancedId"),
            "weapons": ("m_weapon", "WeaponId"),
            "parts": ("m_parts", "PartsId"),
            "parts_groups": ("m_parts_group", "PartsGroupId"),
            "materials": ("m_material", "MaterialId"),
            "consumables": ("m_consumable_item", "ConsumableItemId"),
            "important": ("m_important_item", "ImportantItemId"),
            "thoughts": ("m_thought", "ThoughtId"),
            "shops_by_id": ("m_shop", "ShopId"),
            "shop_items": ("m_shop_item", "ShopItemId"),
            "stocks": ("m_shop_item_limited_stock", "ShopItemLimitedStockId"),
            "cell_terms": ("m_shop_item_cell_term", "ShopItemCellTermId"),
            "quests": ("m_quest", "QuestId"),
        }
        if name not in tables:
            raise AttributeError(name)
        value = self.index(*tables[name])
        setattr(self, name, value)
        return value

    def price(self, item: dict) -> str:
        """Price type 1 is an item (PriceId names it), 2 gems, 4 real money."""
        if item["PriceType"] == 1:
            return (
                t("archive.schedule.free")
                if not item["Price"]
                else t("archive.schedule.price_items", count=number(item["Price"]), item=self.item(6, item["PriceId"])["name"])
            )
        if item["PriceType"] == 2:
            return t_count("archive.schedule.price_gems", item["Price"], count=number(item["Price"]))
        return t("archive.schedule.real_money") if item["PriceType"] == 4 else ""

    # ---- Shops ------------------------------------------------------------------
    def shop_lineup(self, shop: dict) -> list[dict]:
        cells = {r["ShopItemCellId"]: r for r in self.m("m_shop_item_cell")}
        contents = defaultdict(list)
        for r in self.m("m_shop_item_content_possession"):
            contents[r["ShopItemId"]].append(r)
        out = []
        for g in sorted(
            (r for r in self.m("m_shop_item_cell_group") if r["ShopItemCellGroupId"] == shop["ShopItemCellGroupId"]),
            key=lambda r: r["SortOrder"],
        ):
            cell = cells.get(g["ShopItemCellId"])
            item = self.shop_items.get(cell["ShopItemId"]) if cell else None
            if not item:
                continue
            stock = self.stocks.get(item["ShopItemLimitedStockId"], {}).get("MaxCount", 0)
            term = self.cell_terms.get(g["ShopItemCellTermId"])
            gets = [
                self.item(r["PossessionType"], r["PossessionId"], r["Count"])
                for r in sorted(contents[item["ShopItemId"]], key=lambda r: r["SortOrder"])
            ]
            out.append(
                {
                    "name": self.text("shop.item.name.", item["NameShopTextId"])
                    or (gets[0]["name"] if gets else t("archive.schedule.numbered", kind=ITEM, n=item["ShopItemId"])),
                    "price": self.price(item),
                    "limit": stock,
                    "step": cell["StepNumber"],
                    "gets": gets,
                    "term": when(term["StartDatetime"], term["EndDatetime"])["label"] if term else "",
                }
            )
        return out

    def shop_name(self, shop: dict) -> str:
        return self.text("shop.name.", shop["NameShopTextId"]) or t("archive.schedule.numbered", kind=SHOP_WORD, n=shop["ShopId"])

    @memo
    def shops(self) -> list[dict]:
        """Every shop that ran for a time, by the month it opened."""
        months = defaultdict(list)
        for shop in sorted(self.m("m_shop"), key=lambda r: (r["StartDatetime"], r["ShopId"])):
            dates = when(shop["StartDatetime"], shop["EndDatetime"])
            months[month(shop["StartDatetime"]) if dates["limited"] else "always" if dates["ran"] else "never"].append(
                {
                    "id": shop["ShopId"],
                    "name": self.shop_name(shop),
                    "kind": SHOP_TYPES.get(shop["ShopType"], t("archive.schedule.shop")),
                    "type": shop["ShopType"],
                    "when": dates,
                    "items": self.shop_lineup(shop),
                }
            )
        labels = {"always": t("archive.schedule.always_open"), "never": UNDATED}
        return [
            {"key": k, "label": labels.get(k) or month_label(k), "items": v}
            for k, v in sorted(months.items(), key=lambda kv: (kv[0] in labels, kv[0] == "never", kv[0]))
        ]

    # ---- Summons ----------------------------------------------------------------
    def summon_title(self, gacha: int, asset: str) -> str:
        if asset in FIXED_TITLES:
            return FIXED_TITLES[asset]
        if asset in {"limited_69", "limited_81"} and (title := calendar_runs.rules()["titles"].get(asset)):
            return title  # The game uses "Bonus Summons" for both months.
        for key in (asset, f"limited_{gacha}", f"limited_{gacha:02d}"):
            if key and self.text("gacha.title.", key):
                return self.text("gacha.title.", key)
        return ART_TITLES.get(asset, "") or (calendar_runs.rules()["titles"].get(asset, "") if asset in SUMMON_IMAGES else "")

    @memo
    def summons(self) -> list[dict]:
        """Every summon on a home banner, plus summons with shards but no banner, by the month they first ran."""
        runs = defaultdict(list)
        homes = self.m("m_mom_banner")
        region = self.region
        jp = region == "jp"
        launch = self.launch
        for b in homes:
            if b["DestinationDomainType"] == SUMMON:
                runs[b["DestinationDomainId"]].append(b)
        medals = {r["ShopTransitionGachaId"]: r for r in self.m("m_gacha_medal")}
        direct = set(medals)
        by_item = {r["ConsumableItemId"]: r for r in self.m("m_gacha_medal")}
        for gacha, owner in SHARED_MEDALS.items():
            if owner in medals:
                medals.setdefault(gacha, medals[owner])
        for gacha, item in MEDAL_ITEMS.items():
            if item in by_item:
                medals.setdefault(gacha, by_item[item])
        sells = defaultdict(list)  # shard item -> exchange shops
        items_by_cell_group = defaultdict(set)
        cells = {r["ShopItemCellId"]: r["ShopItemId"] for r in self.m("m_shop_item_cell")}
        for g in self.m("m_shop_item_cell_group"):
            item = self.shop_items.get(cells.get(g["ShopItemCellId"]))
            if item and item["PriceType"] == 1:
                items_by_cell_group[g["ShopItemCellGroupId"]].add(item["PriceId"])
        for shop in self.m("m_shop"):
            for price in items_by_cell_group[shop["ShopItemCellGroupId"]]:
                sells[price].append(shop)
        # A Calendar link must work even before the optional catalogue beside
        # a save has been written. Keep its actual dates apart from the ad.
        windows = {}
        if region:
            native = {}
            for ident in set(runs) | direct:
                medal = medals.get(ident)
                ads = runs.get(ident, ())
                for row in ads:
                    if row["StartDatetime"] < row["EndDatetime"] < FOREVER:
                        native[ident] = row["BannerAssetName"], row["StartDatetime"], row["EndDatetime"]
                if not medal:
                    continue
                convert = medal["AutoConvertDatetime"]
                if ident in calendar_runs.PARKED_RERUNS and ads:
                    native[ident] = ads[0]["BannerAssetName"], convert - calendar_runs.PARKED_RERUNS[ident], convert - 2 * DAY
                elif not ads and (jp or ident not in calendar_runs.JP_WEEKS):
                    first = min((s["StartDatetime"] for s in sells[medal["ConsumableItemId"]]), default=FOREVER)
                    if 0 < first < convert - 2 * DAY < FOREVER:
                        asset = calendar_runs.JP_WEEKS.get(ident, f"step_up_{ident}" if ident >= 500000 else f"limited_{ident}")
                        native[ident] = asset, first, convert - 2 * DAY
            windows = calendar_runs.schedule(native, homes, jp, 0, direct)
        found = []
        for gacha in sorted(set(runs) | set(medals) | set(windows)):
            banners = sorted(runs.get(gacha, []), key=lambda b: b["StartDatetime"])
            asset = next((b["BannerAssetName"] for b in banners if b["BannerAssetName"]), "")
            window = windows.get(gacha)
            if window:
                asset = window[0]
            medal = medals.get(gacha)
            shard = self.item(6, medal["ConsumableItemId"])["name"] if medal else ""
            if not asset and gacha == 10016 and medal and medal["GachaMedalId"] == 8063:
                asset = "limited_10016"
            title = calendar_runs.RERUN_TITLES.get(gacha) or self.summon_title(gacha, asset)
            if window and not title:
                title = calendar_runs.rules()["titles"].get(asset)
            if not title and shard:
                label = shard[shard.find("(") + 1 : shard.rfind(")")] if "(" in shard else re.sub(r" Medal$", "", shard)
                title = label if "summon" in label.lower() else t("archive.schedule.summons_named", name=label)
            shops = sorted(sells.get(medal["ConsumableItemId"], []) if medal else [], key=lambda s: s["StartDatetime"])
            # A zero-duration placement never opened. Keep the original row on
            # Banners and its detail link without inventing a day on the timeline.
            dated = [
                when(b["StartDatetime"], b["EndDatetime"], launch)
                if not (jp and gacha in (22, 32) and b["StartDatetime"] == b["EndDatetime"])
                else when(FOREVER, FOREVER, launch)
                for b in banners
            ]
            # No banner, or only placeholder rows: the shard's exchange shop dates the summon, as on the
            # server (bannerlessSummons, parkedReruns): from its opening to two days before the shards convert.
            exchange = (
                bool(shops)
                and not any(d["ran"] for d in dated)
                and medal["AutoConvertDatetime"] < FOREVER
                and shops[0]["StartDatetime"] < medal["AutoConvertDatetime"]
            )
            if exchange:
                dated.insert(0, when(shops[0]["StartDatetime"], medal["AutoConvertDatetime"] - 2 * DAY))
            details = ([{"banner": 0, **dated[0]}] if exchange else []) + [
                {"banner": b["MomBannerId"], **d} for b, d in zip(banners, dated[exchange:], strict=False)
            ]
            if window:
                # The banners tab still lists every individual advertising slot.
                details = [{"banner": next((d["banner"] for d in details if d["ran"]), 0), **when(window[1], window[2], launch)}]
            first = min((d["start"] for d in details), default=FOREVER)
            # mom_banner is the home-screen banner (cards), banner the summon screen's (the summon's page).
            art = self.art(f"ui/gacha/en/{asset}/mom_banner.assetbundle", f"ui/gacha/en/{asset}/banner.assetbundle") if asset else ""
            # The exchange destination and paid Yuletide summon share an opening
            # and shards. Keep the exchange title, ID and any surviving native art.
            if not art and medal and medal["GachaMedalId"] == 8021 and gacha == (9000035 if jp else 9000040):
                paid = runs.get(503001 if jp else 9000035, ())
                if any(b["BannerAssetName"] == "step_up_503001" and b["StartDatetime"] == first < b["EndDatetime"] for b in paid):
                    art = self.art("ui/gacha/en/step_up_503001/mom_banner.assetbundle", "ui/gacha/en/step_up_503001/banner.assetbundle")
            if not art and jp and gacha in (22, 32) and banners and not any(d["ran"] for d in details):
                art = self.art("ui/information/ja/banner.assetbundle")
            if not art and gacha == 617 and medal and medal["ConsumableItemId"] == 8170:
                # Only the Healer/Support shard exchange survives.
                art = self.art("ui/consumable_item/consumable118170/consumable118170_standard.assetbundle")
            hero = (self.art(f"ui/gacha/en/{asset}/banner.assetbundle") or art) if asset else art
            found.append(
                {
                    "id": gacha,
                    "title": title
                    or (
                        t("archive.schedule.summon_japanese_only", n=gacha)
                        if asset and self.has(f"ui/gacha/ja/{asset}/mom_banner.assetbundle")
                        else t("archive.schedule.numbered", kind=SUMMON_WORD, n=gacha)
                    ),
                    "asset": asset,
                    "banner": not banners,
                    "art": art,
                    "hero": hero,
                    "english": bool(art or self.summon_title(gacha, asset)),
                    "exchange": exchange,
                    "ran": first < FOREVER,
                    "runs": details,
                    "first": first,
                    "medal": {
                        "shard": shard,
                        "ceiling": medal["CeilingCount"],
                        "converts": day(medal["AutoConvertDatetime"]) if medal["AutoConvertDatetime"] < FOREVER else "",
                        "id": medal["GachaMedalId"],
                    }
                    if medal
                    else None,
                    "shops": [
                        {
                            "id": s["ShopId"],
                            "name": self.shop_name(s),
                            "when": when(s["StartDatetime"], s["EndDatetime"]),
                            "items": self.shop_lineup(s),
                        }
                        for s in shops
                    ],
                }
            )
        return self.by_month(found, "first", launch)

    def by_month(self, items: list[dict], field: str, launch=LAUNCH) -> list[dict]:
        months = defaultdict(list)
        for it in sorted(items, key=lambda i: (i[field], i["id"])):
            shown = it[field] + JST_OFFSET if it.get("when", {}).get("jst") else it[field]
            months[month(shown, launch) if it[field] < FOREVER else "never"].append(it)
        return [
            {"key": k, "label": UNDATED if k == "never" else month_label(k), "items": v}
            for k, v in sorted(months.items(), key=lambda kv: (kv[0] == "never", kv[0]))
        ]

    # ---- Events -----------------------------------------------------------------
    def _event_art(self, banner):
        if not banner:
            return ""
        art = self.art(*event_bundles(banner))
        if not art and (campaign := event_campaign(banner)):
            return campaign.name
        return art

    @memo
    def events(self) -> list[dict]:
        """Event chapters by type, each with its quests by difficulty."""
        groups = defaultdict(list)
        for r in self.m("m_event_quest_sequence_group"):
            groups[r["EventQuestSequenceGroupId"]].append(r)
        sequences = defaultdict(list)
        for r in self.m("m_event_quest_sequence"):
            sequences[r["EventQuestSequenceId"]].append(r)
        seasons = defaultdict(list)
        for r in self.m("m_event_quest_labyrinth_season"):
            seasons[r["EventQuestChapterId"]].append(when(r["StartDatetime"], r["EndDatetime"]) | {"number": r["SeasonNumber"]})
        difficulty = {
            1: t("archive.schedule.normal"),
            2: t("archive.schedule.hard"),
            3: t("archive.schedule.very_hard"),
            4: t("archive.schedule.ex_hard"),
        }
        kinds = defaultdict(list)
        history = calendar_runs.event_history(self.region)
        regional = editions.catalogue(self.region)

        def level(kind, quest_ids):
            return {
                "name": difficulty.get(kind) or t("archive.schedule.numbered", kind=DIFFICULTY, n=kind),
                "quests": [
                    self.text("quest.name.", self.quests.get(q, {}).get("NameQuestTextId", 0))
                    or t("archive.schedule.numbered", kind=QUEST, n=q)
                    for q in quest_ids
                ],
            }

        for c in sorted(
            self.m("m_event_quest_chapter"), key=lambda r: (r["StartDatetime"], r["DisplaySortOrder"], r["EventQuestChapterId"])
        ):
            ident = c["EventQuestChapterId"]
            # Custom masters contain synthetic copies. Use the local history
            # once per chapter, regardless of which copies are playable.
            if ident >= editions.CHAPTER_STEP and ident % editions.CHAPTER_STEP in regional:
                continue
            group = c["EventQuestSequenceGroupId"]
            if ident in regional:
                group %= editions.CHAPTER_STEP
            levels = []
            for g in sorted(groups[group], key=lambda r: r["DifficultyType"]):
                ordered = sorted(sequences[g["EventQuestSequenceId"]], key=lambda r: r["SortOrder"])
                levels.append(level(g["DifficultyType"], [s["QuestId"] for s in ordered]))
            kind = EVENT_TYPES.get(c["EventQuestType"]) or t("archive.schedule.numbered", kind=TYPE, n=c["EventQuestType"])
            text_id = c.get("NameEventQuestTextId") or ident
            title = event_title(self.text("quest.event.chapter_title.", text_id) or EVENT_TITLE_FALLBACKS.get(text_id, ""))
            if not title:
                title = levels[0]["quests"][0] if levels and levels[0]["quests"] else t("archive.schedule.numbered", kind=kind, n=ident)
            if ident in regional:
                for run in regional[ident]:
                    # Preserve the optional Cage's detail link without assigning it a Global timeline slot.
                    window = when(run.start, run.end, calendar_runs.JP_LAUNCH if run.optional else self.launch)
                    art = self._event_art(run.banner)
                    if not art and run.banner == 900:
                        art = self.art(*event_bundles(512))
                    kinds[kind].append(
                        {
                            "id": run.key,
                            "chapter": ident,
                            "number": run.number if run.total > 1 else None,
                            "title": title,
                            "kind": kind + " · " + t("pods.patcher.jp_only") if run.optional else kind,
                            "optional": run.optional,
                            "when": window,
                            "runs": [window],
                            "art": art,
                            "seasons": [],
                            "shop": run.shop,
                            "levels": [level(d, ids) for d, ids in run.layout] if run.layout else levels,
                            "boxes": [
                                {
                                    "id": box,
                                    "ticket": ticket,
                                    "name": self.item(6, ticket)["name"],
                                    "art": self.art(f"ui/gacha/en/{asset}/banner.assetbundle"),
                                    "when": when(start, end, self.launch),
                                }
                                for box, ticket, asset, start, end in run.summons
                            ],
                        }
                    )
                continue
            banner = c["BannerAssetId"]
            art = self._event_art(banner)
            dates = calendar_runs.date_ranges(
                (c["StartDatetime"], c["EndDatetime"]), history.get(str(ident)), keep_runs=c["EventQuestType"] == 10
            )
            runs = [when(start, end, self.launch) for start, end in dates]
            kinds[kind].append(
                {
                    "id": ident,
                    "title": title,
                    "kind": kind,
                    "when": runs[0],
                    "runs": runs,
                    "art": art,
                    "levels": levels,
                    "seasons": seasons.get(ident, []),
                }
            )
        order = list(dict.fromkeys(EVENT_TYPES.values()))
        return [
            {"key": k, "label": k, "items": v}
            for k, v in sorted(kinds.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
        ]

    # ---- Home banners -----------------------------------------------------------
    @memo
    def banners(self) -> list[dict]:
        summon_titles = {s["id"]: s["title"] for m in self.summons() for s in m["items"]}
        found = []
        # A placeholder row whose target also has a dated row: a second banner for something that ran.
        dated = {(b["DestinationDomainType"], b["DestinationDomainId"]) for b in self.m("m_mom_banner") if b["StartDatetime"] < FOREVER}
        for b in self.m("m_mom_banner"):
            kind, target = b["DestinationDomainType"], b["DestinationDomainId"]
            name = ""
            if kind == SUMMON:
                name = summon_titles.get(target, "")
            elif kind == SHOP and target in self.shops_by_id:
                name = self.shop_name(self.shops_by_id[target])
            asset = b["BannerAssetName"]
            art = (
                self.art(f"ui/gacha/en/{asset}/mom_banner.assetbundle", f"ui/gacha/en/{asset}/banner.assetbundle")
                if kind == SUMMON
                else self.art(f"ui/mom_banner/en/mom_banner_{asset}.assetbundle")
                if asset
                else ""
            )
            if self.region == "jp" and kind != SUMMON and (source := HOME_BANNERS.get(asset)):
                native = self.art(home_bundle(asset), f"ui/quest/ja/mom_banner/{asset}.assetbundle")
                art = native or (source if source.endswith(".png") else art or self.art(source + ".assetbundle"))
                name = JP_HOME_TITLES.get(asset, name)
            if not art and kind == SUMMON and self.region == "jp":
                if asset == "limited_11" and target == 11:
                    art = self.art("ui/gacha/ja/limited_05/mom_banner.assetbundle")
                elif target in (22, 32) and b["StartDatetime"] == b["EndDatetime"]:
                    art = self.art("ui/information/ja/banner.assetbundle")
            if not art and asset and asset.startswith("event_mom_banner_"):
                art = self.art(f"ui/quest/en/mom_banner/{asset}.assetbundle")
                if not art and (door := CAMPAIGN_DOORS.get(asset)) and door.is_file():
                    art = door.name
            if not art and self.region == "jp" and asset == "item_917" and b["StartDatetime"] == b["EndDatetime"]:
                art = self.art("ui/information/ja/banner.assetbundle")
            window = when(b["StartDatetime"], b["EndDatetime"], self.launch)
            if self.region == "jp" and asset in JP_HOME_TITLES and window["limited"] and window["start"] < window["end"]:
                window["label"] = home_date(window["start"], window["end"])
                window["jst"] = True
            found.append(
                {
                    "id": b["MomBannerId"],
                    "first": b["StartDatetime"],
                    "kind": BANNER_TARGETS.get(kind) or t("archive.schedule.numbered", kind=TYPE, n=kind),
                    "domain": kind,
                    "target": target,
                    "name": name,
                    "asset": asset,
                    "art": art,
                    "when": window,
                    "also": b["StartDatetime"] >= FOREVER and (kind, target) in dated,
                }
            )
        return self.by_month(found, "first", self.launch)

    # ---- Other ------------------------------------------------------------------
    @memo
    def other(self) -> list[dict]:
        sections = []
        login = []
        for r in sorted(self.m("m_login_bonus"), key=lambda r: r["StartDatetime"]):
            asset = r["LoginBonusAssetName"]
            login.append(
                {
                    "id": r["LoginBonusId"],
                    "title": self.text("loginbonus.title.", asset) or t("archive.schedule.login_bonus", n=r["LoginBonusId"]),
                    "when": when(r["StartDatetime"], r["EndDatetime"]),
                    "art": self.art(f"ui/login_bonus/en/banner/{asset}.assetbundle"),
                }
            )
        sections.append({"key": "login", "label": t("archive.schedule.login_bonuses"), "items": login})
        sections.append(
            {
                "key": "arena",
                "label": t("archive.schedule.arena_seasons"),
                "items": [
                    {
                        "id": r["PvpSeasonId"],
                        "title": self.text("pvp.season.name.", f"{r['PvpSeasonId'] % 1000:03d}")
                        or t("archive.schedule.season", n=f"{r['PvpSeasonId'] % 1000:03d}"),
                        "when": when(r["SeasonStartDatetime"], r["SeasonEndDatetime"]),
                    }
                    for r in sorted(self.m("m_pvp_season"), key=lambda r: r["SeasonStartDatetime"])
                    if not r["IsInvalid"]
                ],
            }
        )
        sections.append(
            {
                "key": "hunt",
                "label": t("archive.schedule.subjugation_battles"),
                "items": [
                    {
                        "id": r["BigHuntScheduleId"],
                        "title": t("archive.schedule.subjugation_battle", n=r["BigHuntScheduleId"]),
                        "when": when(r["ChallengeStartDatetime"], r["ChallengeEndDatetime"]),
                    }
                    for r in sorted(self.m("m_big_hunt_schedule"), key=lambda r: r["ChallengeStartDatetime"])
                ],
            }
        )
        sections.append(
            {
                "key": "pass",
                "label": t("archive.schedule.mission_pass"),
                "items": [
                    {
                        "id": r["MissionPassId"],
                        "title": t("archive.schedule.mission_pass_numbered", n=i),
                        "when": when(r["StartDatetime"], r["EndDatetime"]),
                    }
                    for i, r in enumerate(sorted(self.m("m_mission_pass"), key=lambda r: r["StartDatetime"]), 1)
                ],
            }
        )
        effects = defaultdict(list)
        for r in self.m("m_quest_campaign_effect_group"):
            effects[r["QuestCampaignEffectGroupId"]].append(r)
        campaigns = []
        for r in self.m("m_quest_campaign"):
            effect = lambda e: QUEST_CAMPAIGNS.get(e["QuestCampaignEffectType"]) or t("archive.schedule.bonus")
            parts = [
                t("archive.schedule.rate", effect=effect(e), rate=f"{e['QuestCampaignEffectValue'] / 100:g}")
                if e["QuestCampaignEffectType"] in (1, 2)
                else effect(e)
                for e in effects[r["QuestCampaignEffectGroupId"]]
            ]
            effects_named = t("archive.schedule.list_separator").join(dict.fromkeys(parts))
            campaigns.append(
                {
                    "id": r["QuestCampaignId"],
                    "title": t("archive.schedule.quest_campaign", effects=effects_named)
                    if parts
                    else t("archive.schedule.quest_campaign_bonus"),
                    "when": when(r["StartDatetime"], r["EndDatetime"]),
                }
            )
        for r in self.m("m_enhance_campaign"):
            title = (
                t("archive.schedule.glorious_success") if r["EnhanceCampaignEffectType"] == 2 else t("archive.schedule.enhancement_bonus")
            )
            campaigns.append({"id": r["EnhanceCampaignId"], "title": title, "when": when(r["StartDatetime"], r["EndDatetime"])})
        sections.append(
            {"key": "campaigns", "label": t("archive.schedule.campaigns"), "items": sorted(campaigns, key=lambda c: c["when"]["start"])}
        )
        sections.append(
            {
                "key": "fortune",
                "label": t("archive.schedule.fortune_draws"),
                "items": [
                    {
                        "id": r["OmikujiId"],
                        "title": t("archive.schedule.fortune_draw", n=r["OmikujiId"]),
                        "when": when(r["StartDatetime"], r["EndDatetime"]),
                    }
                    for r in sorted(self.m("m_omikuji"), key=lambda r: r["StartDatetime"])
                ],
            }
        )
        sections.append(
            {
                "key": "comeback",
                "label": t("archive.schedule.welcome_back"),
                "items": [
                    {
                        "id": r["ComebackCampaignId"],
                        "title": away(r["ComebackJudgeDayCount"], r["GrantCampaignTermDayCount"]),
                        "when": when(r["ComebackJudgeStartDatetime"], r["ComebackJudgeEndDatetime"]),
                    }
                    for r in sorted(self.m("m_comeback_campaign"), key=lambda r: r["ComebackJudgeStartDatetime"])
                ],
            }
        )
        for s in sections:
            ran = [i for i in s["items"] if i["when"]["ran"]]
            s["hidden"] = len(s["items"]) - len(ran)
            s["items"] = ran
        return sections

    def find(self, tab: str, ident: int) -> dict | None:
        """One summon, event or shop by id."""
        return next((i for g in getattr(self, tab)() for i in g["items"] if i["id"] == ident), None)

    # ---- Timeline ---------------------------------------------------------------
    @memo
    def timeline(self) -> list[dict]:
        """What started each month, across every tab, linked to its entry."""
        entries = []
        posters = {}
        for m in self.summons():
            for s in m["items"]:
                if s.get("art"):
                    posters[f"/schedule?tab=summons#summon-{s['id']}"] = s["art"]
                entries.extend(
                    (r["start"], BANNER_TARGETS[SUMMON], s["title"], r["label"], f"/schedule?tab=summons#summon-{s['id']}")
                    for r in s["runs"]
                    if r["limited"]
                )
        for k in self.events():
            for e in k["items"]:
                if e.get("optional"):
                    continue
                event_link = f"/schedule?tab=events#event-{e['id']}"
                if e.get("art"):
                    posters[event_link] = e["art"]
                entries.extend((run["start"], e["kind"], e["title"], run["label"], event_link) for run in e["runs"] if run["limited"])
                entries.extend(
                    (
                        season["start"],
                        e["kind"],
                        t("archive.schedule.event_season", title=e["title"], n=season["number"]),
                        season["label"],
                        event_link,
                    )
                    for season in e["seasons"]
                    if season["limited"]
                )
        # Home art belongs to a specific run. Reuse matching shop and login
        # rows so a banner never adds a second copy of an existing opening.
        homes = {}
        if self.region == "jp":
            for group in self.banners():
                for b in group["items"]:
                    period = b["when"]
                    if b["asset"] in JP_HOME_TITLES and period["limited"] and period["start"] < period["end"]:
                        homes[b["domain"], b["target"], period["start"], period["end"]] = b
        slots = {}
        for m in self.shops():
            # An exchange runs with its summon.
            for s in m["items"]:
                window = s["when"]
                if window["limited"] and s["type"] != 4:
                    link = f"/schedule?tab=shops#shop-{s['id']}"
                    if home := homes.pop((SHOP, s["id"], window["start"], window["end"]), None):
                        slots[link, window["start"], s["name"]] = home
                    entries.append((window["start"], s["kind"], s["name"], window["label"], link))
        chapter_login = {r["LoginBonusId"] for r in self.m("m_login_bonus") if r["LoginBonusAssetName"] == "login_bonus_921"}
        for section in self.other():
            if section["key"] == "campaigns":
                continue
            link = f"/schedule?tab=other#{section['key']}"
            for i in section["items"]:
                window = i["when"]
                if not window["limited"]:
                    continue
                if (
                    section["key"] == "login"
                    and i["id"] in chapter_login
                    and (home := homes.pop((23, 178, window["start"], window["end"]), None))
                ):
                    slots[link, window["start"], i["title"]] = home
                entries.append((window["start"], section["label"], i["title"], window["label"], link))
        for home in homes.values():
            window = home["when"]
            link = f"/schedule?tab=banners#banner-{home['id']}"
            slots[link, window["start"], home["name"]] = home
            entries.append((window["start"], home["kind"], home["name"], window["label"], link))
        months = defaultdict(list)
        for start, kind, title, label, link in sorted(entries, key=lambda e: (e[0], e[1], e[2])):
            entry = {"kind": kind, "title": title, "label": label, "link": link}
            if link in posters:
                entry["art"] = posters[link]
            if home := slots.get((link, start, title)):
                entry.update(art=home["art"], home=home["id"], start=start, end=home["when"]["end"], home_date=home["when"]["label"])
            months[month(start + JST_OFFSET if home else start, self.launch)].append(entry)
        return [{"key": k, "label": month_label(k), "items": v} for k, v in sorted(months.items())]
