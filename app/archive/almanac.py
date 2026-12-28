"""Presentation data for the visual Schedule, independent of the active save.

The historical index keeps translated reward names and quantities. Join back
to the index's own master rows by shop, cell and possession order to obtain
art and links without guessing from names. The older index remains readable.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlencode

from bunker_text import t, t_count

from . import calendar_runs, editions
from .schedule import FOREVER, LAUNCH, day, month_label, month_short, when
from .words import resolve

LAST = int(datetime(2024, 5, 1, tzinfo=UTC).timestamp() * 1000)
KINDS = {"summons": "summon", "shops": "shop", "events": "event", "banners": "banner"}


def _launch(archive):
    # Match the original calendar's first week. Older Archive indexes have
    # no region field. Japan has completed arena seasons before Global opened.
    japan = calendar_runs.JP_LAUNCH
    if archive and calendar_runs.region(archive.master("m_mom_banner")) == "jp":
        return japan
    if archive and any(japan < r.get("SeasonEndDatetime", 0) < LAUNCH for r in archive.master("m_pvp_season") if not r.get("IsInvalid")):
        return japan
    return LAUNCH


def _regional(dates, launch):
    if dates and not dates.get("jst") and launch != LAUNCH and dates["start"] < LAUNCH:
        return dict(dates, label=resolve(when(dates["start"], dates["end"], launch)["label"]))
    return dates


def _month(ms, launch):
    return datetime.fromtimestamp(max(launch, ms) / 1000, UTC).strftime("%Y-%m")


def _window(dates, launch=LAUNCH):
    """A date range on the service calendar. Never graph placeholder years."""
    start, end = dates.get("start"), dates.get("end")
    if not isinstance(start, int) or not start or start >= LAST:
        return None
    end = end if isinstance(end, int) else start
    if end < launch:
        return None
    percent = lambda ms: round((max(launch, min(ms, LAST)) - launch) * 100 / (LAST - launch), 3)
    return [percent(start), percent(max(start, end))]


def _event_exchanges():
    # This is the same ordered pairing as Content's Record presets. In a
    # standalone reader the optional preset package may not be installed.
    try:
        config = json.loads(files("patcher").joinpath("config.json").read_text("utf-8"))
        from patcher.patch_masterdata import parse_id_list  # noqa: PLC0415 - optional patcher package in standalone reader

        return {
            chapter: shop
            for i in range(1, 6)
            for chapter, shop in zip(parse_id_list(config[f"EVENTS_REC_{i}"]), parse_id_list(config[f"SHOPS_EVENT_{i}"]), strict=False)
        }
    except (KeyError, TypeError, AttributeError, ImportError, OSError, ValueError):
        return {}


class Stock:
    """Small reverse maps. Only the entries of an open shop need reward images."""

    def __init__(self, archive):
        self.archive = archive
        self.launch = _launch(archive)
        self.root = Path(archive.art_root)
        master = archive.master
        self.inventory = {}
        self.purchases = {}
        self.promotions = {}
        self.stock = defaultdict(list)
        self.possessions = defaultdict(list)
        self.cover = {}
        self.exchanges = _event_exchanges()
        region = calendar_runs.region(master("m_mom_banner"))
        self.exchanges.update({r.key: r.shop for runs in editions.catalogue(region).values() for r in runs if r.shop and not r.optional})
        self.to_event = {v: k for k, v in self.exchanges.items()}

        cells = {r["ShopItemCellId"]: r["ShopItemId"] for r in master("m_shop_item_cell")}
        goods = {r["ShopItemId"]: r for r in master("m_shop_item")}
        for key, row in goods.items():
            group, variation = row.get("AssetCategoryId"), row.get("AssetVariationId")
            if group and variation:
                base = f"ui/shop_item/shopcategory{group:03d}/shop_item{group:03d}{variation:03d}"
                self.promotions[key] = base
        groups = defaultdict(list)
        for entry in sorted(master("m_shop_item_cell_group"), key=lambda r: r["SortOrder"]):
            item = cells.get(entry["ShopItemCellId"])
            if item in goods:
                groups[entry["ShopItemCellGroupId"]].append(item)
        for row in sorted(master("m_shop_item_content_possession"), key=lambda r: r["SortOrder"]):
            self.possessions[row["ShopItemId"]].append((row["PossessionType"], row["PossessionId"], row["Count"]))
        for row in master("m_shop"):
            ident = row["ShopId"]
            keys = groups[row["ShopItemCellGroupId"]]
            self.stock[ident] = keys
            prices = {goods[k]["PriceId"] for k in keys if goods[k]["PriceType"] == 1 and goods[k]["Price"]}
            if len(prices) == 1:
                self.purchases[ident] = next(iter(prices))

        def register(kind, key, family, asset, link=""):
            self.inventory[kind, key] = (family, asset, link)

        for kind, table, id_key, folder, prefix in (
            (5, "m_material", "MaterialId", "material", "material"),
            (6, "m_consumable_item", "ConsumableItemId", "consumable_item", "consumable"),
            (13, "m_important_item", "ImportantItemId", "important_item", "important"),
        ):
            for row in master(table):
                asset = f"{prefix}{row['AssetCategoryId']:03d}{row['AssetVariationId']:03d}"
                link = ""
                if row.get("ReportId"):
                    link = "/records?tab=reports&q=" + str(row["ReportId"])
                elif row.get("CageMemoryId"):
                    link = "/records?tab=archives&q=" + str(row["CageMemoryId"])
                register(kind, row[id_key], folder, asset, link)
        for row in master("m_weapon"):
            if row["WeaponCategoryType"] == 1:
                asset = f"wp{row['WeaponType']:03d}{row['AssetVariationId']:03d}"
                register(2, row["WeaponId"], "weapon", asset, "/records?tab=weapons&q=" + asset)
        for row in master("m_thought"):
            ident = row["ThoughtAssetId"]
            register(14, row["ThoughtId"], "thought", f"thought{ident:06d}", "/records?tab=debris&q=" + str(ident))
        parts = {r["PartsGroupId"]: r["PartsGroupAssetId"] for r in master("m_parts_group")}
        for row in master("m_parts"):
            group = row["PartsGroupId"]
            if group in parts:
                register(4, row["PartsId"], "memory", f"memory{parts[group]:03d}", "/records?tab=memoirs&q=" + str(group))

    def image(self, family, asset):
        key = family, asset
        if key not in self.cover:
            sizes = ("full", "standard") if family == "weapon" else ("standard", "icon", "portrait")
            paths = [f"ui/{family}/{asset}/{asset}_{suffix}.assetbundle" for suffix in sizes]
            self.cover[key] = next((p for p in paths if (self.root / p).is_file()), "")
        return self.cover[key]

    def promotion(self, key):
        base = self.promotions.get(key)
        if not base:
            return ""
        if base not in self.cover:
            self.cover[base] = next(
                (base + tail for tail in ("_full.assetbundle", "_standard.assetbundle") if (self.root / (base + tail)).is_file()), ""
            )
        return self.cover[base]

    def price_art(self, shop):
        ident = self.purchases.get(shop)
        if ident:
            entry = self.inventory.get((6, ident))
            if entry:
                return self.image(entry[0], entry[1])
        return next((art for key in self.stock.get(shop, []) if (art := self.promotion(key))), "")

    def reward(self, key, item, promo):
        kind, ident, _ = key
        link = item.get("link", "")
        art = ""
        if link.startswith(("/costume/", "/companion/")):
            _, family, asset = link.split("/")
            art = self.image(family, asset)
        elif kind == 16:
            # Monthly passes use the store offer card, not a consumable icon.
            art = promo
        elif kind in (11, 12):
            art = self.image("gem", "gem")
        else:
            entry = self.inventory.get(({8: 2, 10: 4}.get(kind, kind), ident))
            if entry:
                family, asset, url = entry
                art = self.image(family, asset)
                if url and (family != "weapon" or art or self.archive.weapon_name(asset)):
                    link = url
        return dict(item, art=art, link=link, type=kind, possession_id=ident)

    def lineup(self, shop):
        keys = self.stock.get(shop["id"], [])
        items = shop.get("items", [])
        lines = []
        for i, sale in enumerate(items):
            products = sale.get("gets", [])
            key = keys[i] if len(keys) == len(items) else None
            refs = self.possessions.get(key, [])
            promo = self.promotion(key)
            if len(refs) == len(products) and all(p["count"] == k[2] for k, p in zip(refs, products, strict=True)):
                products = [self.reward(k, p, promo) for k, p in zip(refs, products, strict=True)]
            lines.append(dict(sale, gets=products, promo=promo))
        return dict(shop, items=lines, art=self.price_art(shop["id"]))


def _row(tab, item, group, stock):
    kind = KINDS.get(tab, tab)
    ident = item.get("id", "")
    href = f"/schedule/{kind}/{ident}" if tab in ("events", "summons", "shops") else ""
    launch = stock.launch
    dates = _regional(item.get("when"), launch) or {}
    label = dates.get("label") or ""
    windows = [dates]
    tag = item.get("kind", group["label"])
    title = item.get("title") or item.get("name") or ""
    art, tags = item.get("art", ""), []
    if tab == "summons":
        windows = [_regional(d, launch) for d in item["runs"] if d["ran"] or not item["ran"]]
        if item.get("additional"):
            label = item["opening"] or t("archive.schedule.no_date")
            if item["paid"]:
                tags.append(t("archive.schedule.paid_gems"))
            windows = [{"start": item["first"]}]
        else:
            label = " · ".join(d["label"] for d in windows) or t("archive.schedule.no_date")
            if item["exchange"]:
                tags.append(t("archive.schedule.exchange_dates"))
            if not item["english"] and (not item["runs"] or not item["runs"][0]["ran"]):
                tags.append(t("archive.schedule.no_english_art"))
        art = art or item.get("hero", "")
    elif tab == "events":
        if item.get("number"):
            tags.append(t("pods.patcher.event_run", n=item["number"]))
        if item.get("season_count"):
            tags.append(t_count("archive.schedule.season_count", item["season_count"]))
    elif tab == "shops":
        art = stock.price_art(ident)
        tags.append(t_count("archive.schedule.item_count", item["item_count"]))
    elif tab == "banners":
        target = {1: "summon", 2: "shop"}.get(item["domain"])
        if target == "shop" and item["target"] not in stock.stock:
            tags.append(t("archive.visual.shop_unlisted"))
            href = "/schedule?tab=shops"
        elif target:
            href = f"/schedule/{target}/{item['target']}"
        if not title:
            title = item["kind"] + " · " + str(item["target"])
        if item["also"]:
            tags.append(t("archive.schedule.dated_elsewhere"))
        elif not dates["ran"] and not art:
            tags.append(t("archive.schedule.no_english_art"))
    bars = [window for d in windows if (window := _window(d, launch))]
    years = sorted(
        {str(datetime.fromtimestamp(max(launch, d["start"]) / 1000, UTC).year) for d in windows if d.get("start") and d["start"] < FOREVER}
    )
    month = str(group["key"])
    if launch != LAUNCH and month == _month(LAUNCH, launch):
        month = _month(item.get("first", dates.get("start", LAUNCH)), launch)
    return {
        "key": f"{kind}-{ident}",
        "group": month,
        "tag": tag,
        "title": title,
        "art": art,
        "date": label,
        "href": href,
        "badges": tags,
        "years": years,
        "spans": bars,
        "icon": kind,
    }


def cards(groups, tab, stock):
    """Build the card rows for a Schedule tab from grouped entries."""
    rows = []
    for group in groups:
        for item in group["items"]:
            row = _row(tab, item, group, stock)
            if tab == "other":
                row["key"] = f"{group['key']}-{item.get('id', '')}-{len(rows)}"
                if row["date"] != item["when"]["label"]:
                    row["original_date"] = item["when"]["label"]
            rows.append(row)
    return rows


def _run_dates(archive):
    """Join legacy timeline entries back to their indexed windows without parsing localized dates.

    Old databases only store a target, title and date label on the combined
    timeline. Read the precise times from the same source tabs that built it.
    Two distinct runs can share a day label. Consume them in start order.
    """
    dates = defaultdict(list)
    if archive:
        for tab in ("summons", "events", "shops", "other"):
            for group in archive.schedule(tab).tabs[tab]:
                for item in group["items"]:
                    target = (group["key"], resolve(item["title"])) if tab == "other" else (f"{KINDS[tab]}-{item['id']}", "")
                    periods = item["runs"] if tab == "summons" else [*(item.get("runs") or [item["when"]]), *item.get("seasons", ())]
                    for period in periods:
                        if period["limited"]:
                            dates[(*target, resolve(period["label"]))].append((period["start"], period["end"]))
    return {key: deque(sorted(values)) for key, values in dates.items()}


def timeline(groups, by_tab, archive=None):
    """Use the *specific* run on the timeline, not the first run of a banner."""
    by_key, by_date = {}, {}
    dates = _run_dates(archive)
    launch = _launch(archive)
    for tab, rows in by_tab.items():
        if tab == "other":
            for row in rows:
                by_date[row["group"], row["title"], row.get("original_date", row["date"])] = row
        else:
            by_key.update((row["key"], row) for row in rows)
    rows = []
    for group in groups:
        for item in group["items"]:
            fragment = item["link"].partition("#")[2]
            entry = by_key.get(fragment) or by_date.get((fragment, item["title"], item["label"]), {})
            href = entry.get("href") or item["link"]
            if entry.get("icon") == "other":
                href = "/schedule?tab=other#" + entry["key"]
            target = (fragment, item["title"] if entry.get("icon") == "other" else "", item["label"])
            periods = dates.get(target)
            start, end = periods.popleft() if periods else (0, 0)
            if "home" in item:
                start, end = item["start"], item["end"]
            span = _window({"start": start, "end": end}, launch)
            month = _month(start, launch) if span and "home" not in item else group["key"]
            label = _regional({"start": start, "end": end, "label": item["label"]}, launch)["label"] if span else item["label"]
            if span and start == end:
                label = resolve(day(start)) + " · " + t("archive.schedule.date_only")
            rows.append(
                {
                    "key": "run-" + str(len(rows)),
                    "group": month,
                    "tag": item["kind"],
                    "start": max(start, launch) if span else None,
                    "end": min(end, LAST) if span else None,
                    "lane": "arena" if fragment == "arena" else entry.get("icon", "other"),
                    "title": item["title"],
                    "date": item.get("home_date", label),
                    "art": item["art"] if "home" in item else entry.get("art", ""),
                    "icon": entry.get("icon", "other"),
                    "href": href,
                    "badges": [],
                    "years": [month[:4]],
                    "spans": [span] if span else entry.get("spans", []) if item["label"] == entry.get("date") else [],
                }
            )
    return rows


def shelf(tab, items, groups):
    """Build the Schedule shelf view with rows, groups and years for one tab."""
    sections = []
    # A Japanese legacy index buckets the first five months under July.
    missing = {row["group"] for row in items} - {str(g["key"]) for g in groups}
    if missing:
        groups = [{"key": k, "label": resolve(month_label(k))} for k in sorted(missing)] + groups
    for g in groups:
        entries = [r for r in items if r["group"] == str(g["key"])]
        sections.append(
            {
                "key": str(g["key"]),
                "label": g["label"],
                "count": len(entries),
                "note": t("archive.schedule.more_undated", n=g["hidden"]) if g.get("hidden") else "",
            }
        )
    years = sorted({y for r in items for y in r["years"]})
    return {"rows": items, "groups": sections, "years": years, "tab": tab, "mode": KINDS.get(tab, tab)}


def _summon_detail(item, summon_list):
    """Read only the server row that matches this entry and its artwork."""
    if not summon_list or not item.get("asset"):
        return {}
    try:
        data = json.loads(Path(summon_list).with_name("summon-details.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    row = data.get(str(item["id"])) if isinstance(data, dict) else None
    if not isinstance(row, dict) or row.get("asset") != item["asset"]:
        return {}
    return row


def _ids(values):
    return values if isinstance(values, list) and all(type(i) is int and i > 0 for i in values) else []


def _featured_without_shop(stock, detail):
    """Show server lineups and their paired weapons even without an exchange."""
    owners = _ids(detail.get("costumes"))
    weapons = _ids(detail.get("weapons"))
    pairs = detail.get("pairs")
    if detail.get("asset") == "limited_162" and weapons:
        owners, pairs = [], {}
    elif not owners or (not weapons and not detail.get("only")) or not isinstance(pairs, dict):
        return
    assets = {
        r["CostumeId"]: f"ch{r['ActorSkeletonId']:03d}{r['AssetVariationId']:03d}"
        for r in stock.archive.master("m_costume")
        if r["CostumeId"] in owners
    }

    def weapon(ident):
        row = stock.inventory.get((2, ident))
        if row:
            name = stock.archive.weapon_name(row[1])
            if name:
                yield stock.reward((2, ident, 1), {"name": name, "count": 1}, "")

    for ident in owners:
        asset = assets.get(ident)
        name = stock.archive.text("costume.name." + asset) if asset else ""
        if name:
            item = {"name": " ".join(name.replace("\\n", " ").split()), "count": 1, "link": "/costume/" + asset}
            yield stock.reward((1, ident, 1), item, "")
        paired = pairs.get(str(ident))
        if type(paired) is int and paired > 0:
            yield from weapon(paired)
    for ident in weapons:
        yield from weapon(ident)


def entry(stock, archive, item, rows, tab, story, summons, summon_list=None):
    """Enhance one resolved entry. Never mutate the cached historical rows."""
    if stock.launch != LAUNCH:
        item = item.copy()
        if "when" in item:
            item["when"] = _regional(item["when"], stock.launch)
        for name in ("runs", "seasons"):
            if name in item:
                item[name] = [_regional(d, stock.launch) for d in item[name]]
    kind = KINDS[tab]
    key = f"{kind}-{item['id']}"
    at = next(i for i, r in enumerate(rows) if r["key"] == key)
    lead = rows[at]
    shops, links, features = [], [], {}
    if tab == "summons":
        shops = [stock.lineup(shop) for shop in item["shops"]]
        if item.get("related"):
            target = item["related"]
            links.append((t("common.visual.related_summon") + " · " + target["title"], f"/schedule/summon/{target['id']}"))
    elif tab == "shops":
        shops = [stock.lineup(item)]
        event = stock.to_event.get(item["id"])
        if event:
            source = archive.schedule("events").find("events", event)
            if source:
                links.append((source["title"], "/schedule/event/" + str(event)))
        for group in summons.tabs["summons"]:
            links.extend(
                (resolve(banner["title"]), "/schedule/summon/" + str(banner["id"]))
                for banner in group["items"]
                if any(shop["id"] == item["id"] for shop in banner["shops"])
            )
    else:
        for chapter in story["dialogue"].get("vid", {}).get("rows", []):
            if chapter.get("related") == f"/schedule/event/{item.get('chapter', item['id'])}":
                links.append((t("archive.visual.read_story"), chapter["href"]))
                if chapter.get("partner"):
                    links.append((t("archive.visual.written"), chapter["partner"]))
                break
        exchange = item.get("shop") or stock.exchanges.get(item["id"])
        if exchange:
            found = archive.schedule("shops").find("shops", exchange)
            if found:
                shops = [stock.lineup(found)]
    # Multiple volumes use the same medal. Keep the full exchange below the
    # featured section, but only feature sales for this volume and their paired weapons.
    detail = _summon_detail(item, summon_list) if tab == "summons" else {}
    roster = set(_ids(detail.get("costumes"))) if detail.get("only") is True else None
    # The source notices use fixed PST. Count costumes once, even though
    # each has a separate weapon card. Leave the archive's UTC sort key alone.
    jumpstart = tab == "summons" and item.get("asset") in ("limited_42", "limited_411", "limited_491", "limited_492")
    free_festival = tab == "summons" and item.get("asset") == "limited_65"
    countdown = tab == "summons" and item.get("asset") in ("limited_499", "limited_500")
    daily_weapon = tab == "summons" and item.get("asset") == "limited_162"
    japan = detail.get("japan") is True
    if (
        (jumpstart or free_festival or countdown or daily_weapon)
        and type(item.get("first")) is int
        and item["first"] < FOREVER
        and (japan or item["first"] >= LAUNCH)
    ):
        hours, zone = (9, "JST") if japan else (-8, "PST")
        local = datetime.fromtimestamp((item["first"] + hours * 3600000) / 1000, UTC)
        item = dict(item, opening=local.strftime("%Y-%m-%d %H:%M ") + zone)
    if (
        free_festival
        or countdown
        or (not shops and item.get("additional") and not item.get("medal") and (jumpstart or detail.get("weapons")))
    ):
        for product in _featured_without_shop(stock, detail):
            if product.get("link"):
                features.setdefault(product["link"], product)
    for shop in shops:
        if tab != "shops":
            links.append((shop["name"], "/schedule/shop/" + str(shop["id"])))
            for sale in shop["items"]:
                if roster and not any(p.get("type") == 1 and p.get("possession_id") in roster for p in sale["gets"]):
                    continue
                for product in sale["gets"]:
                    if product.get("link"):
                        features.setdefault(product["link"], product)
    return {
        "tab": tab,
        "lead": lead,
        "item": item,
        "shops": shops,
        "features": list(features.values()),
        "links": links,
        "guaranteed_pool": len(roster) if (jumpstart or free_festival or countdown) and roster else 0,
        "daily_weapon": daily_weapon,
        "countdown": countdown,
        "japan": japan,
        "art": item.get("hero") or lead["art"],
        "position": at + 1,
        "total": len(rows),
        "before": rows[at - 1]["href"] if at else "",
        "after": rows[at + 1]["href"] if at + 1 < len(rows) else "",
        "back": "/schedule?" + urlencode({"tab": tab, "focus": key}),
        "axis": [resolve(month_short(stock.launch)), "2022", "2023", resolve(month_short(LAST - 1))],
    }
