"""Event table transforms bundled into the standalone patcher by prepare.py.

Keep the shared transforms independent of the app. The web worker and
desktop installer run patch_masterdata.py with no neighbouring files.
"""

import struct
from datetime import UTC, datetime
from typing import TYPE_CHECKING, NamedTuple

import msgpack

if TYPE_CHECKING:
    from patcher.patch_masterdata import (
        EARLIER_RUNS,
        PAST_START_MS,
        TARGET_END_MS,
        _load_decoded_table,
        apply_to_table,
        parse_id_list,
        read_array_len,
        skip_msgpack_value,
    )

    def _event_data(): ...


DAY = 24 * 60 * 60 * 1000
# Dates after the service closed (30 April 2024) mean "never ends" or "never starts".
FOREVER = int(datetime(2024, 6, 1, tzinfo=UTC).timestamp() * 1000)
EARLIEST = int(datetime(2000, 1, 1, tzinfo=UTC).timestamp() * 1000)
NEVER = int(datetime(2099, 12, 31, 23, 59, 59, tzinfo=UTC).timestamp() * 1000)


# An event chapter's later runs are copies of its row with these ids, so each
# run opens in its own weeks: chapter + n * COPY_STEP for the nth later run.
COPY_STEP = 10_000_000


RUN_IDS = 100  # an earlier run's own link, sequence group and sequences: id + (RUN_IDS + n) * COPY_STEP


# Japan's 20210219115132 master dates chapter 500. Global kept that row
# parked in 2099 from launch and used chapter 510 for all three of its runs.
JP_CAGE_DATES = (1613617200000, 1617159599000)


def _rows(blob):
    """The rows of a table blob as (array header, [cell bytes])."""
    count, pos = read_array_len(blob, 0)
    for _ in range(count):
        cells, p = read_array_len(blob, pos)
        header, values = bytes(blob[pos:p]), []
        for _ in range(cells):
            q = skip_msgpack_value(blob, p)
            values.append(bytes(blob[p:q]))
            p = q
        yield header, values
        pos = p


def _table(rows):
    total = len(rows)
    header = (
        bytes([0x90 | total])
        if total <= 0x0F
        else b"\xdc" + struct.pack(">H", total)
        if total <= 0xFFFF
        else b"\xdd" + struct.pack(">I", total)
    )
    return header + b"".join(rows)


def _read(toc, blob, changed, schemas, table, *names):
    """A table's rows as tuples of the named columns."""
    index = {name: i for i, _, name in schemas[table][1]}
    columns, out = [index[name] for name in names], []

    def collect(b):
        for _, cells in _rows(b):
            if max(columns) < len(cells):
                out.append(tuple(msgpack.unpackb(cells[i]) for i in columns))
        return 0

    apply_to_table(toc, blob, changed, table, collect)
    return out


def keep_key_order(blob):
    """Put rows in their first column's order, ties as they were.

    The game finds rows by binary search (MasterMemory), so a table must stay in key order; copies
    written beside the rows they copy break it, and the game then misses rows that are there
    (CalculatorQuest.TryGetEventQuestType: every auto-repeat stopped).
    """
    rows = list(_rows(blob))
    rows.sort(key=lambda r: msgpack.unpackb(r[1][0]) if r[1] else 0)
    return _table([header + b"".join(cells) for header, cells in rows])


def event_runs(chapters, links, groups, sequences, runs, cols):
    """Give each chapter copy of a rerun event its run's link, displayed medal and quests.

    The link is a new row with that run's exchange and medal, and the chapter gets a sequence group of
    its own with the quests the run had, each the run's copy (quest + its step). runs: base chapter ->
    per-run data, the last run None; cols: the chapter's link, display and group columns. Returns the
    chapter, link, sequence group and sequence tables.
    """
    group_rows, seq_rows = {}, {}
    for _, c in _rows(groups):
        group_rows.setdefault(msgpack.unpackb(c[0]), []).append(c)
    for _, c in _rows(sequences):
        seq_rows.setdefault(msgpack.unpackb(c[0]), []).append(c)
    chapter_rows, new_links, new_groups, new_seqs, made = [], [], [], [], set()
    for header, cells in _rows(chapters):
        chapter = msgpack.unpackb(cells[0])
        n = chapter // COPY_STEP
        recorded = runs.get(str(chapter % COPY_STEP)) or []
        run = recorded[n] if n < len(recorded) else None
        row = list(cells)
        if run:
            step = (RUN_IDS + n) * COPY_STEP
            # Only a synthetic link selects the server's archived Global
            # payouts. A regional link uses the copy's local reward tables.
            link = run["link"]
            if not run.get("regional_link"):
                link += step
                link_row = run["link_row"]
                new_links.append(
                    bytes([0x95])
                    + b"".join(
                        msgpack.packb(v) for v in (link, 3, link_row["shop"], link_row["possession_type"], link_row["possession_id"])
                    )
                )
            row[cols["link"]] = msgpack.packb(link)
            row[cols["display"]] = msgpack.packb(run["display"])
            group = msgpack.unpackb(row[cols["group"]])
            had = set(run["quests"])
            if group + step not in made and run.get("layout"):
                # The run as it was: each difficulty's sequence and its quests in order (event_runs.json),
                # with any quest the final game data dropped from the chapter.
                made.add(group + step)
                for difficulty, seq, quests in run["layout"]:
                    if not quests:
                        continue
                    new_groups.append(bytes([0x93]) + msgpack.packb(group + step) + msgpack.packb(difficulty) + msgpack.packb(seq + step))
                    new_seqs.extend(
                        bytes([0x93]) + msgpack.packb(seq + step) + msgpack.packb(order) + msgpack.packb(quest + step)
                        for order, quest in enumerate(quests, 1)
                    )
            if group + step not in made:
                made.add(group + step)
                for g in group_rows.get(group, []):
                    seq = msgpack.unpackb(g[2])
                    kept = [q for q in seq_rows.get(seq, []) if not had or msgpack.unpackb(q[2]) in had]
                    if not kept:
                        continue
                    new_groups.append(
                        bytes([0x90 | len(g)]) + msgpack.packb(group + step) + g[1] + msgpack.packb(seq + step) + b"".join(g[3:])
                    )
                    # The run's own copy of each quest (copy_run_quests), so the game shows that run's drops.
                    new_seqs.extend(
                        bytes([0x90 | len(q)])
                        + msgpack.packb(seq + step)
                        + q[1]
                        + msgpack.packb(msgpack.unpackb(q[2]) + step)
                        + b"".join(q[3:])
                        for q in kept
                    )
            row[cols["group"]] = msgpack.packb(group + step)
        chapter_rows.append(header + b"".join(row))
    keep = lambda blob: [h + b"".join(c) for h, c in _rows(blob)]
    return _table(chapter_rows), _table(keep(links) + new_links), _table(keep(groups) + new_groups), _table(keep(sequences) + new_seqs)


# An earlier run's quests are copies of the final game data's (event_runs gives
# its sequences quest + its step): each copy brings its scenes and every row
# keyed by them, its schedule, its unlock conditions pointing at the run's own
# copies, and the drops the run had as the list the game shows before a quest.
# The server keeps a copy's progress with its original's (store.LinkQuests), as
# the live game, whose reruns replayed the same quests, carried clears over.
COPY_SCENE_TABLES = (
    "m_quest_scene_battle",
    "m_battle_quest_scene_bgm_set_group",
    "m_battle_quest_scene_bgm",
    "m_battle_progress_ui_type",
    "m_battle_general_view_configuration",
    "m_battle_npc_special_end_act",
    "m_quest_scene_not_confirm_title_dialog",
    "m_quest_scene_outgame_blendshape_motion",
    "m_quest_scene_picture_book_replace",
    "m_user_quest_scene_grant_possession",
)
COPY_QUEST_TABLES = ("m_quest_schedule_correspondence", "m_quest_display_enemy_thumbnail_replace")
RUN_BONUS_TABLES = ("m_quest_bonus", "m_quest_bonus_weapon_group", "m_quest_bonus_effect_group", "m_quest_bonus_drop_reward")
CLEAR_QUEST = 4  # QuestReleaseConditionType: clear a quest (m_quest_release_condition_quest_clear)
DROP_REWARD = 3  # QuestBonusType


def add_run_bonuses(rows, out, copies):
    """Keep the other bonus groups and add each restored run's weapon tiers.

    The game draws resonant rewards from the quest's bonus tables, and skips read them too. In the
    restored runs only weapons grant items, so each copy gets its run's weapon tiers from event_runs.json.
    """
    if not all(name in rows for name in RUN_BONUS_TABLES):
        return
    bonuses = {b["QuestBonusId"]: b for b in rows["m_quest_bonus"]}
    first_group = max((r["QuestBonusEffectGroupId"] for r in rows["m_quest_bonus_effect_group"]), default=0) + 1
    first_drop = max((r["QuestBonusEffectId"] for r in rows["m_quest_bonus_drop_reward"]), default=0) + 1
    effects, weapons, bonus_ids = {}, {}, {}

    def effect_group(pays):
        key = tuple(map(tuple, pays))
        if key not in effects:
            effects[key] = first_group + len(effects)
            for order, (kind, item, count) in enumerate(pays, 1):
                drop = first_drop + len(out["m_quest_bonus_drop_reward"])
                out["m_quest_bonus_drop_reward"].append(
                    {"QuestBonusEffectId": drop, "PossessionType": kind, "PossessionId": item, "AdditionalCount": count}
                )
                out["m_quest_bonus_effect_group"].append(
                    {"QuestBonusEffectGroupId": effects[key], "SortOrder": order, "QuestBonusType": DROP_REWARD, "QuestBonusEffectId": drop}
                )
        return effects[key]

    for quest in out["m_quest"]:
        copy = quest["QuestId"]
        original, _, run = copies[copy]
        if "quest_fields" in run:
            # Variation's original bonus groups still exist in both regions.
            quest.update(run["quest_fields"][str(original)])
            continue
        bonus = bonuses.get(quest.get("QuestBonusId"))
        if not bonus:
            continue
        name = run.get("bonus", {}).get(str(original))
        rules = run.get("bonuses", {}).get(name, [])
        # Share a group across quests with the same payouts. A name like b0
        # is local to a run, and even the counts may change on its rerun.
        tiers = tuple((weapon, limit, effect_group(pays)) for kind, weapon, limit, pays in rules if kind == "weapon")
        if not tiers and not bonus["QuestBonusWeaponGroupId"]:
            continue
        if tiers and tiers not in weapons:
            weapons[tiers] = copy
            # The chapter already gates these weapons to the run's dates.
            for weapon, limit, effect in tiers:
                out["m_quest_bonus_weapon_group"].append(
                    {
                        "QuestBonusWeaponGroupId": copy,
                        "WeaponId": weapon,
                        "LimitBreakCountLowerLimit": limit,
                        "QuestBonusEffectGroupId": effect,
                        "QuestBonusTermGroupId": 0,
                    }
                )
        group = weapons.get(tiers, 0)
        key = (bonus["QuestBonusId"], group)
        if key not in bonus_ids:
            bonus_ids[key] = copy
            out["m_quest_bonus"].append(dict(bonus, QuestBonusId=copy, QuestBonusWeaponGroupId=group))
        quest["QuestBonusId"] = bonus_ids[key]


def run_quest_copies(rows, runs):
    """The rows an earlier run's quest copies need, by table (rows as {column: value}).

    rows: the tables, with the event tables as event_runs left them; runs: event_run_data().
    """
    base = RUN_IDS * COPY_STEP
    copies = {}  # copy quest id -> (original, step, run)
    groups = {}
    for g in rows.get("m_event_quest_sequence_group", []):
        groups.setdefault(g["EventQuestSequenceGroupId"], set()).add(g["EventQuestSequenceId"])
    in_sequence = {}
    for q in rows.get("m_event_quest_sequence", []):
        in_sequence.setdefault(q["EventQuestSequenceId"], []).append(q["QuestId"])
    for ch in rows.get("m_event_quest_chapter", []):
        chapter = ch["EventQuestChapterId"]
        recorded = runs.get(str(chapter % COPY_STEP)) or []
        n = chapter // COPY_STEP
        run = recorded[n] if n < len(recorded) else None
        for seq in groups.get(ch["EventQuestSequenceGroupId"], ()):
            for quest in in_sequence.get(seq, []):
                if quest >= base and run:
                    copies[quest] = (quest % COPY_STEP, quest - quest % COPY_STEP, run)
    out = {
        name: []
        for name in (
            "m_quest",
            "m_quest_scene",
            "m_quest_release_condition_list",
            "m_quest_release_condition_group",
            "m_quest_release_condition_quest_clear",
            "m_quest_pickup_reward_group",
            "m_battle_drop_reward",
            *COPY_SCENE_TABLES,
            *COPY_QUEST_TABLES,
            *RUN_BONUS_TABLES,
        )
    }
    if not copies:
        return out
    quests = {q["QuestId"]: q for q in rows.get("m_quest", [])}
    lists, cond_groups, clears = {}, {}, {}
    for r in rows.get("m_quest_release_condition_list", []):
        lists.setdefault(r["QuestReleaseConditionListId"], []).append(r)
    for r in rows.get("m_quest_release_condition_group", []):
        cond_groups.setdefault(r["QuestReleaseConditionGroupId"], []).append(r)
    for r in rows.get("m_quest_release_condition_quest_clear", []):
        clears[r["QuestReleaseConditionId"]] = r["QuestId"]
    next_drop = max((d["BattleDropRewardId"] for d in rows.get("m_battle_drop_reward", [])), default=0) + 1
    made_lists, made_groups, made_clears = set(), set(), set()
    original_quests = {}
    for copy, (original, _step, _) in copies.items():
        original_quests.setdefault(original, []).append(copy)
    for copy, (original, step, run) in sorted(copies.items()):
        quest = quests.get(original)
        if quest is None:
            continue
        new = dict(quest, QuestId=copy)
        listed = quest.get("QuestReleaseConditionListId", 0)
        if listed:
            new["QuestReleaseConditionListId"] = listed + step
            if listed + step not in made_lists:
                made_lists.add(listed + step)
                for row in lists.get(listed, []):
                    group = row["QuestReleaseConditionGroupId"]
                    out["m_quest_release_condition_list"].append(
                        dict(row, QuestReleaseConditionListId=listed + step, QuestReleaseConditionGroupId=group + step)
                    )
                    if group + step in made_groups:
                        continue
                    made_groups.add(group + step)
                    for cond in cond_groups.get(group, []):
                        cond_id = cond["QuestReleaseConditionId"]
                        target = clears.get(cond_id) if cond["QuestReleaseConditionType"] == CLEAR_QUEST else None
                        if target is not None and target + step in copies:
                            cond_id += step
                            if cond_id not in made_clears:
                                made_clears.add(cond_id)
                                out["m_quest_release_condition_quest_clear"].append(
                                    {"QuestReleaseConditionId": cond_id, "QuestId": target + step}
                                )
                        out["m_quest_release_condition_group"].append(
                            dict(cond, QuestReleaseConditionGroupId=group + step, QuestReleaseConditionId=cond_id)
                        )
        drops = (run.get("drops") or {}).get(str(original))
        if drops:
            new["QuestPickupRewardGroupId"] = copy
            for order, (kind, item, count) in enumerate(drops, 1):
                out["m_battle_drop_reward"].append(
                    {"BattleDropRewardId": next_drop, "PossessionType": kind, "PossessionId": item, "Count": count}
                )
                out["m_quest_pickup_reward_group"].append(
                    {"QuestPickupRewardGroupId": copy, "SortOrder": order, "BattleDropRewardId": next_drop}
                )
                next_drop += 1
        out["m_quest"].append(new)
    add_run_bonuses(rows, out, copies)
    scenes = {}
    for r in rows.get("m_quest_scene", []):
        for copy in original_quests.get(r["QuestId"], ()):
            step = copies[copy][1]
            out["m_quest_scene"].append(dict(r, QuestSceneId=r["QuestSceneId"] + step, QuestId=copy))
            scenes.setdefault(r["QuestSceneId"], []).append(step)
    for name in COPY_SCENE_TABLES:
        for r in rows.get(name, []):
            for step in scenes.get(r["QuestSceneId"], ()):
                out[name].append(dict(r, QuestSceneId=r["QuestSceneId"] + step))
    for name in COPY_QUEST_TABLES:
        for r in rows.get(name, []):
            for copy in original_quests.get(r["QuestId"], ()):
                out[name].append(dict(r, QuestId=copy))
    return out


def apply_run_tables(toc, blob, changed, schemas, runs):
    """Rewrite the shifting event quest tables and their run copies in the master data."""
    names = ("m_event_quest_chapter", "m_event_quest_link", "m_event_quest_sequence_group", "m_event_quest_sequence")
    index = {name: i for i, _, name in schemas["m_event_quest_chapter"][1]}
    cols = {
        "link": index["EventQuestLinkId"],
        "display": index["EventQuestDisplayItemGroupId"],
        "group": index["EventQuestSequenceGroupId"],
    }
    tables = {}
    for n in names:
        apply_to_table(toc, blob, changed, n, lambda b, n=n: tables.__setitem__(n, bytes(b)) or 0)
    built = event_runs(*(tables[n] for n in names), runs=runs, cols=cols)
    for n, new in zip(names, built, strict=False):
        apply_to_table(toc, blob, changed, n, lambda b, new=new: new)
    apply_run_quests(toc, blob, changed, schemas, runs)


def table_rows(toc, blob, changed, schemas, name):
    """A table's rows as {column: value}."""
    names = [n for _, _, n in schemas[name][1]]
    got = []
    apply_to_table(toc, blob, changed, name, lambda b: got.append(bytes(b)) or 0)
    return [dict(zip(names, row, strict=False)) for row in msgpack.unpackb(got[0])] if got else []


def remove_stray_medal_bonuses(rows):
    """Remove Global's stray medal bonus weapons for chapter 514.

    Global 307 reused weapon group 200391. The original 20220127172403 master excludes the two weapons
    paying chapter 514's medal instead of tickets. JP uses its own group 220071 and still needs 200391
    for 514.
    """
    if any(b["QuestBonusId"] == 220071 and b["QuestBonusWeaponGroupId"] == 200391 for b in rows.get("m_quest_bonus", [])):
        rows["m_quest_bonus_weapon_group"] = [
            w for w in rows["m_quest_bonus_weapon_group"] if w["QuestBonusWeaponGroupId"] != 200391 or w["WeaponId"] not in (240201, 240202)
        ]


def apply_run_quests(toc, blob, changed, schemas, runs):
    """Adds the earlier runs' quest copies (run_quest_copies) to the game data."""
    wanted = (
        "m_event_quest_chapter",
        "m_event_quest_sequence_group",
        "m_event_quest_sequence",
        "m_quest",
        "m_quest_scene",
        "m_quest_release_condition_list",
        "m_quest_release_condition_group",
        "m_quest_release_condition_quest_clear",
        "m_quest_pickup_reward_group",
        "m_battle_drop_reward",
        *COPY_SCENE_TABLES,
        *COPY_QUEST_TABLES,
        *RUN_BONUS_TABLES,
    )
    rows = {n: table_rows(toc, blob, changed, schemas, n) for n in wanted if n in toc and n in schemas}
    remove_stray_medal_bonuses(rows)
    for name, added in run_quest_copies(rows, runs).items():
        if not added or name not in rows:
            continue
        names = [n for _, _, n in schemas[name][1]]
        every = sorted(rows[name] + added, key=lambda r: tuple(r[n] for n in names[:2]))
        packed = _table([msgpack.packb([r[n] for n in names]) for r in every])
        apply_to_table(toc, blob, changed, name, lambda b, packed=packed: packed)


def monthly_mama_shops(shops):
    """One shop per Mama Medal, in consumable order (7001 through 7018)."""
    # Global replaced the Japanese April 2022 shop but kept its unused row.
    april = 98015 if 98015 in shops else 110
    return [*range(101, 110), april, *range(111, 119)]


LINK_SHOP = 3  # EventQuestLink.DestinationDomainType: a shop
CONSUMABLE_ITEM = 6  # PossessionType


def exchange_dates(chapters, links, shops, cell_groups, cell_terms, items, item_terms, given):
    """New (start, end) dates for the exchanges, their offers' terms and the items the chapters give.

    Returns them by table and id, only rows that change.

    chapters: (chapter, link, start, end); links: link -> (destination type,
    destination id, possession type, possession id); shops: shop -> (cell group,
    start, end); cell_groups: (cell group, cell term); cell_terms, item_terms:
    term -> (start, end); items: consumable item -> its term; given: chapter ->
    the consumable items its quests give.
    """
    wanted, medals = {}, {}

    def widen(found, key, start, end):
        first, last = found.get(key, (start, end))
        found[key] = (min(first, start), max(last, end))

    for chapter, link, start, end in chapters:
        if not EARLIEST <= start < FOREVER:
            continue
        kind, shop, possession, item = links.get(link, (0, 0, 0, 0))
        for each in set(given.get(chapter, ())) | ({item} if possession == CONSUMABLE_ITEM else set()):
            if each in items:
                # The box stays open for two days after its ticket quests.
                grace = 2 * DAY if each in (1007, 6001, 6029, 6030, 6031) else 0
                widen(medals, items[each], start, end + grace)
        if kind == LINK_SHOP and shop in shops:
            widen(wanted, shop, start, end)
    shop_dates = {}
    for shop, (first, last) in wanted.items():
        _, start, end = shops[shop]
        dates = (min(start, first), max(end, last))
        if dates != (start, end):
            shop_dates[shop] = dates
    # An offer's term opens with the exchange when no other shop uses it.
    users = {}
    group_shop = {group: shop for shop, (group, _, _) in shops.items()}
    for group, term in cell_groups:
        if term:
            users.setdefault(term, set()).add(group_shop.get(group))
    term_dates = {}
    for term, owners in users.items():
        if term in cell_terms and owners <= set(shop_dates):
            start, end = cell_terms[term]
            first = min(shop_dates[shop][0] for shop in owners)
            if first < start:
                term_dates[term] = (first, end)
    medal_dates = {}
    for term, (first, last) in medals.items():
        if term in item_terms:
            start, end = item_terms[term]
            if first < start or last > end:
                medal_dates[term] = (min(start, first), max(end, last))
    # A monthly exchange follows its medal even when the original shop
    # opened later. Use the effective term before shifting both into the loop.
    for medal, shop in enumerate(monthly_mama_shops(shops), 7001):
        term = items.get(medal)
        dates = medal_dates.get(term, item_terms.get(term))
        if shop in shops and dates and dates != shops[shop][1:]:
            shop_dates[shop] = dates
    return {"m_shop": shop_dates, "m_shop_item_cell_term": term_dates, "m_consumable_item_term": medal_dates}


def set_dates(blob, columns, dates):
    """Gives the rows keyed by their first cell the (start, end) in dates."""
    out = []
    for header, cells in _rows(blob):
        new = dates.get(msgpack.unpackb(cells[0])) if cells else None
        row = cells
        if new is not None:
            row = list(cells)
            for column, value in zip(columns, new, strict=False):
                row[column] = b"\xd3" + struct.pack(">q", value)
        out.append(header + b"".join(row))
    return _table(out)


def chapter_items(read):
    """The consumable items each event chapter's quests give: first-clear rewards and drops."""

    def grouped(rows):
        out = {}
        for key, value in rows:
            out.setdefault(key, []).append(value)
        return out

    sequences = grouped(read("m_event_quest_sequence_group", "EventQuestSequenceGroupId", "EventQuestSequenceId"))
    quests = grouped(read("m_event_quest_sequence", "EventQuestSequenceId", "QuestId"))
    rewards = {r[0]: r[1:] for r in read("m_quest", "QuestId", "QuestFirstClearRewardGroupId", "QuestPickupRewardGroupId")}
    first_clear = grouped(
        [
            (g, item)
            for g, kind, item in read("m_quest_first_clear_reward_group", "QuestFirstClearRewardGroupId", "PossessionType", "PossessionId")
            if kind == CONSUMABLE_ITEM
        ]
    )
    drops = {
        d: item
        for d, kind, item in read("m_battle_drop_reward", "BattleDropRewardId", "PossessionType", "PossessionId")
        if kind == CONSUMABLE_ITEM
    }
    pickup = grouped(
        [(g, drops[d]) for g, d in read("m_quest_pickup_reward_group", "QuestPickupRewardGroupId", "BattleDropRewardId") if d in drops]
    )
    out = {}
    for chapter, group in read("m_event_quest_chapter", "EventQuestChapterId", "EventQuestSequenceGroupId"):
        items = set()
        for quest in (q for sequence in sequences.get(group, []) for q in quests.get(sequence, [])):
            first, pick = rewards.get(quest, (0, 0))
            items.update(first_clear.get(first, []), pickup.get(pick, []))
        out[chapter] = items
    return out


def align_event_items(toc, blob, changed, schemas, links, given):
    """Keep the exchange shortcut and the chapter's reward preview on a currency the chapter pays.

    Several runs share a preview group.
    """
    table = "m_event_quest_display_item_group"
    if table not in toc:
        return
    displays = {}
    for group, order, kind, item in _read(
        toc, blob, changed, schemas, table, "EventQuestDisplayItemGroupId", "SortOrder", "PossessionType", "PossessionId"
    ):
        displays.setdefault(group, []).append((order, kind, item))
    replacements = {}
    chapters = _read(
        toc, blob, changed, schemas, "m_event_quest_chapter", "EventQuestChapterId", "EventQuestLinkId", "EventQuestDisplayItemGroupId"
    )
    for chapter, link, group in chapters:
        currencies = given.get(chapter, set())
        if not currencies or link not in links or group not in displays:
            continue
        dest, target, kind, item = links[link]
        shown = [i for _, k, i in displays[group] if k == CONSUMABLE_ITEM]
        if kind != CONSUMABLE_ITEM or len(shown) != 1:
            continue
        if item not in currencies and shown[0] in currencies:
            links[link] = (dest, target, kind, shown[0])
        elif shown[0] not in currencies and currencies == {item}:
            new = max(displays) + 1
            displays[new] = [(o, k, item if k == CONSUMABLE_ITEM else i) for o, k, i in displays[group]]
            replacements[chapter] = new

    packed = _table([msgpack.packb((key, *row)) for key, row in sorted(links.items())])
    apply_to_table(toc, blob, changed, "m_event_quest_link", lambda b: packed)
    if replacements:
        packed = _table([msgpack.packb((key, *row)) for key, group in sorted(displays.items()) for row in group])
        apply_to_table(toc, blob, changed, table, lambda b: packed)
        column = next(i for i, _, name in schemas["m_event_quest_chapter"][1] if name == "EventQuestDisplayItemGroupId")

        def replace_group(data):
            out = []
            for header, cells in _rows(data):
                chapter = msgpack.unpackb(cells[0])
                row = cells
                if chapter in replacements:
                    row = list(cells)
                    row[column] = msgpack.packb(replacements[chapter])
                out.append(header + b"".join(row))
            return _table(out)

        apply_to_table(toc, blob, changed, "m_event_quest_chapter", replace_group)


def open_exchanges(toc, blob, changed, schemas, *, content=False):
    """Restore event currencies and terms, respecting the Content picker's independent shop switches."""
    read = lambda table, *names: _read(toc, blob, changed, schemas, table, *names) if table in toc else []
    rows = lambda table, *names: {r[0]: r[1:] for r in read(table, *names)}
    # The generated quests already include each run's regional pickups.
    given = chapter_items(read)
    links = rows("m_event_quest_link", "EventQuestLinkId", "DestinationDomainType", "DestinationDomainId", "PossessionType", "PossessionId")
    chapters = read("m_event_quest_chapter", "EventQuestChapterId", "EventQuestLinkId", "StartDatetime", "EndDatetime")
    shops = rows("m_shop", "ShopId", "ShopItemCellGroupId", "StartDatetime", "EndDatetime")
    if content:
        events = {key for key, kind in read("m_event_quest_chapter", "EventQuestChapterId", "EventQuestType") if kind in (1, 2)}
        chapters = [r for r in chapters if r[0] in events and r[3] == TARGET_END_MS]
        given = {key: given[key] for key, *_ in chapters if key in given}
        exchanges = {links[link][1] for _, link, *_ in chapters if link in links}
        shops = {key: row for key, row in shops.items() if key in exchanges and row[2] == TARGET_END_MS}
    align_event_items(toc, blob, changed, schemas, links, given)
    found = exchange_dates(
        chapters,
        links,
        shops,
        read("m_shop_item_cell_group", "ShopItemCellGroupId", "ShopItemCellTermId"),
        rows("m_shop_item_cell_term", "ShopItemCellTermId", "StartDatetime", "EndDatetime"),
        dict(read("m_consumable_item", "ConsumableItemId", "ConsumableItemTermId")),
        rows("m_consumable_item_term", "ConsumableItemTermId", "StartDatetime", "EndDatetime"),
        given,
    )
    if content and 6001 in shops and shops[6001][1] == PAST_START_MS:
        # The base patcher moves future starts to 2000. Global's optional
        # Japanese Cage has a known launch date in the original JP master.
        found["m_shop"][6001] = (JP_CAGE_DATES[0], TARGET_END_MS)
    for table, dates in found.items():
        if dates:
            index = {name: i for i, _, name in schemas[table][1]}
            columns = (index["StartDatetime"], index["EndDatetime"])
            apply_to_table(toc, blob, changed, table, lambda b, c=columns, d=dates: set_dates(b, c, d))
    return found


def is_japanese(toc, blob, schemas):
    """Japanese master data: event quest link 7 opens shop 10001 for consumable 11 (Global's takes 35)."""
    if "m_event_quest_link" not in toc:
        return False
    links = {
        r[0]: r[1:]
        for r in _read(
            toc,
            blob,
            {},
            schemas,
            "m_event_quest_link",
            "EventQuestLinkId",
            "DestinationDomainType",
            "DestinationDomainId",
            "PossessionType",
            "PossessionId",
        )
    }
    return links.get(7) == (LINK_SHOP, 10001, CONSUMABLE_ITEM, 11)


class VariationBox(NamedTuple):
    """One regional summon tier, including the original quest and draw windows."""

    chapter: int
    banner: int
    start: int
    end: int
    summon: int
    asset: str
    opens: int
    closes: int
    ticket: int
    levels: int


def read_variation_schedule(rows, jp):
    """Group the archived summon tiers by the calendar's edition IDs."""
    region = "jp" if jp else "global"
    schedule = {}
    for row in rows:
        if row["Region"] != region:
            continue
        chapter = int(row["Chapter"]) + (int(row["Run"]) - 1) * COPY_STEP
        start, end, opens, closes = (
            int(datetime.fromisoformat(row[key]).timestamp() * 1000) for key in ("QuestStart", "QuestEnd", "SummonStart", "SummonEnd")
        )
        box = VariationBox(
            chapter,
            int(row["Banner"]),
            start,
            end,
            int(row["Summon"]),
            row["Asset"],
            opens,
            closes,
            int(row["Ticket"]),
            int(row["Levels"]),
        )
        schedule.setdefault(chapter, []).append(box)
    # Calendar and the picker present editions in order, with the first
    # tier of the first volume as the shortcut for each chapter.
    return {chapter: sorted(boxes, key=lambda b: b.summon) for chapter, boxes in sorted(schedule.items())}


def restore_variation_routes(toc, blob, changed, schemas, variations, jp, schedule, catalog):
    """Restore the items listed for each summon level and the tickets' quest shortcuts.

    Acquisition routes aren't shifted by shift_dates.
    """
    table = "m_possession_acquisition_route"
    if table not in toc:
        return
    dates = {
        c: (s, e)
        for c, s, e in _read(toc, blob, changed, schemas, "m_event_quest_chapter", "EventQuestChapterId", "StartDatetime", "EndDatetime")
    }
    # Latest-only masters keep the original chapter ID for the last run.
    if not variations:
        dates = {c: dates[c % COPY_STEP] for c in schedule}
    # A ticket can be shared by several volumes. Keep the first opening
    # and last closing, including the shorter JP Blazing Daemon window.
    periods, tickets = {}, {}
    for chapter, boxes in schedule.items():
        if chapter not in dates:
            continue
        start, end = dates[chapter]
        for box in boxes:
            opens = start + (box.opens - box.start)
            closes = end + (box.closes - box.end) if start < end < NEVER else end
            for level in range(box.summon, box.summon + box.levels):
                periods[level] = (opens, closes)
            first, last = tickets.get(box.ticket, (opens, closes))
            tickets[box.ticket] = min(first, opens), max(last, closes)

    terms = {
        term: tickets[item]
        for item, term in _read(toc, blob, changed, schemas, "m_consumable_item", "ConsumableItemId", "ConsumableItemTermId")
        if item in tickets and term
    }
    apply_to_table(toc, blob, changed, "m_consumable_item_term", lambda b: set_dates(b, (1, 2), terms))

    # Dated summon routes for the remaining 35 sets. A level records its
    # shared material list key followed by the other (type, id) pairs.
    local = catalog["jp"] if jp else {}
    levels = {}
    for key, spec in catalog["sets"].items():
        chapter = spec["chapter"] + (COPY_STEP if spec.get("rerun") else 0)
        if chapter not in dates:
            continue
        for level, prizes in spec["levels"].items():
            asset = f"event_{spec.get('art', key)}_{int(level) % 1000:02d}"
            levels[int(level)] = (asset, local.get(level, prizes))

    def restore(data):
        # The final masters still list a few of these materials. Replace
        # those rows so a listed item cannot get double weight.
        rows = [r for r in msgpack.unpackb(data) if not (r[3] == 3 and r[4] in periods and r[5].startswith("2/event_"))]
        order = {}
        for kind, item, n, *_ in rows:
            order[kind, item] = max(n, order.get((kind, item), 0))

        def add(kind, item, route, target, relation, start, end):
            order[kind, item] = order.get((kind, item), 0) + 1
            rows.append([kind, item, order[kind, item], route, target, relation, start, end])

        for key, (run, _) in variations.items():
            chapter = int(key)
            if chapter not in dates or chapter + COPY_STEP not in dates:
                continue
            start, end = dates[chapter]
            for difficulty, _, quests in run["layout"]:
                for quest in quests:
                    for kind, item, _ in run["drops"][str(quest)]:
                        if kind == CONSUMABLE_ITEM:
                            add(
                                kind,
                                item,
                                1,
                                quest + RUN_IDS * COPY_STEP,
                                f"2/{difficulty}/{chapter}",
                                start + (7 * DAY if quest == 220191 else 0),
                                end,
                            )
            for level, (asset, prizes) in run["boxes"].items():
                opens, closes = periods[int(level)]
                for kind, items in prizes.items():
                    for item in items:
                        add(int(kind), item, 3, int(level), f"2/{asset}/0/4/21/0", opens, closes)
        for level, (asset, prizes) in levels.items():
            opens, closes = periods[level]
            pool, *other = prizes
            for item in catalog["materials"][str(pool)]:
                add(5, item, 3, level, f"2/{asset}/0/4/21/0", opens, closes)
            for kind, item in other:
                add(kind, item, 3, level, f"2/{asset}/0/4/21/0", opens, closes)
        rows.sort(key=lambda r: (r[0], r[1], r[2]))
        return msgpack.packb(rows)

    apply_to_table(toc, blob, changed, table, restore)


def latest_defaults(args, toc, blob):
    """Filter verified fresh installs only. Explicit lists may include any historical run."""
    schemas, *_ = _event_data()
    region = "jp" if is_japanese(toc, blob, schemas) else "global"
    earlier = EARLIER_RUNS[region]
    events = set(earlier["record"] + earlier["bonus"])
    summons = set(earlier["summons"])
    homes = {r[0] for r in _load_decoded_table(toc, blob, "m_mom_banner") if r[2] == 1 and r[3] in summons}
    args.event_quests = ",".join(str(i) for i in parse_id_list(args.event_quests) if i not in events)
    args.banners = ",".join(str(i) for i in parse_id_list(args.banners) if i not in homes)


def apply_latest_events(toc, blob, changed):
    """Keep a single playable edition per chapter, including every tier of the last summon."""
    schemas, records, tiers, catalog = _event_data()
    jp = is_japanese(toc, blob, schemas)
    # Three Global Records ended before the JP rerun in the final tables.
    # Restore their only local rewards without cloning the chapter.
    runs = records["jp" if jp else "global"]
    if runs:
        apply_run_tables(toc, blob, changed, schemas, runs)
        for table in ("m_event_quest_link", "m_event_quest_sequence_group", "m_event_quest_sequence"):
            apply_to_table(toc, blob, changed, table, keep_key_order)
    if not jp:
        table = "m_event_quest_chapter"
        columns = {name: i for i, _, name in schemas[table][1]}
        if (500, TARGET_END_MS) in _read(toc, blob, changed, schemas, table, "EventQuestChapterId", "EndDatetime"):
            # Explicitly selected JP-only Cage alongside Everything.
            dates = {500: (JP_CAGE_DATES[0], TARGET_END_MS)}
            cols = columns["StartDatetime"], columns["EndDatetime"]
            apply_to_table(toc, blob, changed, table, lambda data: set_dates(data, cols, dates))
    open_exchanges(toc, blob, changed, schemas, content=True)
    schedule = read_variation_schedule(tiers, jp)
    latest = {ch % COPY_STEP: ch for ch in sorted(schedule)}
    selected = {ch: schedule[ch] for ch in latest.values()}
    restore_variation_routes(toc, blob, changed, schemas, {}, jp, selected, catalog)
