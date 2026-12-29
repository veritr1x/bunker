"""Launcher UI for NavHobbyDev's standard presets, splits and configuration."""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

import android_campaigns as campaigns
import android_content as content
import android_runtime as runtime
import bunker_ui
import msgpack
import patcher
import pod_file_cache
from bunker_text import t
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from lunar_base.web import config
from patcher import patch_masterdata as pm
from patcher.master_digest import BUILDER_SELECTIONS, table_digest
from patcher.patch_masterdata import monthly_mama_shops
from pod_template_cache import page_templates as templates
from tools import dump_masterdata

router = APIRouter()
JST = timezone(timedelta(hours=9))
# Each preset: its name for the patcher, and its words' key in Bunker's catalogue (a split's takes its number, n).
PRESETS = [
    ("Full", "pods.patcher.label.full"),
    ("Clear", "pods.patcher.label.story"),
    ("Gacha", "pods.patcher.label.gacha"),
    ("Rec", "pods.patcher.label.record"),
    ("Var", "pods.patcher.label.variation"),
    ("Bonus", "pods.patcher.label.bonus"),
]
SPLITS = [
    (f"{key}_{index}", "pods.patcher.label.split_" + key.lower())
    for key, count in (("Gacha", 5), ("Rec", 5), ("Var", 4), ("Bonus", 4))
    for index in range(1, count + 1)
]
# active.json's label: what made the master data, as an id the page puts in words (shown_label): a preset's key
# ("Full", "Gacha_3"), RESTORED, or calendar_id(loop). Other text (Mods, Gift: "Imported master data" in the chosen
# language) is shown as it is.
RESTORED = "restored"
# The Content section's choices (android_content): active.json also keeps them, as "choices".
CUSTOM = "custom"
# Labels written before ids were kept (the English names of Bunker 1.x), read as their ids.
LEGACY = {
    "All content": "Full",
    "Story": "Clear",
    "Gacha shops": "Gacha",
    "Record events": "Rec",
    "Variation events": "Var",
    "Bonus quests": "Bonus",
    "Gacha 1": "Gacha_1",
    "Gacha 2": "Gacha_2",
    "Gacha 3": "Gacha_3",
    "Gacha 4": "Gacha_4",
    "Gacha 5": "Gacha_5",
    "Record 1": "Rec_1",
    "Record 2": "Rec_2",
    "Record 3": "Rec_3",
    "Record 4": "Rec_4",
    "Record 5": "Rec_5",
    "Variation 1": "Var_1",
    "Variation 2": "Var_2",
    "Variation 3": "Var_3",
    "Variation 4": "Var_4",
    "Bonus 1": "Bonus_1",
    "Bonus 2": "Bonus_2",
    "Bonus 3": "Bonus_3",
    "Bonus 4": "Bonus_4",
    "Restored snapshot": RESTORED,
}


def calendar_id(loop):
    """The label of the Original calendar's game data for a loop."""
    return f"calendar-{loop}"


def label_id(label):
    """A stored label as an id: an old English name becomes its id; anything else stays as it is."""
    if label in LEGACY:
        return LEGACY[label]
    old_calendar = re.fullmatch(r"Original calendar · loop (\d+)", label)
    return calendar_id(old_calendar.group(1)) if old_calendar else label


def preset_label(preset):
    """A preset's name ("All content", "Gacha 3") in the chosen language."""
    key, n = dict(PRESETS + SPLITS)[preset], preset.partition("_")[2]
    return t(key, n=n)


def shown_label(label):
    """active.json's label in the chosen language; text of another kind as it is."""
    label = label_id(label)
    if label in dict(PRESETS + SPLITS):
        return preset_label(label)
    if label == RESTORED:
        return t("pods.patcher.label.restored")
    if label == CUSTOM:
        active = active_label()
        choices = active.get("choices") if isinstance(active, dict) else None
        try:
            return t("pods.patcher.label." + content.label(content.normal(choices, get_config())))
        except (ValueError, TypeError, KeyError):
            return t("pods.patcher.label.custom")
    loop = re.fullmatch(r"calendar-(\d+)", label)
    if loop:
        return t("pods.patcher.label_calendar", loop=loop.group(1))
    return label


def active_label():
    """active.json, its label read as an id; an old English label is rewritten as its id once."""
    path = folder() / "active.json"
    active = runtime.read_json(path)
    if not (isinstance(active, dict) and isinstance(active.get("label"), str)):
        return active
    label = label_id(active["label"])
    if label != active["label"]:
        active["label"] = label
        runtime.write_json(path, active)
    return active


def folder():
    """Return the patcher data folder, creating it if needed."""
    path = config.DATA_DIR / "patcher"
    path.mkdir(exist_ok=True)
    return path


def _read_original_banners(stream):
    # The replay catalogue moves and replaces homes, including JP 52 and 68.
    # Always resolve the shipped layout against the verified original.

    preset = pm.BUILDER_DEFAULTS.get(pod_file_cache.sha256(stream).hex())
    if not preset:
        return None
    import android_calendar  # noqa: PLC0415 - avoids circular import with android_calendar

    toc, blob = android_calendar.read_master(stream.name)
    banners = pm._load_decoded_table(toc, blob, "m_mom_banner")  # noqa: SLF001 - shared patcher table helper
    return {r[4].decode(): r[0] for r in banners if r[2] == 1 and r[4]}, pm.parse_id_list(preset["banners"])


def original_banners():
    """Return the original banners mapping and preset list, or None when unavailable."""
    if getattr(config, "DATA_DIR", None):
        return pod_file_cache.read(config.DATA_DIR / "patcher/origin.bin.e", _read_original_banners)
    return None


def _regional_banners(stock):
    """The bundled presets use Global home IDs. The same ID can open a JP quest."""
    if not getattr(config, "MASTERDATA_DIR", None):
        return stock
    original = original_banners()
    summons = (
        original[0]
        if original
        else {
            r["BannerAssetName"]: r["MomBannerId"]
            for r in content._table("MomBanner")  # noqa: SLF001 - shared read-only android_content helper
            if r.get("DestinationDomainType") == content.GACHA_DOMAIN and r.get("BannerAssetName") and isinstance(r.get("MomBannerId"), int)
        }
    )
    # Abstract Captain is home 27 in JP and home 32 in Global. Use the game's
    # actual home records, independent of the launcher's display language.
    if summons.get("limited_34") != 27:
        return stock
    # Global slots whose home IDs differ in the JP 3.7.1 master. Resolve by
    # asset, never by the text on the banner or its position in the list.
    assets = {
        4: "limited_45",
        12: "limited_44",
        32: "limited_34",
        35: "limited_38",
        39: "limited_08",
        49: "limited_40",
        56: "limited_36",
        57: "limited_31",
        427: "step_up_530001",
        477: "limited_414",
        91005: "limited_47",
        91028: "limited_91",
        91042: "limited_9024",
    }
    # Two Global homes have no JP equivalent. A partial table must not
    # permanently reduce the stored presets while extraction is in progress.
    if any(name not in summons for home, name in assets.items() if home not in (477, 91042)):
        return stock
    cfg = stock.copy()
    for n in range(1, 6):
        key, shops = f"GACHA_PREM_{n}", f"SHOPS_GACHA_{n}"
        homes, paired = content.ids(stock, key), content.ids(stock, shops)
        if len(homes) != len(paired):
            return stock
        # Without a JP home, the server can still supply the summon (e.g.
        # limited_414). Keep each remaining exchange paired with its banner.
        slots = [
            (summons[assets[h]] if h in assets else h, shop)
            for h, shop in zip(homes, paired, strict=True)
            if h not in assets or assets[h] in summons
        ]
        cfg[key] = ", ".join(str(home) for home, _ in slots)
        cfg[shops] = ", ".join(str(shop) for _, shop in slots)
    return cfg


# The earlier editions have separate quest IDs and medal currencies. Keep
# each chapter paired with its own exchange in the chronological split.
RECORD_EDITIONS = {
    1: ((500, 6001),),
    2: ((512, 6037), (522, 6038)),
    3: ((542, 6058), (549, 6049)),
    4: ((556, 6060), (572, 6083), (573, 6084)),
}


def _record_editions(cfg, stock, shops):
    records = [r for r in content._table("EventQuestChapter") if r.get("EventQuestType") == 1 and r.get("EventQuestChapterId")]  # noqa: SLF001 - shared read-only android_content helper
    chapters = {r["EventQuestChapterId"] for r in records if 0 < (r.get("StartDatetime") or 0) < content.FAR_FUTURE}
    # Global parked Japan's original Cage in 2099. Keep the pair in the
    # picker for explicit selection. Global's runs all belong to chapter 510.
    if any(
        (r["EventQuestChapterId"], r.get("BannerAssetId"), r.get("EventQuestLinkId"), r.get("EventQuestSequenceGroupId"))
        == (500, 500, 1, 200001)
        for r in records
    ):
        chapters.add(500)
    if not chapters:
        return cfg
    updated = cfg.copy()
    for n, pairs in RECORD_EDITIONS.items():
        events, exchanges = f"EVENTS_REC_{n}", f"SHOPS_EVENT_{n}"
        if cfg.get(events) != stock.get(events) or cfg.get(exchanges) != stock.get(exchanges):
            continue
        for chapter, exchange in pairs:
            if chapter not in chapters or exchange not in shops:
                continue
            updated[events] += f", {chapter}"
            updated[exchanges] += f", {exchange}"
    return updated


def _content_defaults(cfg, stock):
    """Migrate the shipped presets and the previous monthly-only defaults."""
    shops = {row.get("ShopId") for row in content._table("Shop") if row.get("ShopGroupType") == 4}  # noqa: SLF001 - shared read-only android_content helper
    cfg = _record_editions(cfg, stock, shops)
    monthly = monthly_mama_shops(shops)
    if not shops.issuperset(monthly):
        return cfg  # Retry after catalogue extraction.
    monthly_only = stock["SHOPS_EXTRA"] + ", " + ", ".join(map(str, monthly))
    exclusions = [k for k in stock["CONSUMABLES_ALL"] if k != "CONSUMABLES_TERM_MAMA"]
    # Leave hand-edited shop and expiry lists alone.
    if (cfg.get("SHOPS_EXTRA"), cfg.get("CONSUMABLES_ALL")) not in (
        (stock["SHOPS_EXTRA"], stock["CONSUMABLES_ALL"]),
        (monthly_only, exclusions),
    ):
        return cfg
    updated = dict(cfg)
    # Independent currencies, including the Afterparty -> Mama's Character
    # exchange chain. Record editions already carry their own shops.
    extra = [5007, 6052, 6055, 6062, 6073, 6077, 6081, 6082, 6105]
    updated["SHOPS_EXTRA"] = monthly_only + ", " + ", ".join(str(k) for k in extra if k in shops)
    if cfg.get("CONSUMABLES_TERM_MAMA") == stock["CONSUMABLES_TERM_MAMA"]:
        updated["CONSUMABLES_ALL"] = exclusions
    if cfg.get("CONSUMABLES_EVENT_TICKET") == stock["CONSUMABLES_EVENT_TICKET"]:
        updated["CONSUMABLES_EVENT_TICKET"] = ""
    if cfg.get("SHOPCONTENT_MEDAL") == stock["SHOPCONTENT_MEDAL"]:
        # Keep the Medals shop's Countdown/Mama Points routes. Restore the
        # six monthly medal drops and the Mama's Dream ticket in Record shops.
        updated["SHOPCONTENT_MEDAL"] = "300065:3002:242, 300066:3001:9001, 600505:2001:9001"
    # All named bonus chapters that ran in this edition. Keep the original
    # four split slots and omit the Global placeholders parked in 2099.
    bonus = {
        row["EventQuestChapterId"]
        for row in content._table("EventQuestChapter")  # noqa: SLF001 - shared read-only android_content helper
        if row.get("EventQuestType") == 9
        and row.get("EventQuestChapterId", 0) >= 400000
        and row.get("NameEventQuestTextId")
        and (row.get("StartDatetime") or 0) < content.FAR_FUTURE
    }
    bonus.difference_update(content.ids(stock, "EVENTS_BONUS_ALL"))
    for n, (start, stop) in enumerate(((1, 23), (23, 37), (37, 53), (53, 64)), 1):
        key = f"EVENTS_BONUS_{n}"
        if cfg.get(key) == stock[key]:
            ids = set(content.ids(stock, key))
            ids.update(bonus.intersection(range(400000 + start, 400000 + stop)))
            updated[key] = ", ".join(map(str, sorted(ids)))
    return updated


def get_config():
    """Return the patcher configuration, migrating and writing defaults as needed."""
    path = folder() / "config.json"
    cfg = runtime.read_json(path)
    stock = json.loads((Path(patcher.__file__).parent / "config.json").read_text())
    regional = cfg if isinstance(cfg, dict) and cfg != stock else _regional_banners(stock)
    regional = _content_defaults(regional, stock)
    # Include all Variation tickets. Do this outside the shop migration
    # because existing installs have already received the new shop lists.
    if regional.get("CONSUMABLES_EVENT_TICKET") == "1007, 6001, 6029-6031":
        regional = dict(regional, CONSUMABLES_EVENT_TICKET="")
    if regional != cfg:
        runtime.write_json(path, regional, indent=2)
    return regional


def expand(cfg, key, seen=()):
    """Expand a configuration value, resolving list references up to a depth limit."""
    if key in seen or len(seen) > 20:
        raise ValueError(t("pods.patcher.circular"))
    value = cfg.get(key, "")
    if isinstance(value, list):
        return ", ".join(expand(cfg, entry, (*seen, key)) for entry in value)
    if not isinstance(value, str):
        raise TypeError(t("pods.patcher.bad_value"))
    return value.strip()


# Presets choose limited-time events; the patcher expires every event chapter
# a preset doesn't list. These kinds of chapter are part of the game, not
# events, and the configuration leaves many out (every Dark Memory and
# Recollections of Dusk chapter: their menus were empty), so every preset keeps
# them. EventQuestType: 6 character quests, 7 Dark Memories, 8 the cage,
# 10 Abyss Towers, 11 Recollections of Dusk, 12 the Labyrinth.
PERMANENT_EVENT_TYPES = {6, 7, 8, 10, 11, 12}


def permanent_chapters():
    """Return sorted chapter ids of permanent event quest types."""
    rows = runtime.read_json(config.MASTERDATA_DIR / "EntityMEventQuestChapterTable.json", []) or []
    return sorted(r["EventQuestChapterId"] for r in rows if isinstance(r, dict) and r.get("EventQuestType") in PERMANENT_EVENT_TYPES)


def medal_exchanges():
    """Every shop selling for a summon medal or shard (m_gacha_medal).

    The configuration lists the exchanges of its own summons only, but with the calendar off Lunar Tear opens
    every summon (the weekly ones, the multi-steps, those recovered from notices), and a summon gives its shard
    only while its exchange is open.
    """
    table = lambda name: [r for r in runtime.read_json(config.MASTERDATA_DIR / f"EntityM{name}Table.json", []) or [] if isinstance(r, dict)]
    medals = {r.get("ConsumableItemId") for r in table("GachaMedal")}
    items = {r.get("ShopItemId") for r in table("ShopItem") if r.get("PriceType") == 1 and r.get("PriceId") in medals}
    cells = {r.get("ShopItemCellId") for r in table("ShopItemCell") if r.get("ShopItemId") in items}
    groups = {r.get("ShopItemCellGroupId") for r in table("ShopItemCellGroup") if r.get("ShopItemCellId") in cells}
    return sorted(r["ShopId"] for r in table("Shop") if r.get("ShopItemCellGroupId") in groups and isinstance(r.get("ShopId"), int))


def arguments(preset, cfg):
    """Return patcher arguments for a preset and configuration."""
    if preset not in dict(PRESETS + SPLITS):
        raise ValueError(t("common.unknown_preset"))
    get = lambda key: expand(cfg, key)
    join = lambda *keys: ", ".join(get(k) for k in keys)
    events = get("EVENTS_MAIN")
    banners = content.all_home_ids(cfg) + ", " + get("GACHA_EVENT")
    shops = join("SHOPS_MAIN", "SHOPS_EXTRA")
    if preset == "Full":
        return content.arguments(content.normal(content.everything(), cfg), cfg)
    if preset.partition("_")[0] in ("Rec", "Var") and content.regional_editions():
        return content.arguments(content.normal(content.from_preset(preset, cfg), cfg), cfg)
    if preset == "Gacha":
        shops += ", " + get("SHOPS_GACHA_ALL")
    elif preset == "Rec" or preset.startswith("Rec_"):
        records, exchanges = content.record_preset(cfg, preset.partition("_")[2] or "ALL")
        events += ", " + records
        shops += ", " + exchanges
        restored = content.record_exchanges(pm.parse_id_list(records))
        if restored:
            shops += ", " + ", ".join(map(str, restored))
    elif preset in ("Var", "Bonus"):
        events += ", " + get("EVENTS_" + preset.upper() + "_ALL")
    elif "_" in preset:
        family, index = preset.split("_")
        if family == "Gacha":
            banners = join("GACHA_PREM_" + index, "GACHA_EVENT")
            shops += ", " + get("SHOPS_GACHA_" + index)
        else:
            events += ", " + get("EVENTS_" + family.upper() + "_" + index)
    if preset == "Gacha" or preset.startswith("Gacha_"):
        if preset.startswith("Gacha_"):
            # One part of the summons: its own exchanges only, as Content's Choose opens them.

            exchanges = content.summon_exchanges(cfg, content.ids(cfg, "GACHA_PREM_" + preset.split("_")[1]))
        else:
            exchanges = medal_exchanges()
        if exchanges:
            shops = ", ".join(filter(None, [shops, ", ".join(str(s) for s in exchanges)]))
    extra = content.earlier_main_shops(cfg)
    if extra:
        shops = ", ".join(filter(None, [shops, *map(str, extra)]))
    permanent = permanent_chapters()
    if permanent:
        events = ", ".join(filter(None, [events, ", ".join(str(c) for c in permanent)]))
    return [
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
        join("SHOPCONTENT_COMP", "SHOPCONTENT_MEDAL"),
        "--rewrite-shop-count",
        get("SHOPCOUNT"),
        "--rewrite-shop-type",
        get("SHOPTYPE"),
    ]


def validate_master(path):
    """Validate that path contains a well-formed Bunker master data file."""
    raw = Path(path).read_bytes()
    if not 1_000_000 < len(raw) < 32_000_000:
        raise ValueError(t("pods.patcher.wrong_file"))
    decoded = unpad(
        AES.new(bytes.fromhex(dump_masterdata.DEFAULT_KEY), AES.MODE_CBC, bytes.fromhex(dump_masterdata.DEFAULT_IV)).decrypt(raw),
        AES.block_size,
    )
    try:
        msgpack.unpackb(decoded, raw=False, strict_map_key=False)
        raise ValueError(t("pods.patcher.no_tables"))
    except msgpack.ExtraData as exc:
        toc, blob = exc.unpacked, exc.extra
    for name in ("m_costume", "m_weapon", "m_event_quest_chapter", "m_shop", "m_mom_banner"):
        if name not in toc:
            raise ValueError(t("pods.patcher.missing_table", table=name))
    for offset, length in toc.values():
        if offset < 0 or length <= 0 or offset + length > len(blob):
            raise ValueError(t("pods.patcher.bad_bounds"))
        dump_masterdata.decompress_table(blob, offset, length)


def master_history():
    """Return saved master data snapshots, newest first."""
    return sorted(folder().glob("master_*.bin.e"), reverse=True)


def activate(candidate, label, choices=None, *, campaign_rates=None):
    """Validate and activate candidate master data, remembering its label and choices."""
    import android_challenges as challenges  # noqa: PLC0415 - avoids circular import with android_challenges

    validate_master(candidate)
    master = config.find_master_data_bin()
    # Pyodide and native LZ4 can encode identical tables differently. Keep
    # the installed bytes when reapplying the same verified default.
    if label == CUSTOM and choices is not None:
        source = challenges.unchallenged(master)
        if runtime.fingerprint(candidate) != runtime.fingerprint(source):
            digest = pod_file_cache.read(source, _builder_digest)
            if digest and digest == pod_file_cache.read(candidate, _builder_digest):
                shutil.copyfile(source, candidate)
    challenges.on_activate(candidate)  # Mods › Challenges, applied once
    if runtime.fingerprint(candidate) != runtime.fingerprint(master):
        _replace_master(master, candidate, challenges)
    _remember_active(master, label, choices, campaign_rates)
    challenges.after_activate()


def _replace_master(master, candidate, challenges):
    source = challenges.unchallenged(master)  # snapshots hold the game data without challenges or texts
    newest = master_history()[:1]
    if newest and runtime.fingerprint(newest[0]) == runtime.fingerprint(source):
        backup = newest[0]  # the same data as the last snapshot (a language switched back and forth): no copy
    else:
        backup = folder() / ("master_" + datetime.now(tz=UTC).astimezone().strftime("%Y-%m-%d_%H-%M-%S-%f") + ".bin.e")
        shutil.copyfile(source, backup)
        # Windows needs a writable descriptor to flush newly copied game data.
        with backup.open("r+b") as handle:
            os.fsync(handle.fileno())
        # This metadata is optional. A snapshot must remain usable without it.
        try:
            import bunker_content  # noqa: PLC0415 - avoids circular import with bunker_content

            before = runtime.read_json(folder() / "active.json")
            source_sha = runtime.fingerprint(source)
            # With challenges on, active.json identifies the layered master
            # while the snapshot contains its verified unmodified copy.
            if source != master and isinstance(before, dict) and before.get("sha256") == runtime.fingerprint(master):
                before = dict(before, sha256=source_sha)
            bunker_content.remember_snapshot(backup, before, source_sha)
        except (OSError, TypeError, ValueError):
            pass
    with candidate.open("r+b") as handle:
        os.fsync(handle.fileno())
    candidate.replace(master)
    try:
        runtime.prepare_data()
    except BaseException:
        # Keep the old playable master active if catalog preparation fails.
        rollback = master.with_suffix(".rollback")
        shutil.copyfile(backup, rollback)
        rollback.replace(master)
        challenges.finish(master)  # the backup holds the game data without challenges
        (config.DATA_DIR / "catalog-version.json").unlink(missing_ok=True)
        runtime.prepare_data()
        raise
    for old in master_history()[10:]:
        old.unlink()
        old.with_suffix(".preview.json").unlink(missing_ok=True)


def _remember_active(master, label, choices, campaign_rates=None):
    active = {"label": label, "sha256": runtime.fingerprint(master)}
    before = runtime.read_json(folder() / "active.json")
    # Calendar builds use their own dates. Keep the manual rates for when
    # the player next applies a manual availability selection.
    saved_rates = before.get("campaigns") if campaign_rates is None and isinstance(before, dict) else campaign_rates
    if saved_rates:
        active["campaigns"] = saved_rates
    if label == CUSTOM:
        # Mods and Gift rebuild the game data under the same label: the Content choices stay with it.
        kept = before.get("choices") if isinstance(before, dict) and before.get("label") == CUSTOM else None
        if choices is not None or kept is not None:
            active["choices"] = choices if choices is not None else kept
    # Editing only campaign dates must leave the server's content.json untouched,
    # including on imports that do not have a known availability preset.
    if campaign_rates is None or label == RESTORED:
        content.publish(active.get("choices"), get_config())
    runtime.write_json(folder() / "active.json", active)


def redirect(**kwargs):
    """Redirect back to the patcher page with the given query parameters."""
    return RedirectResponse("/patcher?" + urlencode(kwargs), status_code=303)


# Start a new day: day-start.json beside the save holds when it was pressed
# (real time); the server's day starts there until the next game day
# (gametime.StartOfDay), so everything daily starts over. The game keeps day
# markers in memory, so it is closed (android_runtime.CLOSES) and the markers
# are cleared before it starts again (client-days.reset).
def day_start_file():
    """Path of the new-day start timestamp file."""
    return config.GAME_DB_PATH.parent / "day-start.json"


def start_new_day(now_ms=None):
    """Record a new day start and mark the client's day markers for reset."""
    import android_calendar as calendar  # noqa: PLC0415 - avoids circular import with android_calendar

    now_ms = calendar.now_ms() if now_ms is None else int(now_ms)
    pending = day_start_file().with_suffix(".tmp")
    pending.write_text(json.dumps({"pressedRealMillis": now_ms}) + "\n")
    pending.replace(day_start_file())
    calendar.mark_client_days_reset()


def new_day_today(now_ms=None):
    """Whether Start a new day was pressed on today's game day.

    It pauses the challenge bonus until the next one, as gametime.NewDayPausesBonus.
    """
    import android_calendar as calendar  # noqa: PLC0415 - avoids circular import with android_calendar

    saved = runtime.read_json(day_start_file())
    pressed = saved.get("pressedRealMillis") if isinstance(saved, dict) else None
    if not isinstance(pressed, int) or pressed <= 0:
        return False
    now_ms = calendar.now_ms() if now_ms is None else int(now_ms)
    state = calendar.peek_state()
    game = (lambda real: calendar.game_now(state, real)) if state else (lambda real: real)
    return calendar.start_of_day(game(now_ms)) <= game(pressed) <= game(now_ms)


@router.post("/patcher/new-day")
def new_day():
    """Start a new game day and redirect back to the patcher page."""
    try:
        start_new_day()
    except Exception as exc:
        return redirect(error=str(exc))
    return redirect(message=t("pods.patcher.new_day_started", next=runtime.next_step()))


def new_design(request: Request) -> bool:
    """Use the launcher's local preference, independent of content and saves."""
    return bunker_ui.enabled(request)


@router.get("/patcher")
def view(request: Request, message: str = "", error: str = ""):
    """Show the patcher page with presets, content choices and history."""
    import android_calendar as calendar  # noqa: PLC0415 - avoids circular import with android_calendar

    state = calendar.read_state()
    schedule = start = None
    if state:
        try:
            if calendar.roll_over(state):
                message = message or t("pods.patcher.loop_started", loop=state["loop"], next=t("pods.runtime.deploy"))
            else:
                # Calendars started before loops opened at the first summons.
                changed = calendar.open_at_first_summons(state)
                if not calendar.next_file().exists():
                    calendar.prepare_next(state)
                    changed = True
                if changed:
                    calendar.write_state(state)
        except Exception as exc:
            error = error or str(exc)
        schedule = calendar.context(state)
        current = calendar.label(state)
    else:
        current = t("pods.patcher.imported")
        metadata = active_label()
        if isinstance(metadata, dict) and isinstance(metadata.get("label"), str) and metadata["label"]:
            digest = pod_file_cache.read(config.find_master_data_bin(), pod_file_cache.sha256)
            if digest is not None and metadata.get("sha256") == digest.hex():
                current = shown_label(metadata["label"])
        start = calendar.start_preview()

    cfg = get_config()
    choices, known = current_choices(cfg)
    if not state and not metadata and known:
        current = t("pods.patcher.label.everything")
    visual = new_design(request)
    try:
        catalogue = content.catalogue(cfg, browse=visual)
    except Exception:  # names or tables still being prepared: the families still work by All and None
        catalogue = {f: [] for f, _, _ in content.FAMILIES}
    import android_welcome  # noqa: PLC0415 - Gift imports this module

    now = schedule["now"] if schedule else calendar.now_ms()
    extras = {"welcome": android_welcome.view(now)}
    try:
        extras["campaigns"] = campaigns.settings(folder() / "origin.bin.e", config.find_master_data_bin(), now)
    except (ValueError, KeyError, IndexError, TypeError, OSError):
        # A missing or incompatible original must not prevent importing a replacement.
        extras["campaigns"] = []
    if visual:
        import bunker_content  # noqa: PLC0415 - avoids circular import with bunker_content

        extras["file_data"] = bunker_content.files()
        if schedule:
            extras["chart"] = bunker_content.calendar_data(state, calendar.entries(), schedule["now"])
    return templates.TemplateResponse(
        request,
        "patcher.html",
        {
            "active": "patcher",
            "current": current,
            **extras,
            "summons_pending": not schedule and not content.has_summon_list(),
            "choices": choices,
            "choices_known": known,
            "catalogue": catalogue,
            "families": [f for f, _, _ in content.FAMILIES],
            "presets": [(key, preset_label(key)) for key, _ in PRESETS],
            "splits": [(key, preset_label(key)) for key, _ in SPLITS],
            "configuration": json.dumps(cfg, indent=2),
            "history": [p.name for p in master_history()],
            "message": message,
            "error": error,
            "calendar": schedule,
            "home_placements": [
                (card, datetime.fromtimestamp(card.start / 1000, JST).date(), datetime.fromtimestamp(card.end / 1000, JST).date())
                for card in calendar.home_placements()
            ],
            "start": start,
            "loop_weeks": calendar.loop_weeks(state) if state else calendar.region_timeline().weeks,
            "new_design": visual,
        },
    )


def _builder_digest(stream):
    try:
        digest = table_digest(stream.read())
        selected = digest if digest in BUILDER_SELECTIONS else None
    except (ValueError, TypeError, KeyError):
        return None
    return selected


def register_builder():
    """Remember a verified installation before language, challenges or updates rebuild it."""
    active = folder() / "active.json"
    data = config.GAME_DB_PATH.parent
    choice = data / "content.json"
    if any(os.path.lexists(p) for p in (active, data / "calendar.json", choice)):
        return False
    master = config.find_master_data_bin()
    version = pod_file_cache.version(master)
    digest = pod_file_cache.read(master, _builder_digest)
    if not digest:
        return False
    selection = BUILDER_SELECTIONS[digest]
    sha = runtime.fingerprint(master)
    if pod_file_cache.version(master) != version:
        return False
    # prepare_data holds the cross-process preparation lock. Neither a rebuild
    # nor a backup is needed. The installed data already has this selection.
    data.mkdir(parents=True, exist_ok=True)
    runtime.write_json(active, {"label": CUSTOM, "sha256": sha, "choices": selection["choices"]})
    runtime.write_json(choice, selection["server"])
    return True


def current_choices(cfg):
    """What the Content section shows: (the choices that made the game data, True), else (Everything, False)."""
    active = active_label()
    master = config.find_master_data_bin()
    if isinstance(active, dict) and master.is_file() and active.get("sha256") == runtime.fingerprint(master):
        try:
            if active.get("label") == CUSTOM and isinstance(active.get("choices"), dict):
                return content.saved_choices(active["choices"], cfg), True
            legacy = content.from_preset(active.get("label"), cfg)
            if legacy:
                return content.normal(legacy, cfg), True
        except (ValueError, TypeError):
            pass
    # A fresh player has no active.json. Only label a known build as
    # Everything open. Never apply a preset to an import or write a save here.
    fresh = not (folder() / "active.json").exists() and pod_file_cache.read(master, _builder_digest)
    return content.normal(content.everything(), cfg), bool(fresh)


def _build(args, label, choices=None):
    """Builds master data from the original with the patcher's arguments and makes it the game's."""
    candidate = folder() / "candidate.bin.e"
    try:
        origin = folder() / "origin.bin.e"
        if not origin.exists():
            raise ValueError(t("pods.patcher.load_original"))

        importlib.reload(pm)
        log = runtime.cli(pm, ["--input", origin, "--output", candidate, *args])
        (folder() / "last-patch.log").write_text(log)
        from android_calendar import expand_open_runs, now_ms  # noqa: PLC0415 - avoids circular import with android_calendar

        if "--latest-events" not in args:
            if choices is None:
                expand_open_runs(candidate)
            else:
                expand_open_runs(candidate, choices)
        active = active_label()
        if isinstance(active, dict) and active.get("campaigns"):
            campaigns.patch(candidate, candidate, origin, active["campaigns"], now_ms())
        activate(candidate, label, choices)
    finally:
        candidate.unlink(missing_ok=True)


def apply_choices(choices, cfg):
    """Builds the master data for the Content section's choices (android_content) and makes it the game's."""
    choices = content.normal(choices, cfg)
    _build(content.arguments(choices, cfg), CUSTOM, choices)
    return choices


def apply_preset(preset, cfg):
    """Builds the master data for a preset from the original and makes it the game's."""
    if preset == "Full":
        apply_choices(content.everything(), cfg)
        return
    _build(arguments(preset, cfg), preset)


def reapply_preset():
    """Builds the preset's master data again with this build's patcher when the master data is still what that preset made.

    The active label is in active.json. Returns True when it did.
    """
    active = active_label()
    presets = dict(PRESETS + SPLITS)
    custom = isinstance(active, dict) and active.get("label") == CUSTOM and isinstance(active.get("choices"), dict)
    if not (isinstance(active, dict) and (active.get("label") in presets or custom)):
        return False
    master = config.find_master_data_bin()
    if not master.is_file() or runtime.fingerprint(master) != active.get("sha256"):
        return False  # Imported, restored or changed since.
    if custom:
        cfg = get_config()
        apply_choices(content.saved_choices(active["choices"], cfg), cfg)
    else:
        apply_preset(active["label"], get_config())
    return True


def updated_file():
    """The Bunker version update_for last ran for, beside the save (DataUpdate.java, LunarTools.m read it)."""
    return config.GAME_DB_PATH.parent / "data.updated"


def update_for(version):
    """Brings the game data up to this build once per Bunker version, calendar or preset.

    The calendar's state is android_calendar.read_state; a preset's is reapply_preset. The launchers call it before
    the server starts, so an update reaches the game without opening Pod Programs. Returns True when it ran.
    """
    import android_calendar as calendar  # noqa: PLC0415 - avoids circular import with android_calendar

    stamp = updated_file()
    if stamp.exists() and stamp.read_text().strip() == version:
        return False
    if not calendar.read_state():
        reapply_preset()
    stamp.write_text(version)
    return True


def _apply_configuration(preset, choices, cfg):
    if not isinstance(cfg, dict):
        raise TypeError(t("pods.patcher.not_object"))
    if choices.strip():
        apply_choices(json.loads(choices), cfg)
    else:
        apply_preset(preset, cfg)
    runtime.write_json(folder() / "config.json", cfg, indent=2)


@router.post("/patcher/apply")
def apply(preset: str = Form(""), choices: str = Form(""), configuration: str = Form("")):
    """Apply a content preset or custom configuration to the game data."""
    import android_calendar as calendar  # noqa: PLC0415 - avoids circular import with android_calendar

    if calendar.read_state():
        return redirect(error=t("pods.patcher.calendar_on"))
    try:
        cfg = json.loads(configuration) if configuration.strip() else get_config()
        _apply_configuration(preset, choices, cfg)
        return redirect(message=t("pods.patcher.applied", next=runtime.next_step()))
    except Exception as exc:
        return redirect(error=str(exc))


@router.post("/patcher/welcome")
def apply_welcome(user: Annotated[int, Form()], since: Annotated[int, Form()], choice: Annotated[str, Form()]):
    """Change only the selected player’s Welcome Back status or gifts."""
    import android_calendar as calendar  # noqa: PLC0415
    import android_welcome  # noqa: PLC0415

    if calendar.read_state():
        return redirect(error=t("pods.patcher.calendar_on"))
    try:
        message = android_welcome.apply(user, since, choice, calendar.now_ms())
        result = redirect(message=f"{message} {runtime.next_step()}")
    except Exception as exc:
        result = redirect(error=str(exc))
    result.headers["location"] += "#welcome"
    return result


@router.post("/patcher/campaigns")
def apply_campaigns(rates: Annotated[list[str], Form()]):
    """Keep the current availability, including imported or restored game data."""
    import android_calendar as calendar  # noqa: PLC0415 - calendar imports the patcher
    import android_challenges as challenges  # noqa: PLC0415 - challenges imports the patcher

    if calendar.read_state():
        return redirect(error=t("pods.patcher.calendar_on"))
    candidate = folder() / "candidate.bin.e"
    try:
        master = config.find_master_data_bin()
        origin = folder() / "origin.bin.e"
        now = calendar.now_ms()
        selections = campaigns.selection(rates, campaigns.settings(origin, master, now))
        before = active_label()
        label, choices = t("pods.patcher.imported"), None
        if isinstance(before, dict) and before.get("label") and before.get("sha256") == runtime.fingerprint(master):
            label = before["label"]
        elif not before and (digest := pod_file_cache.read(master, _builder_digest)):
            label, choices = CUSTOM, BUILDER_SELECTIONS[digest]["choices"]
        campaigns.patch(challenges.unchallenged(master), candidate, origin, selections, now, reset=True)
        activate(candidate, label, choices, campaign_rates=selections)
        result = redirect(message=t("pods.patcher.applied", next=runtime.next_step()))
    except Exception as exc:
        result = redirect(error=str(exc))
    finally:
        candidate.unlink(missing_ok=True)
    result.headers["location"] += "#campaigns"
    return result


@router.get("/patcher/content/search")
def content_search(facets: bool = False):
    """Return search index entries for the Content section, optionally with facets."""
    import bunker_content  # noqa: PLC0415 - avoids circular import with bunker_content

    return bunker_content.search_index(get_config(), facets=facets)


@router.get("/patcher/content/item")
def content_item(family: str, id: int):  # noqa: A002 - public query parameter name
    """What a summon or event holds, for the Content section's popup (android_content.details)."""
    if family not in [f for f, _, _ in content.FAMILIES]:
        raise HTTPException(404)
    try:
        return content.details(get_config(), family, id)
    except KeyError:
        raise HTTPException(404) from None


@router.post("/patcher/restore")
def restore(filename: str = Form(...)):
    """Restore a saved master data snapshot as the active game data."""
    if filename not in [p.name for p in master_history()]:
        return redirect(error=t("pods.runtime.snapshot_not_found"))
    candidate = folder() / "candidate.bin.e"
    try:
        shutil.copyfile(folder() / filename, candidate)
        metadata = runtime.read_json((folder() / filename).with_suffix(".preview.json"))
        rates = {}
        if isinstance(metadata, dict) and metadata.get("sha256") == runtime.fingerprint(candidate):
            rates = metadata.get("campaigns", {})
        activate(candidate, RESTORED, campaign_rates=rates)
        return redirect(message=t("pods.patcher.restored_next", next=runtime.next_step()))
    except Exception as exc:
        return redirect(error=str(exc))
    finally:
        candidate.unlink(missing_ok=True)


@router.post("/patcher/origin")
def import_origin(source: Annotated[UploadFile, File()]):
    """Validate and import an uploaded original master data file."""
    candidate = folder() / "source.pending"
    try:
        data = source.file.read(32_000_001)
        if len(data) > 32_000_000:
            return redirect(error=t("pods.patcher.too_large"))
        candidate.write_bytes(data)
        validate_master(candidate)
        origin = folder() / "origin.bin.e"
        if origin.exists():
            if origin.read_bytes() == data:
                return redirect(message=t("pods.patcher.original_updated"))
            shutil.copyfile(origin, folder() / "origin.previous.bin.e")
        candidate.replace(origin)
        return redirect(message=t("pods.patcher.original_updated"))
    except Exception as exc:
        return redirect(error=str(exc))
    finally:
        candidate.unlink(missing_ok=True)


@router.get("/patcher/export")
def export():
    """Download the current master data without challenge changes."""
    import android_challenges as challenges  # noqa: PLC0415 - avoids circular import with android_challenges

    return FileResponse(challenges.unchallenged_master(), filename="20240404193219.bin.e", media_type="application/octet-stream")
