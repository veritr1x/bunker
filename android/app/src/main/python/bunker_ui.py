"""Shared, read-only presentation data for Pod Programs.

Every image resolves to a specific installed bundle. The routes accept only a
known family and an id, never a filename supplied by the browser. No profile
is needed for the artwork, collection catalogue or base stat comparisons.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import FileResponse
from pod_database import database_uri

NAMES = {
    "costume": "playable_costumes",
    "weapon": "weapons",
    "companion": "companions",
    "memoir": "parts",
    "debris": "thoughts",
    "character": "playable_characters",
    "material": "materials",
    "consumable": "consumables",
    "important": "important_items",
    "summon": "gacha_banners",
    "event": "event_quests",
    "chapter": "main_quests",
    "shop": "shops",
}
SYMBOLS = {
    "gem": "gem/gem/gem_standard",
    "mission": "mission_point/mission_point/mission_point_standard",
}
ACTORS = {"costume": "ch", "weapon": "wp", "companion": "cm"}
FOLDERS = {"memoir": "memory", "debris": "thought", "consumable": "consumable_item", "important": "important_item", "material": "material"}


def enabled(request):
    """Desktop reads the running launcher. Phone hosts send the preference on open."""
    preference = getattr(request.app.state, "new_design", None)
    return preference() is True if preference is not None else request.cookies.get("lunar_design", "new") == "new"


@lru_cache(maxsize=20)
def _read(path, changed):
    value = json.loads(path.read_bytes())
    return value if isinstance(value, list) else {int(row["id"]): row for row in value["records"]}


def _data(path):
    try:
        return _read(path, path.stat().st_mtime_ns)
    except (OSError, ValueError, TypeError, KeyError):
        # Names are built lazily. An editor must still open without its pictures.
        return {}


def names(family):
    """Return the name index for the given catalogue family."""
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    if family not in NAMES:
        return {}
    return _data(Path(config.NAMES_DIR) / (NAMES[family] + ".json"))


def _table(name):
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    return _data(Path(config.MASTERDATA_DIR) / ("EntityM" + name + "Table.json"))


def groups():
    """Preserve the order of every collection bonus in the installed data."""
    collections = {}
    for row in sorted(_table("CostumeCollectionBonusGroup"), key=lambda x: x["SortOrder"]):
        collections.setdefault(row["CollectionBonusGroupId"], []).append(row["CostumeId"])
    return dict(sorted(collections.items()))


def chapter(row):
    """Return the season and ordered chapter number for a master-data row."""
    season = int(row.get("MainQuestSeasonId", 0))
    number = 100 * int(row.get("route_sort_order", 0)) + int(row.get("chapter_sort_order", 0))
    return season, number


def entry(family, row):  # noqa: PLR0911 - many catalogue link shapes, each an early return
    """Return the Archive link for a row, or an empty string when none exists."""
    asset = row.get(family + "_actor_asset_id", "")
    if family in ("costume", "companion") and re.fullmatch(ACTORS[family] + r"[0-9]{6}", asset or ""):
        return f"/{family}/{asset}"
    if family == "character":
        return "/characters/" + str(row["id"])
    if family == "weapon":
        # An evolution can change the display name and even borrow another
        # model. Its text key identifies the story in both editions.
        match = re.search(r"\b((?:replace\.)?wp[0-9]{6})\b", row.get("matched_text_key") or "")
        key = match.group(1) if match else _standard(family, row)
        if not key and row.get("name_found") and row.get("name") not in ("", "-"):
            key = quote(row["name"], safe="")
        return "/records?tab=weapons&q=" + key if key else ""
    if family == "memoir" and row.get("PartsGroupId"):
        return "/records?tab=memoirs&q=" + str(row["PartsGroupId"])
    if family == "debris" and row.get("ThoughtAssetId"):
        return "/records?tab=debris&q=" + str(row["ThoughtAssetId"])
    if family == "important":
        if row.get("ReportId"):
            return "/records?tab=reports&q=" + str(row["ReportId"])
        if row.get("CageMemoryId"):
            return "/records?tab=archives&q=" + str(row["CageMemoryId"])
    if family == "chapter":
        season, number = chapter(row)
        if season and number:
            return f"/story/main/{season}/{number}"
    if family == "summon" and row.get("DestinationDomainId"):
        return "/schedule/summon/" + str(row["DestinationDomainId"])
    if family in ("shop", "event"):
        return f"/schedule/{family}/" + str(row["id"])
    return ""


def _standard(family, row):
    if family in ACTORS:
        asset = row.get(family + "_actor_asset_id", "")
        if re.fullmatch(ACTORS[family] + r"[0-9]{6}", asset or ""):
            return asset
    if family == "memoir" and row.get("parts_group_asset_id"):
        return f"memory{int(row['parts_group_asset_id']):03d}"
    if family == "debris" and row.get("ThoughtAssetId"):
        return f"thought{int(row['ThoughtAssetId']):06d}"
    if family in ("consumable", "material"):
        code = str(row.get("lookup_key", ""))
        if code.isdigit():
            return family + code.zfill(6)
    if family == "important" and row.get("AssetCategoryId") is not None:
        return f"important{int(row['AssetCategoryId']):03d}{int(row['AssetVariationId']):03d}"
    return ""


# Confirmed exact same-name medal variants in both English and Japanese.
# Use only the art. Never substitute the rerun item ID, term, price or count.
_MEDAL_RERUNS = {"110045": "110218", "110047": "110219", "110085": "110235"}


def _icon_variants(family, row):
    own = _standard(family, row)
    if own:
        yield own
    if family == "consumable":
        other = _MEDAL_RERUNS.get(str(row.get("lookup_key")))
        if other:
            yield "consumable" + other


def pictures(family, key, large, languages):  # noqa: PLR0911 - candidate generator has many early exits
    """Candidates in fidelity order, all for the same entity."""
    if family == "symbol":
        if key in SYMBOLS:
            yield SYMBOLS[key]
        return
    if family == "photo" and key in ("3024202", "3026202", "3021303"):
        yield f"photo_gallery/original/photo{key}"
        return
    if family == "still" and re.fullmatch(r"[123][0-9]{6}", key):
        yield f"still/season{key[0]}/still_main_{key}"
        return
    if family in ("costume-scene", "character-scene"):
        # Resolve from the game's IDs, never a translated character name or
        # the order of the costume grid. Guests have no Reports of their own.
        if not re.fullmatch(r"[0-9]{1,12}", key):
            return
        outfits = names("costume")
        if family == "character-scene":
            character = int(key)
            outfit = next((r for r in outfits.values() if r.get("CharacterId") == character), {})
        else:
            outfit = outfits.get(int(key), {})
            character = outfit.get("CharacterId")
        if character:
            for report in _table("Report"):
                if report.get("CharacterId") != character or report.get("ReportNumber") != 1:
                    continue
                asset = report.get("ReportAssetId")
                if isinstance(asset, int) and asset > 0:
                    yield f"library/report/{asset:06d}/report{asset:06d}_full"
                    break
        # Some asset packs omit the library. Keep the art tied to this
        # exact outfit, even when two guests share a skeleton.
        base = _standard("costume", outfit)
        if base:
            for variant in ("full", "gacha", "large", "standard"):
                yield f"costume/{base}/{base}_{variant}"
        return
    if family == "actor" and re.fullmatch(r"ch[0-9]{6}", key):
        family, row = "costume", {"costume_actor_asset_id": key}
    elif not re.fullmatch(r"[0-9]{1,12}", key):
        return
    else:
        row = names(family).get(int(key), {})
    if not row:
        return
    if family == "character":
        row = next((r for r in names("costume").values() if r.get("CharacterId") == int(key)), {})
        family = "costume"
    if family == "summon":
        asset = row.get("BannerAssetName", "")
        if re.fullmatch(r"[a-zA-Z0-9_]+", asset or ""):
            for language in languages:
                for kind in ("banner", "mom_banner") if large else ("mom_banner", "banner"):
                    yield f"gacha/{language}/{asset}/{kind}"
        return
    if family == "event" and row.get("BannerAssetId"):
        from archive.regions import event_art  # noqa: PLC0415 - deferred: only needed for event banner art

        for language in languages:
            yield from event_art(int(row["BannerAssetId"]), language)
        return
    if family == "chapter":
        season, number = chapter(row)
        if season and number:
            # Interludes and some prologues have no dedicated still. The
            # opening image on this same route serves as its cover.
            route = number // 100
            cover = {(1, 1): 1, (2, 1): 16, (2, 2): 24, (3, 1): 32}.get((season, route))
            # Both route prologue bundles (15, 23) decode to a black frame.
            primary = cover if int(key) in (15, 23) and season == 2 else int(key)
            for chapter_id in dict.fromkeys((primary, cover)):
                if chapter_id is not None:
                    for index in (1, 2):
                        yield f"still/season{season}/still_main_{season}{route}{chapter_id:03d}{index:02d}"
        return
    for asset in _icon_variants(family, row):
        prefix = f"{FOLDERS.get(family, family)}/{asset}/{asset}_"
        if large:
            if family == "costume":
                yield prefix + "gacha"
            yield prefix + "full"
            yield prefix + "large"
        yield prefix + "standard"
        if family in ("material", "consumable", "important"):
            yield prefix + "icon"
        if family == "costume":
            yield prefix + "portrait"


@lru_cache(maxsize=2)
def _textures(revision, cache):
    from android_deckbuilder import _portrait_source  # noqa: PLC0415 - deferred: keeps Deck Builder engine out of startup
    from archive.media import Textures  # noqa: PLC0415 - deferred: archive media machinery loaded on demand

    source = _portrait_source()
    if source and source[0] == revision:
        return Textures(revision / "assetbundle", cache, source[1])
    return None


def picture(family: str, key: str, size: str):
    """Return the picture response for an entity and size, or raise 404."""
    import bunker_text  # noqa: PLC0415 - deferred: only needed for picture text language
    from android_archive import revision_root  # noqa: PLC0415 - deferred: archive runtime loaded on demand
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    if size not in ("thumb", "view"):
        raise HTTPException(404)
    revision = revision_root(Path(config.ASSETS_DIR).parent)
    textures = _textures(revision, Path(config.DATA_DIR) / "program-art")
    if textures:
        code = bunker_text.language().split("-")[0].lower()
        preferred = code if code in ("ja", "ko") else "en"
        languages = dict.fromkeys((preferred, "en", "ja", "ko"))
        for item in pictures(family, key, size == "view", languages):
            try:
                png = textures.png("ui/" + item + ".assetbundle", size)
            except (ValueError, FileNotFoundError):
                continue
            return FileResponse(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})
    if family == "event" and re.fullmatch(r"[0-9]{1,12}", key):
        from archive.regions import event_campaign  # noqa: PLC0415

        banner = names(family).get(int(key), {}).get("BannerAssetId")
        if banner and (campaign := event_campaign(int(banner))):
            return FileResponse(campaign, headers={"Cache-Control": "private, max-age=86400"})
    raise HTTPException(404)


# Series in the original catalogue are a display grouping, distinct from
# master bonus groups. Stable costume ids allow the same family to be found
# when a region or language pack supplies different display names.
_SERIES = {
    "Abstract": [
        31004,
        31010,
        31026,
        32000,
        32003,
        32004,
        32012,
        32031,
        33000,
        33002,
        33014,
        33018,
        34002,
        34003,
        34005,
        34031,
        34038,
        35001,
        35003,
        35006,
        35038,
    ],
    "Abyssal": [
        31019,
        31028,
        31031,
        32015,
        32019,
        32020,
        32027,
        32036,
        33017,
        33019,
        33028,
        34026,
        34032,
        34037,
        34045,
        34046,
        35017,
        35024,
        35029,
    ],
    "Alternate": [32025, 33023],
    "Bloodless": [31008, 31014, 33012, 33021, 35009],
    "Bloody": [32005, 32014, 32016, 33003, 33010, 33015, 34015, 34028, 35011, 35013],
    "Caged": [35019],
    "Celebratory": [
        31013,
        31018,
        31024,
        31025,
        32007,
        32013,
        32017,
        33007,
        33022,
        34013,
        34014,
        34020,
        34021,
        34029,
        34035,
        34036,
        35008,
        35018,
        35025,
        35026,
    ],
    "Dissenting": [21000, 22000, 22001, 22002, 23000, 23001, 24000, 24001, 24002, 25000, 25001],
    "Divergent": [31000, 31001, 31002, 32002, 33001, 34000, 35000],
    "Divine": [31030, 32026, 33033, 34041, 35034],
    "Fabled": [31021, 31022, 32021],
    "False Guardian": [22007, 24007, 25009],
    "Festive": [31029, 31034, 32030, 33027, 34042, 34047, 34048, 35031, 35037],
    "Fractured": [31005, 31015, 32008, 33009, 33011, 33013, 34022, 34023, 35027],
    "Frozen-Heart": [51001, 51002, 51003, 52001, 52002, 53001, 53002, 54001, 54002, 55001, 55002, 55003],
    "Guardian": [
        21003,
        21004,
        21005,
        22003,
        22005,
        22006,
        22008,
        22009,
        22010,
        23005,
        23006,
        23007,
        23008,
        24005,
        24006,
        24009,
        25002,
        25003,
        25007,
        25008,
    ],
    "Insightful": [32018],
    "Intoner": [34004, 35005],
    "Isolated": [25005],
    "Lacrima": [31009, 33006, 33016, 34016, 35014],
    "Mechanical": [33024, 34001, 34012, 34043, 35002, 35028, 35032, 35033],
    "Mock": [34010],
    "New Year's": [31011, 31033, 32011, 32024, 32035, 33020, 33032, 34019, 34034, 35012, 35023, 35036],
    "Oathbound": [32032, 33029, 34044],
    "Patriotic": [32001],
    "Phantasmal": [31027, 33025, 34024, 34025, 34040, 35015],
    "Praying": [24003],
    "Progenitor": [21002],
    "Puzzling": [22004],
    "Reborn": [
        41000,
        41001,
        41002,
        41003,
        42000,
        42001,
        42002,
        42003,
        43000,
        43001,
        43002,
        43003,
        44000,
        44001,
        44002,
        44003,
        44004,
        45000,
        45001,
        45002,
        45003,
    ],
    "Scheming": [34030],
    "Shadowbound": [31023, 33030, 34039, 35020],
    "Shattered": [24008],
    "Simulacrum": [34011],
    "Soulful": [23004],
    "Summer": [25006, 31016, 31017, 32006, 32028, 32029, 33005, 33026, 34009, 34027, 35016, 35030],
    "The Aerie": [21001],
    "Vengeful": [24004],
    "Virtuous": [31020],
    "Yuletide": [31032, 32009, 32022, 32023, 32033, 32034, 33031, 34017, 34018, 34033, 35010, 35021, 35022, 35035],
}
_SERIES_BY_ID = {ident: label for label, members in _SERIES.items() for ident in members}


def bonuses():
    """Installed quest assignments and all five values, with no player assumptions."""
    effect = {r["CollectionBonusEffectId"]: r for r in _table("CollectionBonusEffect")}
    assignment = {r["CollectionBonusQuestAssignmentId"]: r for r in _table("CollectionBonusQuestAssignment")}
    chapters = {}
    for group in _table("CollectionBonusQuestAssignmentGroup"):
        rule = assignment.get(group.get("CollectionBonusQuestAssignmentId"), {})
        chapter_id = rule.get("MainQuestChapterId")
        if chapter_id:
            chapters.setdefault(group["CollectionBonusQuestAssignmentGroupId"], []).append(chapter_id)
    chapter_info = names("chapter")
    result = {}
    for row in _table("CostumeCollectionBonus"):
        params = effect.get(row.get("CollectionBonusEffectId"))
        if not params:
            continue
        scope = []
        for cid in chapters.get(row.get("CollectionBonusQuestAssignmentGroupId"), []):
            info = chapter_info.get(cid, {})
            season, order = chapter(info)
            scope.append(
                {
                    "id": cid,
                    "season": season,
                    "number": order % 100 if order else None,
                    "name": info.get("name"),
                    "link": entry("chapter", info),
                }
            )
        result[row["CollectionBonusGroupId"]] = {
            "type": params.get("CollectionBonusEffectType"),
            "chapters": scope,
            "levels": [params.get(f"Amount{i:02d}") for i in range(5)],
        }
    return result


def growth(family: str, ident: int):
    """Derive each integer level, including the four limit-break caps.

    Never interpolate between unrelated status samples.
    """
    from deckbuilder import power  # noqa: PLC0415 - deferred: keeps Deck Builder engine out of startup
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    if family not in ("costume", "weapon") or ident not in names(family):
        raise HTTPException(404)
    try:
        path = Path(config.find_master_data_bin())
        tables = _master(path, path.stat().st_mtime_ns)
        rarity = names(family)[ident]["RarityType"]
        fn = tables.idx(family.title() + "Rarity", "RarityType")[rarity]["MaxLevelNumericalFunctionId"]
        caps = [power.calc_parameter(*tables.nf(fn), level) for level in range(5)]
        if not all(1 <= level <= 1000 for level in caps):
            return {}
        calculate = power.costume_base_status if family == "costume" else power.weapon_base_status
        points = []
        for n in range(1, max(caps) + 1):
            values = calculate(tables, ident, n)
            points.append([values[k] for k in (power.HP, power.ATK, power.VIT)])
    except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError):
        return {}
    return {"caps": caps, "points": points}


def _item_references(family):
    """Archive entries explicitly connected by a game ID, in display order."""
    found = defaultdict(dict)

    def add(ident, link, name):
        if ident and link and name:
            found[ident].setdefault(link, name)

    if family == "material":
        books = defaultdict(set)
        stones = defaultdict(set)
        steps = defaultdict(set)
        for r in _table("CostumeLimitBreakMaterialGroup"):
            books[r["CostumeLimitBreakMaterialGroupId"]].add(r["MaterialId"])
        for r in _table("CostumeAwakenMaterialGroup"):
            stones[r["CostumeAwakenMaterialGroupId"]].add(r["MaterialId"])
        for r in _table("CostumeAwakenStepMaterialGroup"):
            steps[r["CostumeAwakenStepMaterialGroupId"]].update(stones[r["CostumeAwakenMaterialGroupId"]])
        awakening = {r["CostumeId"]: r["CostumeAwakenStepMaterialGroupId"] for r in _table("CostumeAwaken")}
        for ident, row in names("costume").items():
            name = " · ".join(s for s in (row.get("character_name"), row.get("name")) if s)
            for item in books[row.get("CostumeLimitBreakMaterialGroupId")] | steps[awakening.get(ident)]:
                add(item, entry("costume", row), name)
    elif family == "consumable":
        # Some summons have a shard exchange but no banner. The Archive
        # indexes both by the target summon, independently of release dates.
        from android_content import _game_titles  # noqa: PLC0415 - deferred: Content module loaded on demand

        titles = _game_titles()
        banners = {r["DestinationDomainId"]: r.get("name") for r in names("summon").values() if r.get("DestinationDomainType") == 1}
        for medal in _table("GachaMedal"):
            ident = medal["ShopTransitionGachaId"]
            label = banners.get(ident) or titles.get(f"gacha.title.limited_{ident}")
            add(medal["ConsumableItemId"], f"/schedule/summon/{ident}", label or f"#{ident}")
        prices = {r["ShopItemId"]: r["PriceId"] for r in _table("ShopItem") if r["PriceType"] == 1}
        cells = {r["ShopItemCellId"]: prices.get(r["ShopItemId"]) for r in _table("ShopItemCell")}
        groups = defaultdict(set)
        for r in _table("ShopItemCellGroup"):
            groups[r["ShopItemCellGroupId"]].add(cells.get(r["ShopItemCellId"]))
        for row in names("shop").values():
            for currency in groups[row.get("ShopItemCellGroupId")]:
                add(currency, entry("shop", row), row.get("name"))
    return found


def _icon_folders(family):
    """Skip requests for retired items missing from this installation.

    Never substitute another item's picture. An unreadable directory is
    inconclusive, so still allow the regular decoder to try.
    """
    if family not in ("material", "consumable", "important"):
        return None
    from android_archive import revision_root  # noqa: PLC0415 - deferred: archive runtime loaded on demand
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    try:
        rev = revision_root(Path(config.ASSETS_DIR).parent)
        return {p.name for p in (rev / "assetbundle" / "ui" / FOLDERS[family]).iterdir()}
    except (OSError, AttributeError, TypeError):
        return None


def catalog(family: str):
    """Return the catalogue rows and optional collections and bonuses for a family."""
    if family not in NAMES:
        raise HTTPException(404)
    output = {}
    related = _item_references(family)
    available = _icon_folders(family)
    for ident, row in names(family).items():
        data = {"name": row.get("name") or "", "link": entry(family, row)}
        if family in ("costume", "weapon"):
            data.update(asset=_standard(family, row), rarity=row.get("RarityType", 0) // 10)
        if family == "costume":
            data.update(
                character=row.get("character_name", ""),
                characterId=row.get("CharacterId"),
                series=_SERIES_BY_ID.get(ident) or (row.get("name") or "").partition(" ")[0],
            )
        if family == "weapon":
            data.update(attribute=row.get("AttributeType"))
        if family == "chapter":
            data.update(season=row.get("MainQuestSeasonId"), order=row.get("chapter_sort_order"))
        if family == "memoir":
            data.update(group=row.get("PartsGroupId"), asset=row.get("parts_group_asset_id"))
        if available is not None and available.isdisjoint(_icon_variants(family, row)):
            data["art"] = False
        if ident in related:
            data["related"] = list(related[ident].items())
            if len(data["related"]) == 1:
                data["link"] = data["related"][0][0]
        output[ident] = data
    return {"rows": output, "collections": groups() if family == "costume" else {}, "bonuses": bonuses() if family == "costume" else {}}


@lru_cache(maxsize=1)
def _master(path, changed):
    import android_runtime  # noqa: PLC0415 - deferred: runtime loaded on demand
    from android_deckbuilder import _tables_for  # noqa: PLC0415 - deferred: keeps Deck Builder engine out of startup

    return _tables_for(android_runtime.fingerprint(path))


def stats(family: str, ident: int):
    """Compare base values at level one and at the rarity's unbroken cap.

    These are catalogue values, independent of the player's inventory.
    """
    from deckbuilder import power  # noqa: PLC0415 - deferred: keeps Deck Builder engine out of startup
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    if family not in ("costume", "weapon") or ident not in names(family):
        raise HTTPException(404)
    try:
        path = Path(config.find_master_data_bin())
        tables = _master(path, path.stat().st_mtime_ns)
        calculate = power.costume_base_status if family == "costume" else power.weapon_base_status
        rarity = names(family)[ident]["RarityType"]
        cap_id = tables.idx(family.title() + "Rarity", "RarityType")[rarity]["MaxLevelNumericalFunctionId"]
        cap = power.calc_parameter(*tables.nf(cap_id), 0)
        output = []
        for level in (1, cap):
            values = calculate(tables, ident, level)
            output.append({"level": level, "values": [values[k] for k in (power.HP, power.ATK, power.VIT)]})
    except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError):
        return []
    return output


def rewards():
    """Return mission rewards keyed by mission id."""
    prizes = {row["MissionRewardId"]: [row["PossessionType"], row["PossessionId"], row["Count"]] for row in _table("MissionReward")}
    return {row["MissionId"]: prizes[row["MissionRewardId"]] for row in _table("Mission") if row.get("MissionRewardId") in prizes}


def badge_counts():
    """Use the current player's save, even when another profile was being edited."""
    import android_gift  # noqa: PLC0415 - deferred: feature module loaded on demand
    import android_missions  # noqa: PLC0415 - deferred: feature module loaded on demand
    import android_players  # noqa: PLC0415 - deferred: feature module loaded on demand

    try:
        user = android_players.device_player()
        if not user:
            return {}
        now = android_missions._now()  # noqa: SLF001 - shared mission clock helper
        progress = android_missions.progress(user)
        ready = sum(
            1
            for m in android_missions.catalog()
            if progress.get(m["id"], (0, 0))[0] == android_missions.CLEAR and android_missions._open(m, now)  # noqa: SLF001 - shared mission window helper
        )
        return {"missions": ready, "gift": android_gift.waiting_count(user)}
    except (OSError, ValueError, sqlite3.Error, KeyError):
        return {}


def players():
    """Portraits, inventory and currency comparisons for this device's profiles."""
    from lunar_base.web import config  # noqa: PLC0415 - kept local to avoid import-time dependency on generated lunar_base.web.config

    try:
        with closing(sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)) as db:
            # The game sends user_profile.favorite_costume_id as favoriteCostumeId.
            # An unset favorite does not make the lowest owned ID the player's icon.
            return {
                user: {
                    "costume": favorite,
                    "costumes": costumes,
                    "weapons": weapons,
                    "gold": gold,
                    "free": free,
                    "paid": paid,
                    "memoirs": memoirs,
                    "items": items,
                    "weapon": weapon,
                    "memoir": memoir,
                }
                for user, favorite, costumes, weapons, gold, free, paid, memoirs, items, weapon, memoir in db.execute("""
                        SELECT u.user_id, coalesce(p.favorite_costume_id, 0),
                            (SELECT count(distinct costume_id) FROM user_costumes WHERE user_id = u.user_id),
                            (SELECT count(*) FROM user_weapons WHERE user_id = u.user_id),
                            coalesce((SELECT count FROM user_consumable_items
                                      WHERE user_id = u.user_id AND consumable_item_id = 1), 0),
                            coalesce(g.free_gem, 0), coalesce(g.paid_gem, 0),
                            (SELECT count(*) FROM user_parts WHERE user_id = u.user_id),
                            (SELECT count(*) FROM user_consumable_items WHERE user_id = u.user_id AND count > 0),
                            (SELECT min(weapon_id) FROM user_weapons WHERE user_id = u.user_id),
                            (SELECT min(parts_id) FROM user_parts WHERE user_id = u.user_id)
                        FROM users u LEFT JOIN user_profile p ON p.user_id = u.user_id
                        LEFT JOIN user_gem g ON g.user_id = u.user_id
                    """)
            }
    except sqlite3.Error:
        return {}


def _karma_preview(slots, preferences):
    """Use the editor's sorted pools. A missing preference takes the rarest roll."""
    from lunar_base.web.services import karma_service  # noqa: PLC0415 - deferred: Lunar Base web services loaded on demand

    index = karma_service.get_costume_slot_groups()
    pools = karma_service.get_pools()
    entries, replacements, matches = [], 0, 0
    for cid, number, old in slots:
        group = index.get(cid, {}).get(number)
        pool = pools.get(group)
        if number not in (1, 2, 3) or not pool:
            continue
        pref = preferences[number - 1]
        picked = next((row for row in pool if f"{row.effect_type}:{row.target_id}" == pref), None)
        matches += int(picked is not None)
        choice = picked or pool[0]
        if not choice.odds_number:
            continue
        previous = next((row.label for row in pool if old and row.odds_number == old), None)
        replacements += int(old not in (0, choice.odds_number))
        entries.append([cid, int(old == choice.odds_number), 1, number, previous, choice.label])
    return entries, replacements, matches


def _slab_preview(owned, boards, plan):
    index = {row["CharacterBoardPanelId"]: row for row in _table("CharacterBoardPanel")}
    results = []
    for cid in sorted(owned):
        panels = plan.get(cid, [])
        done = 0
        for pid in panels:
            row = index.get(pid)
            if not row:
                continue
            bits = boards.get(row["CharacterBoardId"])
            field, bit = divmod(row["SortOrder"] - 1, 32)
            if bits and 0 <= field < len(bits) and bits[field] & (1 << bit):
                done += 1
        if panels:
            results.append([cid, done, len(panels)])
    return results


def upgrades(user_id: int, include_dark_memory: bool = False, slot1: str = "", slot2: str = "", slot3: str = ""):
    """Read-only preview. Never generate an executable plan in the client."""
    from lunar_base.web.services import upgrade_service as upgrade  # noqa: PLC0415 - deferred: Lunar Base web services loaded on demand
    from lunar_base.web.services import userdata_service as users  # noqa: PLC0415 - deferred: Lunar Base web services loaded on demand
    from lunar_base.web.services import weapon_service  # noqa: PLC0415 - deferred: Lunar Base web services loaded on demand

    with users.read_snapshot() as db:
        if not db.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone():
            raise HTTPException(404)
        owned = users.get_owned_character_ids(user_id, connection=db)
        rebirths = users.get_character_rebirths(user_id, connection=db)
        companions = dict(db.execute("SELECT companion_id, level FROM user_companions WHERE user_id=?", (user_id,)))
        remnants = users.get_owned_important_item_ids(user_id, connection=db)
        debris = users.get_owned_thought_ids(user_id, connection=db)
        boards = {
            bid: bits
            for bid, *bits in db.execute(
                """
            SELECT character_board_id, panel_release_bit1, panel_release_bit2, panel_release_bit3, panel_release_bit4
            FROM user_character_boards WHERE user_id=?
        """,
                (user_id,),
            )
        }
        stories = {row[0] for row in db.execute("SELECT contents_story_id FROM user_contents_stories WHERE user_id=?", (user_id,))}
        weapons = db.execute(
            "SELECT weapon_id, limit_break_count FROM user_weapons WHERE user_id=? ORDER BY weapon_id", (user_id,)
        ).fetchall()
        costumes = db.execute(
            "SELECT costume_id, limit_break_count FROM user_costumes WHERE user_id=? ORDER BY costume_id", (user_id,)
        ).fetchall()
        slots = db.execute(
            """
            SELECT c.costume_id, e.slot_number, e.odds_number
            FROM user_costumes c JOIN user_costume_lottery_effects e USING (user_id,user_costume_uuid)
            WHERE c.user_id=? ORDER BY c.costume_id,e.slot_number
        """,
            (user_id,),
        ).fetchall()

    def coverage(values, have):
        return [[key, int(key in have), 1] for key in values]

    skip = () if include_dark_memory else weapon_service.dark_memory_weapon_ids()
    cutscenes = set(upgrade._load_dark_memory_cutscene_ids())  # noqa: SLF001 - shared upgrade data loader
    karma, replaced, matches = _karma_preview(slots, (slot1, slot2, slot3))
    return {
        "exalt_all": [[cid, int(rebirths.get(cid, 0) >= upgrade.EXALT_MAX), 1] for cid in sorted(owned)],
        "fill_mythic_slabs": _slab_preview(owned, boards, upgrade._load_panels_by_character()),  # noqa: SLF001 - shared upgrade data loader
        "grant_missing_companions": coverage(upgrade._load_companion_catalog(), companions),  # noqa: SLF001 - shared upgrade data loader
        "grant_missing_remnants": coverage((rid for rid, _ in upgrade._load_remnant_catalog()), remnants),  # noqa: SLF001 - shared upgrade data loader
        "grant_missing_thoughts": coverage(upgrade._load_thought_catalog(), debris),  # noqa: SLF001 - shared upgrade data loader
        "upgrade_all_companions": [[cid, int(lv >= upgrade.COMPANION_MAX_LEVEL), 1] for cid, lv in sorted(companions.items())],
        "upgrade_all_weapons": [[wid, int(lim >= 4), 1] for wid, lim in weapons if wid not in skip],
        "upgrade_all_costumes": [[cid, int(lim >= 4), 1] for cid, lim in costumes],
        "skip_dark_memory_cutscenes": [
            [row["ConditionValue"], int(row["ContentsStoryId"] in stories), 1]
            for row in _table("ContentsStory")
            if row["ContentsStoryId"] in cutscenes
        ],
        "fill_karma_slots": karma,
        "replaced": replaced,
        "matches": matches,
    }


def memoirs(user_id: int):
    """Read the actual owned main and sub stats and the editor's current roll caps."""
    from deckbuilder import raise_  # noqa: PLC0415 - deferred: keeps Deck Builder engine out of startup
    from lunar_base.web.services import memoir_service as service  # noqa: PLC0415 - deferred: Lunar Base web services loaded on demand
    from lunar_base.web.services import userdata_service  # noqa: PLC0415 - deferred: Lunar Base web services loaded on demand

    keys = {(opt["kind"], opt["calc"]): opt["key"] for opt in service.SUB_OPTIONS}
    limits = {key: [raise_.SUB_ROLL[name], raise_.SUB_TOP[name]] for key, name in service.LEGAL_SUB_KEYS.items()}
    mains = {r["PartsStatusMainId"]: keys.get((r["StatusKindType"], r["StatusCalculationType"])) for r in _table("PartsStatusMain")}
    with userdata_service.read_snapshot() as db:
        owned = {
            uuid: {"id": pid, "level": level, "primary": mains.get(primary), "subs": {}}
            for uuid, pid, level, primary in db.execute(
                """
                     SELECT user_parts_uuid, parts_id, level, parts_status_main_id FROM user_parts WHERE user_id=?
                 """,
                (user_id,),
            )
        }
        for uuid, slot, kind, calc, value in db.execute(
            """
                SELECT user_parts_uuid, status_index, status_kind_type, status_calculation_type, status_change_value
                FROM user_parts_status_subs WHERE user_id=?
        """,
            (user_id,),
        ):
            if uuid in owned:
                owned[uuid]["subs"][slot] = [keys.get((kind, calc)), value]
    return {
        "owned": owned,
        "limits": limits,
        "budget": raise_.MAX_ROLLS,
        "perStat": raise_.MAX_ROLLS_PER_SUB,
        "capacity": service.MEMOIR_INVENTORY_CAP,
        "maxLevel": service.MEMOIR_MAX_LEVEL,
        "parts": {m["group_id"]: m.get("part_id") or service.r40_part_id(m["group_id"]) for s in service.list_sets() for m in s["memoirs"]},
    }


def install(app):
    """Install Bunker UI routes and shared catalogue state on the app."""
    import bunker_decks  # noqa: PLC0415 - deferred until app installation to avoid loading deck routes early

    bunker_decks.install(app)
    # Render filter fields on inventory rows so an Archive return can
    # restore the selection before artwork and stats arrive.
    app.state.costume_series = _SERIES_BY_ID
    app.state.weapon_catalogue = lambda: names("weapon")
    app.add_api_route("/program-memoirs/{user_id}", memoirs, methods=["GET"])
    app.add_api_route("/program-upgrades/{user_id}", upgrades, methods=["GET"])
    app.add_api_route("/program-rewards", rewards, methods=["GET"])
    app.add_api_route("/program-badges", badge_counts, methods=["GET"])
    app.add_api_route("/program-players", players, methods=["GET"])
    app.add_api_route("/program-art/{family}/{key}/{size}.png", picture, methods=["GET"])
    app.add_api_route("/program-catalog/{family}", catalog, methods=["GET"])
    app.add_api_route("/program-stats/{family}/{ident}", stats, methods=["GET"])
    app.add_api_route("/program-growth/{family}/{ident}", growth, methods=["GET"])
