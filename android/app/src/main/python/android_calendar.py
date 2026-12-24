"""Original calendar: replays the live service from launch, week for week.

A loop replays one region's timeline (Timeline): Global's from its launch, or,
with Japanese master data, Japan's from 18 February 2021 (JAPAN), with the
runs the Japanese master data files recorded.

The game data is built once per loop with every rotating date moved forward by
the whole weeks between launch and the loop's start. The server's clock then
runs ahead of real time by jumpMillis (plus whole weeks for faster speeds), so
the game moves through the loop while the data stays the same. The server
reads calendar.json next to the save, and swaps in the next loop's game data
when a loop ends.
"""

from __future__ import annotations

import itertools
import json
import re
import sqlite3
import struct
import zipfile
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote, urlencode

import android_patcher as patcher
import android_runtime as runtime
import bunker_text
import pod_file_cache
from archive import calendar_runs
from archive.schedule import ART_TITLES, FIXED_TITLES
from bunker_text import t, t_count
from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from lunar_base.web import config
from markupsafe import Markup
from pod_database import database_uri
from pod_template_cache import calendar_templates as templates

router = APIRouter()

DAY = 24 * 60 * 60 * 1000
WEEK = 7 * DAY
# Global launch week: Wednesday 28 July 2021, 02:00 UTC, the hour updates went live.
LAUNCH = int(datetime(2021, 7, 28, 2, tzinfo=UTC).timestamp() * 1000)
LOOP_WEEKS = 144
# The first summons opened 20 hours into the launch week (28 July 2021, 22:00
# UTC). The game hangs on a summon page with none open, so a loop opens then
# (server: gametime.FirstSummons).
FIRST_SUMMONS = 20 * 60 * 60 * 1000
# Dates after the service closed (30 April 2024) mean "never ends" or "never starts".
FOREVER = int(datetime(2024, 6, 1, tzinfo=UTC).timestamp() * 1000)
EARLIEST = int(datetime(2000, 1, 1, tzinfo=UTC).timestamp() * 1000)
NEVER = int(datetime(2099, 12, 31, 23, 59, 59, tzinfo=UTC).timestamp() * 1000)
# The game day starts at 00:00 GMT-8 (08:00 UTC).
DAY_START = 8 * 60 * 60 * 1000
# Kept in step with server/internal/masterdata/gacha.go and gacha_special.go.
SHARED_MEDAL = {46, 151} | {
    401,
    501,
    535,
    541,
    542,
    543,
    549,
    550,
    555,
    556,
    582,
    583,
    585,
    510001,
    513001,
    515001,
    536001,
    537001,
    9000035,
}
SPECIAL_SUMMONS = {
    43,
    49,
    52,
    60,
    64,
    66,
    70,
    85,
    153,
    160,
    199,
    410,
    416,
    428,
    430,
    433,
    449,
    452,
    453,
    468,
    472,
    493,
    501,
    503,
    510,
    514,
    515,
    524,
    545,
    547,
    581,
    584,
    593,
    597,
    9000007,
}
# Dated home promotions playable without an individual medal. A destination
# can be reused in the other region or point to a differently numbered asset.
# Check both keys and take dates from the active master, including loop shifts.
GLOBAL_HOME_SUMMONS = {
    59: "limited_59",
    71: "limited_71",
    186: "limited_186",
    194: "limited_194",
    405: "limited_405",
    456: "limited_456",
    457: "limited_457",
    554: "limited_554",
    600: "limited_600",
    601: "limited_601",
    602: "limited_602",
    603: "limited_603",
    604: "limited_604",
    605: "limited_605",
    609: "limited_609",
    610: "limited_610",
    9001: "limited_9001",
    9002: "limited_84",
    514001: "step_up_514001",
    519001: "step_up_519001",
    522001: "step_up_522001",
    525001: "step_up_525001",
    527001: "step_up_527001",
    9000008: "limited_9003",
    9000011: "limited_86",
    9000016: "step_up_501001",
    9000021: "limited_9004",
    9000025: "limited_9005",
    9000026: "limited_9006",
    9000027: "limited_9007",
    9000028: "limited_9008",
    9000029: "limited_9009",
    9000030: "limited_9010",
    9000031: "limited_9011",
    9000032: "limited_9012",
    9000033: "limited_9013",
    9000034: "limited_9014",
    9000046: "limited_9015",
    9000054: "step_up_900001",
    9000059: "limited_9017",
    9000060: "limited_9018",
    9000061: "limited_9019",
    9000062: "limited_9020",
    9000063: "limited_9021",
    9000064: "limited_9022",
    9000065: "limited_9023",
    9000069: "limited_9025",
    9000073: "step_up_900002",
    9000086: "step_up_511001",
    9000091: "limited_9026",
    9000100: "limited_9027",
    9000104: "limited_9028",
}
JAPANESE_HOME_SUMMONS = {
    71: "limited_71",
    80: "limited_80",
    146: "limited_146",
    500001: "step_up_500001",
    502001: "step_up_502001",
    503001: "step_up_503001",
    506001: "step_up_506001",
}
# Dated offers whose JP rules require both the original ID and home artwork.
JP_CALENDAR_SUMMONS = {
    84: "limited_84",
    501001: "step_up_501001",
    511001: "step_up_511001",
    **{
        i: f"limited_{i}"
        for i in (194, 415, 456, 457, 486, 494, 506, 534, 554, 576, 586, 587, 595, 596, 600, 601, 602, 603, 604, 605, 609, 610)
    },
    **{i: f"step_up_{i}" for i in (514001, 519001, 522001, 525001, 527001, 533001, 534001, 539001, 576001)},
}
# The draw screen stays open after the August 1–3 home promotion.
JP_GALA_END = calendar_runs.GALA_END  # September 11, 2023, 10:59:59 JST
PARKED_RERUNS = calendar_runs.PARKED_RERUNS
BANNERLESS_SKIPPED = {617, 10016, 10107, 10108, 9000040}
SPEEDS = ("1", "2", "3.5", "7")  # weeks a week (patcher.html names them)

# Rotating content: these tables move with the calendar.
ROTATING = (
    "m_beginner_campaign",
    "m_big_hunt_schedule",
    "m_big_hunt_score_reward_group_schedule",
    "m_big_hunt_weekly_attribute_score_reward_group_schedule",
    "m_cage_ornament",
    "m_comeback_campaign",
    "m_consumable_item_term",
    "m_costume_collection_bonus",
    "m_dokan",
    "m_enhance_campaign",
    "m_event_quest_chapter",
    "m_event_quest_daily_group",
    "m_event_quest_guerrilla_free_open",
    "m_event_quest_labyrinth_season",
    "m_event_quest_limit_content",
    "m_event_quest_limit_content_deck_restriction",
    "m_explore",
    "m_gacha_medal",
    "m_gimmick_sequence",
    "m_gimmick_sequence_schedule",
    "m_important_item_effect",
    "m_login_bonus",
    "m_mission_pass",
    "m_mission_term",
    "m_mom_banner",
    "m_mom_point_banner",
    "m_omikuji",
    "m_portal_cage_access_point_function_group_schedule",
    "m_premium_item",
    "m_pvp_season",
    "m_quest_bonus_term_group",
    "m_quest_campaign",
    "m_quest_schedule",
    "m_shop",
    "m_shop_item_cell_term",
    "m_tip",
    "m_title_flow_movie",
    "m_webview_mission",
    "m_webview_panel_mission",
)
# The main story, character and memoir lists, collections and the character
# viewer keep their original dates, so they count as already released.
# m_maintenance and the advert tables are handled as in the everything-open
# patch, which leaves the fortune draws (m_omikuji) closed.


def state_path():
    """Return the path to the calendar's saved state file."""
    return config.GAME_DB_PATH.parent / "calendar.json"


def peek_state():
    """The calendar's saved state as it is, without read_state's upkeep.

    Upkeep moves and rebuilds files; this is for pages that only show the clock.
    """
    state = runtime.read_json(state_path())
    return state if isinstance(state, dict) and state.get("loopStart") else None


def read_state():
    """Read the calendar state, applying pending file moves, rebuilds, and view refresh."""
    state = runtime.read_json(state_path())
    if not (isinstance(state, dict) and state.get("loopStart")):
        return None
    move_next(state)
    if state.get("dataVersion") != DATA_VERSION:
        activate_loop(state)
        if next_file().exists():
            prepare_next(state)
        state["dataVersion"] = DATA_VERSION
        write_state(state)
    refresh_view(state)
    return state


def write_state(state):
    """Write the calendar state file."""
    runtime.write_json(state_path(), state, indent=2)


def start_of_day(ms):
    """Return the start of the game day (08:00 UTC) containing ms."""
    return (ms - DAY_START) // DAY * DAY + DAY_START


def auto_weeks(state, real):
    """Whole weeks a faster speed has added since it was chosen, one step per daily reset."""
    twice = round(float(state.get("speed", 1)) * 2)
    since = state.get("speedSince") or real
    days = max(0, (start_of_day(real) - since) // DAY)
    return days * (twice - 2) // 14


def game_now(state, real=None):
    """Return the game clock in milliseconds for the state and real time."""
    real = now_ms() if real is None else real
    return real + state.get("jumpMillis", 0) + auto_weeks(state, real) * WEEK


def now_ms():
    """Return the current time in milliseconds since the epoch."""
    return int(datetime.now(UTC).timestamp() * 1000)


def loop_end(state):
    """Return the timestamp when the current loop ends."""
    return state["loopStart"] + loop_weeks(state) * WEEK


def loop_weeks(state):
    """Return the number of weeks in the current loop's timeline."""
    return timeline_of(state).weeks


def launch_of(state):
    """Return the launch timestamp of the current loop's timeline."""
    return timeline_of(state).launch


def week_of(state, game):
    """Return the one-based week number of game within the current loop."""
    return (game - state["loopStart"]) // WEEK + 1


def original(state, game):
    """The same moment in the original service."""
    return game - (state["loopStart"] - launch_of(state))


def shown_clock(state, real=None):
    """The time the game sees.

    Real time with the calendar off; otherwise the calendar's time, moved back to the original service
    by "Show original dates".
    """
    real = now_ms() if real is None else real
    if not state:
        return real
    game = game_now(state, real)
    return original(state, game) if state.get("originalDates") else game


def client_days_file():
    """The day-marker reset file beside the save.

    The launcher clears the game's day markers before the game next starts (GameProcessProvider,
    LunarLauncher.m).
    """
    return config.GAME_DB_PATH.parent / "client-days.reset"


def clock_moved(before, after):
    """Clear day markers when the game clock moves backwards.

    The game keeps day markers (the last day it showed the login bonus, Mama's News, the roulette's
    FREE badge...) and counts only a later day as a new one. When its clock goes back they would hide
    those until the old day came round again, so they are cleared.
    """
    if after < before:
        mark_client_days_reset()


_client_days_reset_hooks = []


def register_client_days_reset_hook(hook):
    """Register an explicit callback for each clearing of the day markers.

    For example the served devices' generation. Returns an idempotent disposer removing this
    registration; duplicate callbacks fire once while any registration remains.
    """
    token = object()
    _client_days_reset_hooks.append((token, hook))
    disposed = False

    def dispose():
        nonlocal disposed
        if disposed:
            return
        disposed = True
        if hook_entry := next((entry for entry in _client_days_reset_hooks if entry[0] is token), None):
            _client_days_reset_hooks.remove(hook_entry)

    return dispose


def mark_client_days_reset():
    """Clears the game's day markers before it next starts."""
    client_days_file().write_text("")
    hooks = []
    for _, hook in tuple(_client_days_reset_hooks):
        if not any(hook == existing for existing in hooks):
            hooks.append(hook)
    for hook in hooks:
        hook()


# --- Game data ---------------------------------------------------------------

# Runs the final game data lost: a rerun overwrote the original dates, or a
# finished event was parked in 2030 to 2099 (scripts/calendar_history.py).
HISTORY = Path(__file__).with_name("calendar_history.json")
# An event chapter's later runs are copies of its row with these ids, so each
# run opens in its own weeks: chapter + n * COPY_STEP for the nth later run.
COPY_STEP = 10_000_000
# Abyss Towers (EventQuestType 10) reran 2021-2023 before they stayed for good
# (notice 1037): each run is its own copy, with the floors it had then
# (tower_floors.json, from the weekly game data: 20, then 30, 40 and 50).
TOWER_TYPE = 10
TOWER_FLOORS = Path(__file__).with_name("tower_floors.json")


def history(path=HISTORY):
    """Return the recorded table runs from the calendar history file."""
    try:
        return json.loads(path.read_text())["tables"]
    except FileNotFoundError:
        return {}


# Home banners whose run is not restored: their summon is not listed then
# (Bunker leaves out summon 9000085; summon 159 is a parked rerun), so the
# banner would open the Summons screen on another summon.
UNRESTORED_BANNERS = {274, 365}


def history_spec(table, spec, timeline=None):
    """A table's recorded runs to restore (calendar_history.json)."""
    if table != "m_mom_banner" or (timeline is not None and timeline is not GLOBAL):
        return spec
    return dict(spec, rows={k: v for k, v in spec["rows"].items() if int(k) not in UNRESTORED_BANNERS})


runs = calendar_runs.date_ranges


def _rows(blob):
    """The rows of a table blob as (array header, [cell bytes])."""
    from patcher.patch_masterdata import read_array_len, skip_msgpack_value  # noqa: PLC0415 - deferred optional patcher dependency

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


# Tables whose rows replay every run as copies, and the id columns a copy moves
# by n * COPY_STEP: event chapters, and the Anecdotes (web panel missions: the
# mission and its target sheet; the sheet's story pages stay shared).
COPIED = {
    "m_event_quest_chapter": (0,),
    "m_webview_mission": (0, 3),
    "m_webview_panel_mission": (0,),
}


# The game's Library (Card Stories) and the Missions screen list the web
# missions of type 1, one row each; the live game had one row per Anecdote,
# its dates changed for each run. An Anecdote with several runs lists its runs
# as type 2 and gets one type-1 row for the lists at LIBRARY_SLOT * COPY_STEP,
# from its first run's start to its last run's end, with a sheet of its own
# (the game finds a mission's pages by its id) holding the first run's pages.
LIBRARY_SLOT = 99
MISSION_LISTED, MISSION_RUN = 1, 2


def library_missions(blob):
    """m_webview_mission with each Anecdote listed once (LIBRARY_SLOT)."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    rows = list(_rows(blob))
    runs = {}
    for _, cells in rows:
        runs.setdefault(msgpack.unpackb(cells[0]) % COPY_STEP, []).append(cells)
    out = []
    for header, cells in rows:
        row = list(cells)
        if len(runs[msgpack.unpackb(row[0]) % COPY_STEP]) > 1:
            row[2] = msgpack.packb(MISSION_RUN)
        out.append(header + b"".join(row))
    for base, group in sorted(runs.items()):
        if len(group) < 2:
            continue
        first = min(group, key=lambda c: msgpack.unpackb(c[0]))
        date = lambda c: b"\xd3" + struct.pack(">q", c)  # whole int64 cells, which the loop's date shift moves
        listed = msgpack.packb(base + LIBRARY_SLOT * COPY_STEP)
        cells = [
            listed,
            first[1],
            msgpack.packb(MISSION_LISTED),
            listed,
            date(min(msgpack.unpackb(c[4]) for c in group)),
            date(max(msgpack.unpackb(c[5]) for c in group)),
        ]
        out.append(bytes([0x90 | len(cells)]) + b"".join(cells))
    return _table(out)


def library_sheets(blob):
    """m_webview_panel_mission with the sheet of each library_missions row.

    The sheet holds the first run's pages, dated across all the runs.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    rows = list(_rows(blob))
    runs = {}
    for _, cells in rows:
        runs.setdefault(msgpack.unpackb(cells[0]) % COPY_STEP, {}).setdefault(msgpack.unpackb(cells[0]), []).append(cells)
    out = [header + b"".join(cells) for header, cells in rows]
    date = lambda c: b"\xd3" + struct.pack(">q", c)
    for base, sheets in sorted(runs.items()):
        if len(sheets) < 2:
            continue
        every = [c for pages in sheets.values() for c in pages]
        start, end = min(msgpack.unpackb(c[3]) for c in every), max(msgpack.unpackb(c[4]) for c in every)
        for page in sorted(sheets[min(sheets)], key=lambda c: msgpack.unpackb(c[1])):
            cells = [msgpack.packb(base + LIBRARY_SLOT * COPY_STEP), page[1], page[2], date(start), date(end)]
            out.append(bytes([0x90 | len(cells)]) + b"".join(cells))
    return _table(out)


def merge_overlaps(lost):
    """Runs with overlapping windows as one, keeping the first's.

    A run the history recorded twice: Anecdote: Tower's April 2022 run, 6 hours apart.
    """
    out = []
    for run in sorted(lost):
        if out and run[0] < out[-1][-1]:
            continue
        out.append(run)
    return out


def restore_runs(blob, spec, copies=None, table_name="m_event_quest_chapter"):
    """Give the rows calendar_history.json lists their runs.

    With copies (a dict), a row's later runs become copies of it (COPIED), recorded as
    copies[id] = [copy ids]; otherwise a row keeps its first run.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    keys, (start_col, end_col), lost = spec["key"], spec["dates"], spec["rows"]
    moved = COPIED.get(table_name, (0,))
    out = []
    for header, cells in _rows(blob):
        known = lost.get("|".join(str(msgpack.unpackb(cells[i])) for i in keys)) if max(start_col, end_col) < len(cells) else None
        if known is None:
            out.append(header + b"".join(cells))
            continue
        tower = copies is not None and table_name == "m_event_quest_chapter" and len(cells) > 1 and msgpack.unpackb(cells[1]) == TOWER_TYPE
        if table_name != "m_event_quest_chapter":
            known = merge_overlaps(known)
        ranges = runs((msgpack.unpackb(cells[start_col]), msgpack.unpackb(cells[end_col])), known, keep_runs=tower)
        for n, (start, end) in enumerate(ranges if copies is not None else ranges[:1]):
            row = list(cells)
            # Whole int64 cells, which the loop's date shift moves (shift_table).
            row[start_col], row[end_col] = b"\xd3" + struct.pack(">q", start), b"\xd3" + struct.pack(">q", end)
            if n:
                for col in moved:
                    row[col] = msgpack.packb(msgpack.unpackb(cells[col]) + n * COPY_STEP)
                first = msgpack.unpackb(cells[0])
                copies.setdefault(first, []).append(first + n * COPY_STEP)
            out.append(header + b"".join(row))
    return _table(out)


def tower_floors(chapters, groups, sequences, group_col, floors):
    """Give each tower run the floors it had.

    A run with fewer than all of them gets a sequence of its first floors (sequence and group id: the
    tower's + floors * COPY_STEP). floors: tower -> floor count per run, the base row's run first.
    Returns the chapter, sequence group and sequence tables.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    first_seq = {}
    for _, c in _rows(groups):
        first_seq.setdefault(msgpack.unpackb(c[0]), msgpack.unpackb(c[2]))
    quests = {}
    for _, c in _rows(sequences):
        quests.setdefault(msgpack.unpackb(c[0]), []).append((msgpack.unpackb(c[1]), c))
    chapter_rows, new_groups, new_sequences, made = [], [], [], set()
    for header, cells in _rows(chapters):
        chapter = msgpack.unpackb(cells[0])
        counts = floors.get(str(chapter % COPY_STEP))
        n = chapter // COPY_STEP
        group = msgpack.unpackb(cells[group_col])
        seq = first_seq.get(group)
        row = list(cells)
        if counts and n < len(counts) and seq in quests and counts[n] < len(quests[seq]):
            want = counts[n]
            new_group, new_seq = group + want * COPY_STEP, seq + want * COPY_STEP
            if new_group not in made:
                made.add(new_group)
                new_groups.append(bytes([0x93]) + msgpack.packb(new_group) + msgpack.packb(1) + msgpack.packb(new_seq))
                for _order, qc in sorted(quests[seq], key=lambda q: q[0])[:want]:
                    new_sequences.append(bytes([0x90 | len(qc)]) + msgpack.packb(new_seq) + b"".join(qc[1:]))
            row[group_col] = msgpack.packb(new_group)
        chapter_rows.append(header + b"".join(row))
    keep = lambda blob: [h + b"".join(c) for h, c in _rows(blob)]
    return _table(chapter_rows), _table(keep(groups) + new_groups), _table(keep(sequences) + new_sequences)


# A rerun event's earlier runs as they were (scripts/event_runs.py): each its
# own exchange and medal (EventQuestLink), the medal its page shows and the
# quests it had. The final game data keeps the last run's only. The server
# pays each run's drops and quest bonuses from the same file.
EVENT_RUNS = Path(__file__).with_name("event_runs.json")
RUN_IDS = 100  # an earlier run's own link, sequence group and sequences: id + (RUN_IDS + n) * COPY_STEP


def event_run_data(path=EVENT_RUNS):
    """Return the recorded per-run event chapter data from path."""
    try:
        return json.loads(path.read_text())["chapters"]
    except FileNotFoundError:
        return {}


def regional_run_medals(runs, links):
    """Adapt the Global history to the exchanges in the Japanese master.

    Link 7's shop charges 11 there. Link 20 reuses shop 6009 for both runs because JP has neither shop
    98013 nor its medal 93015.
    """
    for chapter, n, shop, medal in (("503", 0, 10001, 11), ("512", 1, 6009, 28)):
        recorded = runs.get(chapter, [])
        run = recorded[n] if n < len(recorded) else None
        if not run or links.get(run["link"]) != (LINK_SHOP, shop, CONSUMABLE_ITEM, medal):
            continue
        row = run["link_row"]
        old = row["possession_id"]
        row.update(shop=shop, possession_id=medal)
        run["regional_link"] = True
        bonuses = (pays for rules in run["bonuses"].values() for _, _, _, pays in rules)
        for rewards in (*run["drops"].values(), *bonuses):
            for reward in rewards:
                if reward[:2] == [CONSUMABLE_ITEM, old]:
                    reward[1] = medal


def event_runs(chapters, links, groups, sequences, runs, cols):
    """Give each chapter copy of a rerun event its run's link, displayed medal and quests.

    The link is a new row with that run's exchange and medal, and the chapter gets a sequence group of
    its own with the quests the run had, each the run's copy (quest + its step). runs: base chapter ->
    per-run data, the last run None; cols: the chapter's link, display and group columns. Returns the
    chapter, link, sequence group and sequence tables.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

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


def run_items(chapters, runs):
    """The consumable items each earlier run's chapter copy drops, by chapter id.

    These are its run's drops, not the final game data's.
    """
    out = {}
    for chapter in chapters:
        recorded = runs.get(str(chapter % COPY_STEP)) or []
        n = chapter // COPY_STEP
        run = recorded[n] if n < len(recorded) else None
        if run:
            out[chapter] = {d[1] for drops in run.get("drops", {}).values() for d in drops if d[0] == CONSUMABLE_ITEM}
    return out


def variation_runs(jp):
    """Restore the quest fields and box prize routes from the dated masters.

    The final master retains each Variation's original ticket link, bonus groups and reward preview. The
    JP file predates the first Global runs.
    """
    data = json.loads(Path(__file__).with_name("variation_runs.json").read_text(encoding="utf-8"))
    out = {}
    for chapter, run in data.items():
        local = run.pop("jp")
        if jp:
            run.update(local)
        run["regional_link"] = True
        out[chapter] = [run, None]
    return out


def variation_routes(toc, blob, changed, schemas, variations, jp):
    """Restore the items listed for each summon level and the tickets' quest shortcuts.

    Acquisition routes aren't shifted by shift_dates.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    table = "m_possession_acquisition_route"
    if not variations or table not in toc:
        return
    dates = {
        c: (s, e)
        for c, s, e in _read(toc, blob, changed, schemas, "m_event_quest_chapter", "EventQuestChapterId", "StartDatetime", "EndDatetime")
    }
    # Dated summon routes for the remaining 35 sets. A level records its
    # shared material list key followed by the other (type, id) pairs.
    catalog = json.loads(Path(__file__).with_name("variation_levels.json").read_text(encoding="utf-8"))
    local = catalog["jp"] if jp else {}
    levels = {}
    for key, spec in catalog["sets"].items():
        chapter = spec["chapter"] + (COPY_STEP if spec.get("rerun") else 0)
        if chapter not in dates:
            continue
        start, end = dates[chapter]
        start += spec.get("opens_days", 0) * DAY
        for level, prizes in spec["levels"].items():
            asset = f"event_{spec.get('art', key)}_{int(level) % 1000:02d}"
            levels[int(level)] = (asset, start, end, local.get(level, prizes))

    def restore(data):
        # The final masters still list a few of these materials. Replace
        # those rows so a listed item cannot get double weight.
        rows = [r for r in msgpack.unpackb(data) if not (r[3] == 3 and r[4] in levels and r[5].startswith("2/event_"))]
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
                # Notice 822 opened Vol. 2 one week into the crossover.
                opens = start + (7 * DAY if asset.startswith("event_319_") else 0)
                for kind, items in prizes.items():
                    for item in items:
                        add(int(kind), item, 3, int(level), f"2/{asset}/0/4/21/0", opens, end + 2 * DAY)
        for level, (asset, start, end, prizes) in levels.items():
            pool, *other = prizes
            for item in catalog["materials"][str(pool)]:
                add(5, item, 3, level, f"2/{asset}/0/4/21/0", start, end + 2 * DAY)
            for kind, item in other:
                add(kind, item, 3, level, f"2/{asset}/0/4/21/0", start, end + 2 * DAY)
        rows.sort(key=lambda r: (r[0], r[1], r[2]))
        return msgpack.packb(rows)

    pm.apply_to_table(toc, blob, changed, table, restore)


def record_runs(jp):
    """Only Records that ran more than once in this region have extra exchanges."""
    rows = event_run_data((JAPAN if jp else GLOBAL).event_runs)
    return {key: editions for key, editions in rows.items() if len(editions) > 1}


def expand_open_runs(path):
    """Give each Record and Variation edition its own quests and currency.

    Copies inherit the selected chapter's window, including closed chapters. Keep Calendar's run indices so clears and
    reward sources survive switches.
    """
    import msgpack  # noqa: PLC0415
    from patcher import patch_masterdata as pm  # noqa: PLC0415
    from tools import dump_masterdata  # noqa: PLC0415

    toc, blob = read_master(path)
    schemas = dump_masterdata.load_schemas()
    table = "m_event_quest_chapter"
    if table not in toc or "m_possession_acquisition_route" not in toc:
        return
    jp = is_japanese(toc, blob, schemas)
    variations = variation_runs(jp)
    runs = {**record_runs(jp), **variations}
    copies = {int(ch): [int(ch) + n * COPY_STEP for n in range(1, len(versions))] for ch, versions in runs.items()}
    chapters = {r["EventQuestChapterId"]: r for r in table_rows(toc, blob, {}, schemas, table)}
    if not copies.keys() <= chapters.keys() or any(ch + COPY_STEP in chapters for ch in copies):
        return
    changed = {}
    for name, (_, columns) in schemas.items():
        if name in toc and any(i == 0 and col == "EventQuestChapterId" for i, _, col in columns):
            pm.apply_to_table(toc, blob, changed, name, lambda b: copy_chapter_rows(b, copies))

    # Keep editions together in order, without colliding with the next chapter.
    stride = max(map(len, runs.values()))
    cols = {name: i for i, _, name in schemas[table][1]}

    def posters(data):
        rows = []
        for header, cells in _rows(data):
            ch = msgpack.unpackb(cells[0])
            if str(ch) in variations:
                cells[cols["BannerAssetId"]] = msgpack.packb(ch)
            edition, base = divmod(ch, COPY_STEP)
            for name in ("SortOrder", "DisplaySortOrder"):
                i = cols[name]
                order = msgpack.unpackb(cells[i]) * stride
                cells[i] = msgpack.packb(order + len(copies.get(base, ())) - edition)
            rows.append(header + b"".join(cells))
        return _table(rows)

    pm.apply_to_table(toc, blob, changed, table, posters)
    apply_run_tables(toc, blob, changed, schemas, runs)
    variation_routes(toc, blob, changed, schemas, variations, jp)
    sort_like_origin(toc, blob, changed, schemas)
    write_master(toc, blob, changed, path)


def apply_event_runs(toc, blob, changed, schemas, timeline=None):
    """Gives each restored run of a rerun event its own exchange, medal and quests (event_runs)."""
    timeline = timeline or GLOBAL
    runs = event_run_data(timeline.event_runs)
    names = ("m_event_quest_chapter", "m_event_quest_link", "m_event_quest_sequence_group", "m_event_quest_sequence")
    if not runs or not all(n in toc for n in names):
        return None
    links = _read(
        toc,
        blob,
        changed,
        schemas,
        "m_event_quest_link",
        "EventQuestLinkId",
        "DestinationDomainType",
        "DestinationDomainId",
        "PossessionType",
        "PossessionId",
    )
    by_link = {r[0]: r[1:] for r in links}
    if timeline is GLOBAL:
        regional_run_medals(runs, by_link)  # Japan's own runs need no adapting
    jp = by_link.get(7) == (LINK_SHOP, 10001, CONSUMABLE_ITEM, 11)
    variations = variation_runs(jp)
    runs.update(variations)
    apply_run_tables(toc, blob, changed, schemas, runs)
    return variations, jp


def apply_run_tables(toc, blob, changed, schemas, runs):
    """Rewrite the shifting event quest tables and their run copies in the master data."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415

    names = ("m_event_quest_chapter", "m_event_quest_link", "m_event_quest_sequence_group", "m_event_quest_sequence")
    index = {name: i for i, _, name in schemas["m_event_quest_chapter"][1]}
    cols = {
        "link": index["EventQuestLinkId"],
        "display": index["EventQuestDisplayItemGroupId"],
        "group": index["EventQuestSequenceGroupId"],
    }
    tables = {}
    for n in names:
        pm.apply_to_table(toc, blob, changed, n, lambda b, n=n: tables.__setitem__(n, bytes(b)) or 0)
    built = event_runs(*(tables[n] for n in names), runs=runs, cols=cols)
    for n, new in zip(names, built, strict=False):
        pm.apply_to_table(toc, blob, changed, n, lambda b, new=new: new)
    apply_run_quests(toc, blob, changed, schemas, runs)


def table_rows(toc, blob, changed, schemas, name):
    """A table's rows as {column: value}."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    names = [n for _, _, n in schemas[name][1]]
    got = []
    pm.apply_to_table(toc, blob, changed, name, lambda b: got.append(bytes(b)) or 0)
    return [dict(zip(names, msgpack.unpackb(h + b"".join(c)), strict=False)) for h, c in _rows(got[0])] if got else []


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
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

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
        pm.apply_to_table(toc, blob, changed, name, lambda b, packed=packed: packed)


# The banner each run showed (scripts/event_banners.py): the final game data
# keeps the last run's, which for a rerun says "Resurrected". chapters: base
# chapter -> banner per run (None: the final one); home: home-screen banner
# row -> the image its restored first run showed; notices: home-screen banner
# row -> the notice rebuilt for it (the pack lacks its own; build_event_notices.py).
EVENT_BANNERS = Path(__file__).with_name("event_banners.json")
NOTICE_DESTINATION = 23  # a home banner's DestinationDomainType for a notice


def event_banner_data(path=EVENT_BANNERS):
    """Return the recorded event banner data from path, or an empty dict when absent."""
    if path is None:
        return {}
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


class Timeline(NamedTuple):
    """A region's live service as a loop replays it.

    launch: the Wednesday 02:00 UTC that starts its first week (loops stay whole weeks on one grid);
    weeks: weeks per loop; first_summons: when its first summons opened after launch; history,
    event_runs, tower_floors and event_banners: the runs its own master data files recorded (None:
    none).
    """

    name: str
    launch: int
    weeks: int
    first_summons: int
    history: Path
    event_runs: Path
    tower_floors: Path
    event_banners: Path | None


GLOBAL = Timeline("global", LAUNCH, LOOP_WEEKS, FIRST_SUMMONS, HISTORY, EVENT_RUNS, TOWER_FLOORS, EVENT_BANNERS)
# Japan launched on Thursday 18 February 2021 at 03:00 UTC (12:00 JST), 23
# weeks before Global; its loop ends with Global's (2024-04-24), so it is 167
# weeks. Its banners and notices are Global's (event_banners.json) and are
# not used: the Japanese rows reuse their ids for other content.
JAPAN = Timeline(
    "jp",
    LAUNCH - 23 * WEEK,
    LOOP_WEEKS + 23,
    25 * 60 * 60 * 1000,
    Path(__file__).with_name("calendar_history_jp.json"),
    Path(__file__).with_name("event_runs_jp.json"),
    Path(__file__).with_name("tower_floors_jp.json"),
    None,
)


def timeline_of(state):
    """The timeline a loop replays.

    Japan's when calendar.json names its launch ("launch", "weeks"), else Global's (every calendar
    started before Japan's timeline was added).
    """
    return JAPAN if state and state.get("launch") == JAPAN.launch else GLOBAL


def set_timeline(state, timeline):
    """Records the loop's timeline in calendar.json, where the server reads it too."""
    if timeline is GLOBAL:
        state.pop("launch", None)
        state.pop("weeks", None)
    else:
        state["launch"], state["weeks"] = timeline.launch, timeline.weeks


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


@lru_cache(maxsize=2)
def _region_timeline(origin, version):
    from tools import dump_masterdata  # noqa: PLC0415 - deferred optional tools dependency

    toc, blob = read_master(origin)
    return JAPAN if is_japanese(toc, blob, dump_masterdata.load_schemas()) else GLOBAL


def region_timeline():
    """The timeline a new loop replays: the loaded master data's region.

    Global's when there is none to read yet.
    """
    try:
        origin = origin_file()
        return _region_timeline(origin, pod_file_cache.version(origin))
    except (ValueError, OSError):
        return GLOBAL


def data_timeline(timeline, japanese):
    """Whose recorded runs a build restores: the timeline's own when the master data is that region's.

    A Global timeline on Japanese master data is a loop started before Japan's timeline was added,
    which keeps Global's runs until it ends; a Japanese timeline on Global data (the master data
    switched mid-loop) uses Global's.
    """
    return JAPAN if timeline is JAPAN and japanese else GLOBAL


def event_banners(chapters, banners, banner_col):
    """Gives each run's chapter row (chapter + n * COPY_STEP) the banner its run had."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    if not banners:
        return chapters
    out = []
    for header, cells in _rows(chapters):
        chapter = msgpack.unpackb(cells[0])
        recorded = banners.get(str(chapter % COPY_STEP)) or []
        n = chapter // COPY_STEP
        row = list(cells)
        if n < len(recorded) and recorded[n] is not None and banner_col < len(cells):
            row[banner_col] = msgpack.packb(recorded[n])
        out.append(header + b"".join(row))
    return _table(out)


def home_banners(rows, home, name_col):
    """Gives each home-screen banner row its restored run's image."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    if not home:
        return rows
    out = []
    for header, cells in _rows(rows):
        name = home.get(str(msgpack.unpackb(cells[0])))
        row = list(cells)
        if name and name_col < len(cells):
            row[name_col] = msgpack.packb(name)
        out.append(header + b"".join(row))
    return _table(out)


def home_notices(rows, notices, type_col, target_col):
    """Points each home-screen banner whose notice was lost at the one rebuilt for it."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    if not notices:
        return rows
    out = []
    for header, cells in _rows(rows):
        notice = notices.get(str(msgpack.unpackb(cells[0])))
        row = list(cells)
        if notice and max(type_col, target_col) < len(cells):
            row[type_col], row[target_col] = msgpack.packb(NOTICE_DESTINATION), msgpack.packb(notice)
        out.append(header + b"".join(row))
    return _table(out)


def apply_event_banners(toc, blob, changed, schemas, timeline=None):
    """Each run's chapter and home-screen banner as the run had them (event_banners)."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    data = event_banner_data((timeline or GLOBAL).event_banners)
    if data.get("chapters") and "m_event_quest_chapter" in toc:
        col = next(i for i, _, name in schemas["m_event_quest_chapter"][1] if name == "BannerAssetId")
        pm.apply_to_table(toc, blob, changed, "m_event_quest_chapter", lambda b: event_banners(b, data["chapters"], col))
    columns = {name: i for i, _, name in schemas["m_mom_banner"][1]} if "m_mom_banner" in schemas else {}
    if data.get("home") and "m_mom_banner" in toc:
        pm.apply_to_table(toc, blob, changed, "m_mom_banner", lambda b: home_banners(b, data["home"], columns["BannerAssetName"]))
    if data.get("notices") and "m_mom_banner" in toc:
        pm.apply_to_table(
            toc,
            blob,
            changed,
            "m_mom_banner",
            lambda b: home_notices(b, data["notices"], columns["DestinationDomainType"], columns["DestinationDomainId"]),
        )


def copy_chapter_rows(blob, copies):
    """Adds a row for each chapter copy to a table keyed by event chapter (first column)."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    out = []
    for header, cells in _rows(blob):
        out.append(header + b"".join(cells))
        out.extend(
            header + msgpack.packb(copy) + b"".join(cells[1:]) for copy in (copies.get(msgpack.unpackb(cells[0]), []) if cells else [])
        )
    return _table(out)


def keep_key_order(blob):
    """Put rows in their first column's order, ties as they were.

    The game finds rows by binary search (MasterMemory), so a table must stay in key order; copies
    written beside the rows they copy break it, and the game then misses rows that are there
    (CalculatorQuest.TryGetEventQuestType: every auto-repeat stopped).
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

    rows = list(_rows(blob))
    rows.sort(key=lambda r: msgpack.unpackb(r[1][0]) if r[1] else 0)
    return _table([header + b"".join(cells) for header, cells in rows])


def sort_like_origin(toc, blob, changed, schemas):
    """Each changed table whose rows the original data keeps in first-column order, back in that order."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    for table in list(changed):
        if table not in schemas or not schemas[table][1]:
            continue
        ids = [r[0] for r in _read(toc, blob, {}, schemas, table, schemas[table][1][0][2])]
        if all(a <= b for a, b in itertools.pairwise(ids)):
            pm.apply_to_table(toc, blob, changed, table, keep_key_order)


def jp_october_daily(blob):
    """Bridge only the hole between JP daily draws 50006 and 50007.

    The first twelve snapshots scheduled group 1054 for the entire month.
    Later data stops it on Oct 19. Use that same draw until the replacement
    starts Oct 26 so the door and the Premium list share a daily counter.
    """
    import msgpack  # noqa: PLC0415

    out = []
    for header, cells in _rows(blob):
        row = list(cells)
        if len(row) >= 6 and [msgpack.unpackb(v) for v in row[2:6]] == [5, 1054, 1633014000000, 1634569199000]:
            row[5] = b"\xd3" + struct.pack(">q", 1635173999000)
        out.append(header + b"".join(row))
    return _table(out)


def jp_daily_schedule(blob):
    """Use half-open windows for the room door and the Premium tab alike."""
    import msgpack  # noqa: PLC0415

    rows = [(h, list(c)) for h, c in _rows(jp_october_daily(blob))]
    windows = sorted(
        (msgpack.unpackb(c[4]), msgpack.unpackb(c[5]), msgpack.unpackb(c[3]), i)
        for i, (_, c) in enumerate(rows)
        if len(c) >= 6 and msgpack.unpackb(c[2]) == 5
    )
    for (_, end, group, i), (start, _, following, _) in itertools.pairwise(windows):
        # Some rows for the very same draw split across a maintenance break.
        if start - end == 1000 or (following == group and start - end == 11 * 3600000 + 1000):
            rows[i][1][5] = b"\xd3" + struct.pack(">q", start)
    if windows:
        _, end, group, i = windows[-1]
        if group == 2284 and end == 1714456799000:
            # Repeat the last daily until the loop resets. No extra phase.
            rows[i][1][5] = b"\xd3" + struct.pack(">q", JAPAN.launch + JAPAN.weeks * WEEK)
    return _table([head + b"".join(cells) for head, cells in rows])


def restore_history(toc, blob, changed, schemas, timeline=None):
    """Puts the runs the final game data lost back, before the loop's shift."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    timeline = timeline or GLOBAL
    daily = "m_portal_cage_access_point_function_group_schedule"
    if timeline is JAPAN and daily in toc:
        pm.apply_to_table(toc, blob, changed, daily, jp_daily_schedule)
    copies, other = {}, {}
    for table, raw_spec in history(timeline.history).items():
        spec = history_spec(table, raw_spec, timeline)
        kept = copies if table == "m_event_quest_chapter" else other if table in COPIED else None
        pm.apply_to_table(toc, blob, changed, table, lambda b, s=spec, t=table, k=kept: restore_runs(b, s, k, table_name=t))
    if copies:
        for table, (_, columns) in schemas.items():
            if (
                table != "m_event_quest_chapter"
                and table in toc
                and any(index == 0 and name == "EventQuestChapterId" for index, _, name in columns)
            ):
                pm.apply_to_table(toc, blob, changed, table, lambda b: copy_chapter_rows(b, copies))
    if "m_webview_mission" in toc:
        pm.apply_to_table(toc, blob, changed, "m_webview_mission", library_missions)
        pm.apply_to_table(toc, blob, changed, "m_webview_panel_mission", library_sheets)
    apply_tower_floors(toc, blob, changed, schemas, timeline.tower_floors)
    return copies


def apply_tower_floors(toc, blob, changed, schemas, path=TOWER_FLOORS):
    """Gives each Abyss Tower run its own floors (tower_floors)."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    try:
        floors = json.loads(path.read_text())["floors"]
    except FileNotFoundError:
        return
    names = ("m_event_quest_chapter", "m_event_quest_sequence_group", "m_event_quest_sequence")
    if not all(n in toc for n in names):
        return
    group_col = next(i for i, _, name in schemas["m_event_quest_chapter"][1] if name == "EventQuestSequenceGroupId")
    tables = {}
    for n in names:
        pm.apply_to_table(toc, blob, changed, n, lambda b, n=n: tables.__setitem__(n, bytes(b)) or 0)
    built = tower_floors(*(tables[n] for n in names), group_col=group_col, floors=floors)
    for n, new in zip(names, built, strict=False):
        pm.apply_to_table(toc, blob, changed, n, lambda b, new=new: new)


# An event's medal exchange and the items it gives. The final game data keeps
# each event's last run only: its exchange (EventQuestLink) and the medals and
# tickets its quests drop date from that run. A chapter whose other runs the
# calendar restores opened without the exchange to spend its medals in
# (chapter 510 from 2021, its shop 6064 from 2023), and with medals and tickets
# not yet or no longer valid (chapter 300's tickets in 2023, its run in 2022).
# The exchange and every item the chapter gives open when it first does and
# stay until its last run ends.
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
    for medal, shop in enumerate(patcher.monthly_mama_shops(shops), 7001):
        term = items.get(medal)
        dates = medal_dates.get(term, item_terms.get(term))
        if shop in shops and dates and dates != shops[shop][1:]:
            shop_dates[shop] = dates
    return {"m_shop": shop_dates, "m_shop_item_cell_term": term_dates, "m_consumable_item_term": medal_dates}


def set_dates(blob, columns, dates):
    """Gives the rows keyed by their first cell the (start, end) in dates."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency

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
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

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
    pm.apply_to_table(toc, blob, changed, "m_event_quest_link", lambda b: packed)
    if replacements:
        packed = _table([msgpack.packb((key, *row)) for key, group in sorted(displays.items()) for row in group])
        pm.apply_to_table(toc, blob, changed, table, lambda b: packed)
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

        pm.apply_to_table(toc, blob, changed, "m_event_quest_chapter", replace_group)


def open_exchanges(toc, blob, changed, schemas):
    """Opens each event's medal exchange and items with its chapter (exchange_dates)."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    read = lambda table, *names: _read(toc, blob, changed, schemas, table, *names) if table in toc else []
    rows = lambda table, *names: {r[0]: r[1:] for r in read(table, *names)}
    # The generated quests already include each run's regional pickups.
    given = chapter_items(read)
    links = rows("m_event_quest_link", "EventQuestLinkId", "DestinationDomainType", "DestinationDomainId", "PossessionType", "PossessionId")
    align_event_items(toc, blob, changed, schemas, links, given)
    found = exchange_dates(
        read("m_event_quest_chapter", "EventQuestChapterId", "EventQuestLinkId", "StartDatetime", "EndDatetime"),
        links,
        rows("m_shop", "ShopId", "ShopItemCellGroupId", "StartDatetime", "EndDatetime"),
        read("m_shop_item_cell_group", "ShopItemCellGroupId", "ShopItemCellTermId"),
        rows("m_shop_item_cell_term", "ShopItemCellTermId", "StartDatetime", "EndDatetime"),
        dict(read("m_consumable_item", "ConsumableItemId", "ConsumableItemTermId")),
        rows("m_consumable_item_term", "ConsumableItemTermId", "StartDatetime", "EndDatetime"),
        given,
    )
    for table, dates in found.items():
        if dates:
            index = {name: i for i, _, name in schemas[table][1]}
            columns = (index["StartDatetime"], index["EndDatetime"])
            pm.apply_to_table(toc, blob, changed, table, lambda b, c=columns, d=dates: set_dates(b, c, d))
    return found


def shift_table(blob, columns, offset):
    """Move every dated int64 cell in columns by offset; far-future dates become NEVER."""
    from patcher.patch_masterdata import read_array_len, skip_msgpack_value  # noqa: PLC0415 - deferred optional patcher dependency

    count, pos = read_array_len(blob, 0)
    moved = 0
    for _ in range(count):
        cells, p = read_array_len(blob, pos)
        for index in range(cells):
            if index in columns and blob[p] == 0xD3:
                value = struct.unpack(">q", blob[p + 1 : p + 9])[0]
                if EARLIEST <= value < FOREVER:
                    struct.pack_into(">q", blob, p + 1, value + offset)
                    moved += 1
                elif FOREVER <= value < NEVER:
                    struct.pack_into(">q", blob, p + 1, NEVER)
            p = skip_msgpack_value(blob, p)
        pos = p
    return moved


def cap_table(blob, columns, latest):
    """Moves every dated int64 cell in columns later than latest back to latest."""
    from patcher.patch_masterdata import read_array_len, skip_msgpack_value  # noqa: PLC0415 - deferred optional patcher dependency

    count, pos = read_array_len(blob, 0)
    for _ in range(count):
        cells, p = read_array_len(blob, pos)
        for index in range(cells):
            if index in columns and blob[p] == 0xD3 and struct.unpack(">q", blob[p + 1 : p + 9])[0] > latest:
                struct.pack_into(">q", blob, p + 1, latest)
            p = skip_msgpack_value(blob, p)
        pos = p
    return 0


# Tables the calendar doesn't move are all in the past in a loop's dates (2026
# on): every character listed, every filter complete. The copy for "Show
# original dates" (2021 on, view=True) caps their start dates at launch so
# the game behaves the same: the final game data lists 33 characters (the
# starting cast among them) only from 2022, and Enhance > Characters was
# empty. Story chapters (m_main_quest_chapter) keep their dates and open as
# the calendar reaches them, as in the live game. m_catalog_term keeps its
# dates too: the server compares it in the live service's dates (summon notices).
VIEW_FROM_LAUNCH = {
    "m_character": ("ListSettingDisplayStartDatetime",),
    "m_list_setting_ability_group": ("ListSettingDisplayStartDatetime",),
    "m_parts_series": ("ListSettingDisplayStartDatetime",),
    "m_character_viewer_field": ("PublishDatetime",),
    "m_costume_lottery_effect_release_schedule": ("ReleaseDatetime",),
    "m_possession_acquisition_route": ("StartDatetime",),
    "m_navi_cut_in": ("StartDatetime",),
    "m_appeal_dialog": ("StartDatetime",),
    "m_stained_glass": ("EmptyDisplayStartDatetime", "LockDisplayStartDatetime"),
}


def gate_chapters(blob, id_index, column, offset, open_ids, launch=LAUNCH):
    """Story chapters released after launch open on their dates moved by offset.

    Those in open_ids open at the loop's start instead.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher.patch_masterdata import read_array_len, skip_msgpack_value  # noqa: PLC0415 - deferred optional patcher dependency

    count, pos = read_array_len(blob, 0)
    for _ in range(count):
        cells, p = read_array_len(blob, pos)
        chapter, at = None, None
        for index in range(cells):
            if index == id_index:
                end = skip_msgpack_value(blob, p)
                chapter = msgpack.unpackb(bytes(blob[p:end]))
            if index == column and blob[p] == 0xD3:
                at = p
            p = skip_msgpack_value(blob, p)
        if at is not None:
            value = struct.unpack(">q", blob[at + 1 : at + 9])[0]
            if launch <= value < FOREVER:  # earlier: open from the start
                struct.pack_into(">q", blob, at + 1, (launch if chapter in open_ids else value) + offset)
        pos = p
    return 0


# With the Original calendar story chapters open on their release dates, in
# the first loop only: from the second the player has been through the story.
# Chapters the player has reached (a quest cleared in them) stay open.
def all_chapters():
    """Return the set of all main quest chapter ids."""
    return {r["MainQuestChapterId"] for r in table("MainQuestChapter")}


def reached_chapters():
    """Chapters with a quest any player of this save has cleared, and each player's current chapter.

    Pod Programs › Story Jump puts a player at the start of a chapter with nothing in it cleared yet.
    """
    try:
        db = sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)
        try:
            cleared = {q for (q,) in db.execute("select distinct quest_id from user_quests where clear_count > 0")}
            try:
                heads = {s for (s,) in db.execute("select distinct head_quest_scene_id from user_main_quest")}
            except sqlite3.Error:  # a save without the table: cleared quests only
                heads = set()
        finally:
            db.close()
    except sqlite3.Error:
        return set()
    scene_quest = {r["QuestSceneId"]: r["QuestId"] for r in table("QuestScene")}
    cleared |= {scene_quest[s] for s in heads if s in scene_quest}
    sequence = {r["QuestId"]: r["MainQuestSequenceId"] for r in table("MainQuestSequence")}
    group = {r["MainQuestSequenceId"]: r["MainQuestSequenceGroupId"] for r in table("MainQuestSequenceGroup")}
    chapter = {r["MainQuestSequenceGroupId"]: r["MainQuestChapterId"] for r in table("MainQuestChapter")}
    return {chapter[group[sequence[q]]] for q in cleared if q in sequence and sequence[q] in group and group[sequence[q]] in chapter}


def open_chapters(state):
    """Return the chapter ids open under the original calendar for the state."""
    return reached_chapters() if state.get("loop", 1) <= 1 else all_chapters()


def reopen_reached_chapters():
    """Rebuild the game data so the chapters reached open now (Story Jump).

    Only the Original calendar's first loop locks chapters by date. Returns whether it rebuilt.
    """
    state = read_state()
    if state is None or state.get("loop", 1) > 1:
        return False
    activate_loop(state)
    if state.get("originalDates"):
        build_view(state)
    return True


def read_master(path):
    """A master data file's table of contents and table blob."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from Crypto.Cipher import AES  # noqa: PLC0415 - deferred optional Crypto dependency
    from Crypto.Util.Padding import unpad  # noqa: PLC0415 - deferred optional Crypto dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    key, iv = bytes.fromhex(pm.DEFAULT_KEY), bytes.fromhex(pm.DEFAULT_IV)
    decoded = unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(Path(path).read_bytes()), AES.block_size)
    try:
        msgpack.unpackb(decoded, raw=False, strict_map_key=False)
        raise ValueError(t("pods.patcher.no_tables"))
    except msgpack.ExtraData as exc:
        return exc.unpacked, exc.extra


def _read(toc, blob, changed, schemas, table, *names):
    """A table's rows as tuples of the named columns."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    index = {name: i for i, _, name in schemas[table][1]}
    columns, out = [index[name] for name in names], []

    def collect(b):
        for _, cells in _rows(b):
            if max(columns) < len(cells):
                out.append(tuple(msgpack.unpackb(cells[i]) for i in columns))
        return 0

    pm.apply_to_table(toc, blob, changed, table, collect)
    return out


def shift_dates(toc, blob, changed, schemas, offset, tables=ROTATING):
    """Also normalize open-ended dates when the preview uses the original clock."""
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    moved = 0
    for table in tables:
        if table not in ROTATING or table not in toc or table not in schemas:
            continue
        columns = {i for i, kind, name in schemas[table][1] if kind == "long" and "Datetime" in name}
        moved += pm.apply_to_table(toc, blob, changed, table, lambda b, columns=columns: shift_table(b, columns, offset)) or 0
    return moved


def build_master(origin, output, offset, view=False, open_chapters=None, timeline=None):
    """Write origin's game data with rotating content moved forward by offset.

    view: the copy for "Show original dates" (VIEW_FROM_LAUNCH); open_chapters: story chapters open on
    their dates (moved by offset) except these (None: all open); timeline: the loop's (Timeline,
    default GLOBAL), whose launch offset counts from.
    """
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency
    from tools import dump_masterdata  # noqa: PLC0415 - deferred optional tools dependency

    if offset % WEEK:
        raise ValueError(t("pods.calendar.whole_weeks"))
    toc, blob = read_master(origin)
    schemas = dump_masterdata.load_schemas()
    timeline = timeline or GLOBAL
    data = data_timeline(timeline, is_japanese(toc, blob, schemas))
    changed = {}
    restore_history(toc, blob, changed, schemas, data)
    variations = apply_event_runs(toc, blob, changed, schemas, data)
    apply_event_banners(toc, blob, changed, schemas, data)
    open_exchanges(toc, blob, changed, schemas)
    moved = shift_dates(toc, blob, changed, schemas, offset)
    if open_chapters is not None and "m_main_quest_chapter" in toc:
        names = [name for _, _, name in schemas["m_main_quest_chapter"][1]]
        pm.apply_to_table(
            toc,
            blob,
            changed,
            "m_main_quest_chapter",
            lambda b: gate_chapters(
                b, names.index("MainQuestChapterId"), names.index("StartDatetime"), offset, set(open_chapters), timeline.launch
            ),
        )
    for table, names in (VIEW_FROM_LAUNCH if view else {}).items():
        if table in toc and table in schemas:
            columns = {index for index, kind, name in schemas[table][1] if name in names}
            pm.apply_to_table(toc, blob, changed, table, lambda b, c=columns: cap_table(b, c, timeline.launch))
    # The new routes open with their event, even in the original-date view.
    if variations:
        variation_routes(toc, blob, changed, schemas, *variations)
    for table, column in pm.EXPIRED_AD_TABLES.items():
        pm.apply_to_table(toc, blob, changed, table, lambda b, c=column: pm.expire_table_end(b, c))
    for table in pm.EMPTY_TABLES:
        if table in toc:
            changed[table] = msgpack.packb([], use_bin_type=True)
    for table, rows in pm.TABLE_ROW_ADDITIONS.items():
        pm.apply_to_table(toc, blob, changed, table, lambda b, r=rows: pm.add_table_rows(b, r))
    pm.apply_to_table(toc, blob, changed, "m_battle_group", pm.patch_wolf_chapter_battle_point)
    sort_like_origin(toc, blob, changed, schemas)
    write_master(toc, blob, changed, output)
    return moved


def write_master(toc, blob, changed, output):
    """Writes a master data file from read_master's tables, with the changed ones replaced."""
    import msgpack  # noqa: PLC0415 - deferred optional msgpack dependency
    from Crypto.Cipher import AES  # noqa: PLC0415 - deferred optional Crypto dependency
    from Crypto.Util.Padding import pad  # noqa: PLC0415 - deferred optional Crypto dependency
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency

    parts, layout, offset_in_blob = [], {}, 0
    for table, (start, length) in sorted(toc.items(), key=lambda item: item[1][0]):
        part = changed.get(table, blob[start : start + length])
        layout[table] = (offset_in_blob, len(part))
        parts.append(part)
        offset_in_blob += len(part)
    plain = msgpack.packb(layout, use_bin_type=True) + b"".join(parts)
    Path(output).write_bytes(
        AES.new(bytes.fromhex(pm.DEFAULT_KEY), AES.MODE_CBC, bytes.fromhex(pm.DEFAULT_IV)).encrypt(pad(plain, AES.block_size))
    )


def origin_file():
    """Return the original master data file, raising ValueError when missing."""
    origin = patcher.folder() / "origin.bin.e"
    if not origin.exists():
        raise ValueError(t("pods.patcher.load_original"))
    return origin


# The next loop's game data sits beside the master data, where the server
# looks for it (gametime.NextName): a full path in calendar.json goes stale
# when iOS moves the app's folder on an update. Not .bin.e, which the tools
# would take for the master data.
NEXT_NAME = "calendar-next.bin"


def next_file():
    """Return the path of the next loop's prepared game data file."""
    return config.RELEASE_DIR / NEXT_NAME


# "Show original dates": the game is sent its data with no date shift and its
# clock and times moved back by the loop's offset, so it shows 2021-2024
# (server: gametime.ViewOffset, service.ViewMasterName). The copy does not
# depend on the loop, so one serves every loop.
VIEW_NAME = "calendar-view.bin.e"


def view_file():
    """Return the path of the original-dates view game data file."""
    return config.RELEASE_DIR / VIEW_NAME


# Bumped when the copy's build changes, so a copy built before is rebuilt
# (refresh_view): 2 caps start dates at launch (VIEW_FROM_LAUNCH) and opens
# story chapters on their dates; 5 replays each event run with its own exchange;
# 6 has daily missions from launch (daily set 21-26's first run); 7 shows each run's own banner;
# 8 opens rebuilt notices from home banners whose notice was lost; 9 gives each earlier event run
# its own copies of its quests; 10 has daily quests from launch (chapters 1-6 and 8 and their schedules).
# 11 follows monthly Mama Medal terms.
VIEW_VERSION = "18"  # JP campaigns and the two Healer/Support rotations.
# Bumped when a loop's game data changes, so the loop in use is rebuilt
# (read_state): 1 opens story chapters on their dates; 2 keeps every table in key order (auto-repeat);
# 4 replays each event run with its own exchange, medal and quests (event_runs.json);
# 5 has daily missions from launch (daily set 21-26's first run, calendar_history.json);
# 6 shows each event run's own banner (event_banners.json); 7 opens rebuilt notices from home
# banners whose notice was lost; 8 gives each earlier event run its own copies of its quests
# (run_quest_copies), whose list of drops is that run's; 9 has daily quests from launch (chapters
# 1-6 and 8 and their weekday schedules were dated from 2020 until 13 October 2021, calendar_history.json).
# 10 follows monthly Mama Medal terms. 15 builds the next loop of a calendar on Japanese master data on
# Japan's own timeline (JAPAN): the loop in use keeps the timeline it started with.
DATA_VERSION = 17  # Rebuild saved loops with the continuous JP daily schedule.


def view_version_file():
    """Return the path of the view version marker file."""
    return config.RELEASE_DIR / "calendar-view.version"


def view_version(state):
    """The copy's version: the build's, and first loop or later (story chapters)."""
    tail = "" if timeline_of(state) is GLOBAL else f":{timeline_of(state).name}"
    return f"{VIEW_VERSION}:{min(state.get('loop', 1), 2)}{tail}"


def build_view(state):
    """Build the original-dates view game data file and record its version."""
    pending = view_file().with_suffix(".tmp")
    build_master(origin_file(), pending, 0, view=True, open_chapters=open_chapters(state), timeline=timeline_of(state))
    import android_challenges as challenges  # noqa: PLC0415 - deferred challenge layer until game data is finalized

    challenges.finish(pending)  # Mods › Challenges, before the game can load it
    pending.replace(view_file())
    view_version_file().write_text(view_version(state))


def view_outdated(state):
    """Whether the view file or its version marker is missing or stale."""
    version = view_version_file()
    return not view_file().exists() or not version.exists() or version.read_text().strip() != view_version(state)


def refresh_view(state):
    """Rebuilds the game's copy for "Show original dates" when it is on and the copy is missing or older."""
    if state.get("originalDates") and view_outdated(state):
        build_view(state)


def set_original_dates(state, on):
    """Turns "Show original dates" on or off, building the game's copy when needed."""
    if on and view_outdated(state):
        build_view(state)
    before = shown_clock(state)
    state["originalDates"] = bool(on)
    clock_moved(before, shown_clock(state))


def old_next_file():
    """Return the legacy path of the next loop's game data file."""
    return patcher.folder() / "calendar-next.bin.e"


def move_next(state):
    """Moves a calendar started before 1.1.3 to the next loop's new place."""
    if not state.get("next") or state["next"] == NEXT_NAME:
        return
    if old_next_file().exists():
        if next_file().exists():
            old_next_file().unlink()
        else:
            old_next_file().replace(next_file())
    state["next"] = NEXT_NAME
    write_state(state)


def label(state):
    """The content the patcher page names, in the chosen language."""
    return t("pods.patcher.label_calendar", loop=state["loop"])


def activate_loop(state):
    """Build and activate the game data for the loop described by state."""
    candidate = patcher.folder() / "candidate.bin.e"
    try:
        timeline = timeline_of(state)
        build_master(origin_file(), candidate, state["loopStart"] - timeline.launch, open_chapters=open_chapters(state), timeline=timeline)
        patcher.activate(candidate, patcher.calendar_id(state["loop"]))
    finally:
        candidate.unlink(missing_ok=True)


def prepare_next(state):
    """Build the next loop's game data ahead, so the server can start it on its own.

    The next loop replays the master data's region (region_timeline): a Japanese calendar started before
    Japan's timeline was added moves to Japan's timeline there, recorded as nextLaunch and nextWeeks for
    the server (gametime.StartNextLoop).
    """
    pending = next_file().with_suffix(".tmp")
    timeline = region_timeline()
    build_master(origin_file(), pending, loop_end(state) - timeline.launch, timeline=timeline)
    import android_challenges as challenges  # noqa: PLC0415 - deferred challenge layer until game data is finalized

    challenges.finish(pending)  # Mods › Challenges, before the server can load it by itself
    pending.replace(next_file())
    state["next"] = NEXT_NAME
    state["nextLoop"] = state["loop"] + 1
    if timeline is timeline_of(state):
        state.pop("nextLaunch", None)
        state.pop("nextWeeks", None)
    else:
        state["nextLaunch"], state["nextWeeks"] = timeline.launch, timeline.weeks


def roll_over(state, real=None):
    """Starts the next loop if this one has ended. Returns True when it did."""
    if game_now(state, real) < loop_end(state):
        return False
    before = shown_clock(state, real)
    timeline = region_timeline()
    while game_now(state, real) >= loop_end(state):
        state["loop"] += 1
        state["loopStart"] = loop_end(state)
        set_timeline(state, timeline)
    state.pop("nextLaunch", None)
    state.pop("nextWeeks", None)
    open_at_first_summons(state, real)
    activate_loop(state)
    state.pop("next", None)
    prepare_next(state)
    write_state(state)
    clock_moved(before, shown_clock(state, real))  # with original dates, back to launch
    return True


def open_at_first_summons(state, real=None):
    """Moves a clock before the loop's first summons on in whole days until they are open (server: OpenAtFirstSummons). Returns True when it did."""
    behind = state["loopStart"] + timeline_of(state).first_summons - game_now(state, real)
    if behind <= 0:
        return False
    state["jumpMillis"] = state.get("jumpMillis", 0) + -(-behind // DAY) * DAY
    return True


def new_state(real, timeline=None):
    """Create a fresh calendar state for real time on the given or detected timeline."""
    timeline = timeline or region_timeline()
    start = timeline.launch + (real - timeline.launch) // WEEK * WEEK
    state = {
        "version": 1,
        "loop": 1,
        "loopStart": start,
        "jumpMillis": 0,
        "speed": 1,
        "speedSince": start_of_day(real),
        "dataVersion": DATA_VERSION,
    }
    set_timeline(state, timeline)
    open_at_first_summons(state, real)
    return state


def start_preview(real=None):
    """Return day labels showing when a new loop would start, end, and map to original dates."""
    real = now_ms() if real is None else real
    state = new_state(real)
    now = game_now(state, real)
    return {"day": day_label(now), "original": day_label(original(state, now)), "ends": day_label(loop_end(state))}


def turn_on(real=None):
    """Start the calendar, activate its first loop, and prepare the next loop."""
    real = now_ms() if real is None else real
    state = new_state(real)
    activate_loop(state)
    prepare_next(state)
    write_state(state)
    return state


def turn_off():
    """Turn off the calendar, remove its files, and reset day markers if needed."""
    before = shown_clock(read_state())
    state_path().unlink(missing_ok=True)
    next_file().unlink(missing_ok=True)
    view_file().unlink(missing_ok=True)
    view_version_file().unlink(missing_ok=True)
    old_next_file().unlink(missing_ok=True)
    clock_moved(before, now_ms())


def set_speed(state, speed, real=None):
    """Set the calendar speed, preserving weeks already added at the old speed."""
    if speed not in SPEEDS:
        raise ValueError(t("pods.calendar.unknown_speed"))
    real = now_ms() if real is None else real
    # Keep the weeks the old speed has already added.
    state["jumpMillis"] = state.get("jumpMillis", 0) + auto_weeks(state, real) * WEEK
    state["speed"] = float(speed) if "." in speed else int(speed)
    state["speedSince"] = start_of_day(real)


def jump(state, target, real=None):
    """Moves the clock forward to target in whole days, so the daily reset stays at the same hour."""
    now = game_now(state, real)
    if target <= now:
        raise ValueError(t("pods.calendar.only_forward"))
    if target >= loop_end(state):
        raise ValueError(t("pods.calendar.week_in_loop"))
    state["jumpMillis"] = state.get("jumpMillis", 0) + -(-(target - now) // DAY) * DAY


# --- What is open ------------------------------------------------------------


def table(name):
    """Read a master data table by name."""
    return runtime.read_json(config.MASTERDATA_DIR / f"EntityM{name}Table.json", []) or []


def names(kind):
    """Read the name index for a catalogue kind."""
    data = runtime.read_json(config.NAMES_DIR / f"{kind}.json", {}) or {}
    return _name_index(data)


def _name_index(data):
    return {
        r["id"]: r["name"] for r in data.get("records", []) if isinstance(r, dict) and r.get("name_found") and isinstance(r.get("id"), int)
    }


class Entry(NamedTuple):
    """Dated content: its kind and name, when it is open, and its Archive link and banner art.

    ref is the Archive page it links to (or ""); art is its banner art's bundle path (or "").
    """

    kind: str
    name: str | None
    start: int
    end: int
    ref: str = ""
    art: str = ""


def summon_art(asset):
    """Return the bundle path for a summon's banner art, or an empty string."""
    return f"ui/gacha/en/{asset}/mom_banner.assetbundle" if asset else ""


_SCHEDULE_TABLES = (
    "EventQuestChapter",
    "GachaMedal",
    "MomBanner",
    "ShopItem",
    "ShopItemCell",
    "ShopItemCellGroup",
    "Shop",
    "PvpSeason",
    "MissionPass",
    "BigHuntSchedule",
    "EnhanceCampaign",
    "QuestCampaign",
    "ConsumableItemTerm",
    "CatalogTerm",
    "EventQuestLink",
)
_SCHEDULE_NAMES = ("event_quests", "gacha_banners", "consumables", "shops")


def entries():
    """Dated content the Schedule page lists (Entry)."""
    state = peek_state()
    jp_calendar = timeline_of(state) is JAPAN
    offset = state["loopStart"] - launch_of(state) if state else 0
    tables = tuple(config.MASTERDATA_DIR / f"EntityM{name}Table.json" for name in _SCHEDULE_TABLES)
    labels = tuple(config.NAMES_DIR / f"{name}.json" for name in _SCHEDULE_NAMES)
    versions = tuple(pod_file_cache.version(path) for path in tables + labels)
    if None not in versions:
        try:
            return list(_schedule_entries(tables, labels, versions, bunker_text.revision(), offset, jp_calendar))
        except (OSError, ValueError):
            pass
    # The catalog may still be installing. Keep the original partial view and
    # retry unavailable files the next time the menu is opened.
    return _build_entries(table, names, offset, jp_calendar)


@lru_cache(maxsize=2)
def _schedule_entries(table_paths, name_paths, versions, text_revision, offset=0, jp_calendar=False):
    tables = {name: json.loads(path.read_text()) or [] for name, path in zip(_SCHEDULE_TABLES, table_paths, strict=False)}
    labels = {name: _name_index(json.loads(path.read_text()) or {}) for name, path in zip(_SCHEDULE_NAMES, name_paths, strict=False)}
    return tuple(_build_entries(tables.__getitem__, labels.__getitem__, offset, jp_calendar))


def _banner_entries(table, names, offset=0, jp_calendar=False):
    found = []
    from archive.regions import EVENT_TITLE_FALLBACKS  # noqa: PLC0415

    event_names = names("event_quests")
    # The loop's game data already holds every run the history restored, each
    # as its own row with its dates moved into the loop (restore_history,
    # build_master); the history's original dates are not this loop's.
    for row in table("EventQuestChapter"):
        # A rerun's copy (chapter + n * COPY_STEP) is the same event in the Archive.
        banner = row.get("BannerAssetId", 0)
        chapter = row["EventQuestChapterId"] % COPY_STEP
        # Text 993 belongs to Golden Week. Lookup by ID alone resolves
        # JP chapter 400015 to the unrelated crossover with text key 400015.
        text_id = row.get("NameEventQuestTextId") or chapter
        title = EVENT_TITLE_FALLBACKS.get(text_id) or event_names.get(chapter)
        found.append(
            Entry(
                "event",
                title,
                row["StartDatetime"],
                row["EndDatetime"],
                f"/schedule/event/{chapter}",
                f"ui/quest/en/banner/event_banner_{banner:03d}.assetbundle" if banner else "",
            )
        )
    event_count = len(found)
    banner_names = names("gacha_banners")
    # The summons the server offers (server/internal/masterdata/gacha.go):
    # those with a medal, summons sharing a known medal, and the special
    # free, paid-only and guaranteed summons.
    medals = {row["ShopTransitionGachaId"]: row for row in table("GachaMedal")}
    japanese = _japanese_master(table)
    regional = JAPANESE_HOME_SUMMONS if japanese else GLOBAL_HOME_SUMMONS
    offered = set(medals) | SHARED_MEDAL | SPECIAL_SUMMONS | japanese_launch_summons(table, offset)
    parked = set()
    banners = table("MomBanner")
    for row in banners:
        gacha = row["DestinationDomainId"]
        if row["DestinationDomainType"] == 1 and gacha in PARKED_RERUNS and gacha in medals and gacha not in parked:
            # Only placeholder rows: the dates come from the medal (see parkedReruns).
            parked.add(gacha)
            convert = medals[gacha]["AutoConvertDatetime"]
            found.append(
                Entry(
                    "summon",
                    banner_names.get(row["MomBannerId"]) or ART_TITLES.get(row["BannerAssetName"]),
                    convert - PARKED_RERUNS[gacha],
                    convert - 2 * DAY,
                    f"/schedule/summon/{gacha}",
                    summon_art(row["BannerAssetName"]),
                )
            )
    for row in banners:
        gacha = row["DestinationDomainId"]
        if row["DestinationDomainType"] != 1 or gacha in PARKED_RERUNS:
            continue
        asset = row["BannerAssetName"]
        dated_jp = (
            jp_calendar
            and japanese
            and asset
            and JP_CALENDAR_SUMMONS.get(gacha) == asset
            and JAPAN.launch <= row["StartDatetime"] - offset < row["EndDatetime"] - offset < FOREVER
        )
        end = row["EndDatetime"]
        if dated_jp and gacha == 534 and row["StartDatetime"] - offset == 1690815600000:
            end = JP_GALA_END + offset
        if dated_jp or gacha in offered or (asset and regional.get(gacha) == asset):
            title = banner_names.get(row["MomBannerId"]) or FIXED_TITLES.get(asset) or ART_TITLES.get(asset)
            found.append(Entry("summon", title, row["StartDatetime"], end, f"/schedule/summon/{gacha}", summon_art(asset)))
    # Summons with a medal but no banner row (server: bannerlessSummons).
    with_banner = {row["DestinationDomainId"] for row in banners if row["DestinationDomainType"] == 1}
    opens = shop_opens_by_price(table)
    item_names = names("consumables")
    weekly = calendar_runs.JP_WEEKS if jp_calendar and japanese else {}
    for gacha, medal in medals.items():
        start = opens.get(medal["ConsumableItemId"])
        end = medal["AutoConvertDatetime"] - 2 * DAY
        if gacha in with_banner or (gacha in BANNERLESS_SKIPPED and gacha not in weekly) or start is None or not 0 < start < end:
            continue
        shard = item_names.get(medal["ConsumableItemId"], "")
        label = shard[shard.find("(") + 1 : shard.rfind(")")] if "(" in shard else ""
        if label and "summons" not in label.lower():
            label = t("pods.calendar.shard_summons", name=label)
        asset = weekly.get(gacha, f"step_up_{gacha}" if gacha >= 500000 else f"limited_{gacha}")
        found.append(Entry("summon", label or None, start, end, f"/schedule/summon/{gacha}", summon_art(asset)))

    # A partial installation or an older JP save still playing Global's
    # timeline can use its own tables, without borrowing another region's ads.
    region = calendar_runs.region(banners)
    if not region or (region == "jp") != jp_calendar or japanese != jp_calendar:
        return found
    native, labels = {}, {}
    for entry in found[event_count:]:
        if not entry.start < entry.end < NEVER:
            continue
        ident = int(entry.ref.rsplit("/", 1)[1])
        asset = entry.art.split("/")[-2] if entry.art else ""
        native[ident] = asset, entry.start, entry.end
        labels[ident] = entry.name
    runs = calendar_runs.schedule(native, banners, jp_calendar, offset, medals)
    titles = calendar_runs.rules()["titles"]
    found = found[:event_count]
    for ident, (asset, start, end) in runs.items():
        title = (
            calendar_runs.RERUN_TITLES.get(ident)
            or FIXED_TITLES.get(asset)
            or labels.get(ident)
            or ART_TITLES.get(asset)
            or titles.get(asset)
            or t("pods.patcher.summon_numbered", n=ident)
        )
        found.append(Entry("summon", title, start, end, f"/schedule/summon/{ident}", summon_art(asset)))
    return found


def _japanese_master(table):
    link = next((r for r in table("EventQuestLink") if r["EventQuestLinkId"] == 7), {})
    return (link.get("DestinationDomainId"), link.get("PossessionId")) == (10001, 11)


def japanese_launch_summons(table, offset=0):
    """Japan's limited summons from before medals (server: bunker_japanese_launch.go): a banner with a catalog term starting with it.

    offset: how far the banners' dates are moved (catalog terms never are).
    """
    if not _japanese_master(table):
        return set()
    starts = {r["StartDatetime"] for r in table("CatalogTerm") if r["CatalogTermId"] != 1}
    return {
        r["DestinationDomainId"]
        for r in table("MomBanner")
        if r["DestinationDomainType"] == 1
        and r["BannerAssetName"].startswith("limited_")
        and r["StartDatetime"] - offset in starts
        and r["StartDatetime"] < r["EndDatetime"]
    }


def _build_entries(table, names, offset=0, jp_calendar=False):
    found = _banner_entries(table, names, offset, jp_calendar)
    shop_names = names("shops")
    for row in table("Shop"):
        if row["ShopGroupType"] == 4:
            found.append(
                Entry("shop", shop_names.get(row["ShopId"]), row["StartDatetime"], row["EndDatetime"], f"/schedule/shop/{row['ShopId']}")
            )
    for row in table("PvpSeason"):
        if not row.get("IsInvalid"):
            found.append(
                Entry(
                    "arena",
                    t("pods.calendar.arena_season", n=f"{row['PvpSeasonId'] % 1000:03d}"),
                    row["SeasonStartDatetime"],
                    row["SeasonEndDatetime"],
                    "/schedule?tab=other&group=arena",
                )
            )
    for index, row in enumerate(sorted(table("MissionPass"), key=lambda r: r["StartDatetime"]), 1):
        found.append(
            Entry(
                "pass", t("pods.calendar.mission_pass", n=index), row["StartDatetime"], row["EndDatetime"], "/schedule?tab=other&group=pass"
            )
        )
    for row in table("BigHuntSchedule"):
        found.append(
            Entry(
                "hunt",
                t("pods.calendar.subjugation", n=row["BigHuntScheduleId"]),
                row["ChallengeStartDatetime"],
                row["ChallengeEndDatetime"],
                "/schedule?tab=other&group=hunt",
            )
        )
    for row in table("EnhanceCampaign") + table("QuestCampaign"):
        found.append(Entry("campaign", "", row["StartDatetime"], row["EndDatetime"], "/schedule?tab=other&group=campaigns"))
    for row in table("ConsumableItemTerm"):
        found.append(Entry("expiry", "", row["StartDatetime"], row["EndDatetime"]))
    # Content that never ends after release is part of the game, not the calendar.
    return [e for e in found if e[2] < NEVER and e[3] < NEVER and e[2] < e[3]]


@lru_cache(maxsize=1)
def _original_banners(origin, versions, text_revision):
    """Read the dated runs before a loop starts.

    The installed tables may have been changed by a preset or by a player's individual choices. Restore
    only the banner inputs, without creating a loop or writing files.
    """
    from patcher import patch_masterdata as pm  # noqa: PLC0415 - deferred optional patcher dependency
    from tools import dump_masterdata  # noqa: PLC0415 - deferred optional tools dependency

    toc, blob = read_master(origin)
    schemas = dump_masterdata.load_schemas()
    data = JAPAN if is_japanese(toc, blob, schemas) else GLOBAL
    tables = {
        "EventQuestChapter": "m_event_quest_chapter",
        "GachaMedal": "m_gacha_medal",
        "MomBanner": "m_mom_banner",
        "Shop": "m_shop",
        "ShopItem": "m_shop_item",
        "ShopItemCell": "m_shop_item_cell",
        "ShopItemCellGroup": "m_shop_item_cell_group",
        "CatalogTerm": "m_catalog_term",
        "EventQuestLink": "m_event_quest_link",
    }
    changed = {}
    for name, raw_spec in history(data.history).items():
        if name in tables.values() and name in toc:
            spec = history_spec(name, raw_spec, data)
            copies = {} if name in COPIED else None
            pm.apply_to_table(
                toc,
                blob,
                changed,
                name,
                lambda b, spec=spec, copies=copies, name=name: restore_runs(b, spec, copies, table_name=name),
            )
    apply_event_banners(toc, blob, changed, schemas, data)
    shift_dates(toc, blob, changed, schemas, 0, tables.values())

    def rows(key):
        table_name = tables[key]
        return table_rows(toc, blob, changed, schemas, table_name) if table_name in toc else []

    return tuple(e for e in _banner_entries(rows, names, jp_calendar=data is JAPAN) if e.start < e.end < NEVER)


def original_banners():
    """Return banner entries for the original game data before any loop shift."""
    origin = origin_file()
    files = [origin, HISTORY, EVENT_BANNERS, JAPAN.history, *(config.NAMES_DIR / f"{name}.json" for name in _SCHEDULE_NAMES)]
    return _original_banners(origin, tuple(map(pod_file_cache.version, files)), bunker_text.revision())


def shop_opens_by_price(table=table):
    """When the first shop selling for each item opens (server: shopOpensByPrice)."""
    price = {r["ShopItemId"]: r["PriceId"] for r in table("ShopItem")}
    cell = {r["ShopItemCellId"]: r["ShopItemId"] for r in table("ShopItemCell")}
    groups = {}
    for r in table("ShopItemCellGroup"):
        groups.setdefault(r["ShopItemCellGroupId"], set()).add(price.get(cell.get(r["ShopItemCellId"])))
    out = {}
    for shop in table("Shop"):
        for item in groups.get(shop["ShopItemCellGroupId"], ()):
            if item is not None and (item not in out or shop["StartDatetime"] < out[item]):
                out[item] = shop["StartDatetime"]
    return out


# Day and month names: catalogue keys (common.weekday_short.*, common.month_short.*), translated as a page is drawn.
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _date_parts(ms):
    """The day's weekday name, day, month name and year."""
    d = datetime.fromtimestamp(ms / 1000, UTC)
    weekday, month = "common.weekday_short." + WEEKDAYS[d.weekday()], "common.month_short." + MONTHS[d.month - 1]
    return t(weekday), d.day, t(month), d.year


def day_label(ms):
    """Format the day label ("Wed 28 Jul 2021")."""
    weekday, day, month, year = _date_parts(ms)
    return t("pods.calendar.day_label", weekday=weekday, day=day, month=month, year=year)


def short_label(ms):
    """Format the short day label ("Wed 28 Jul")."""
    weekday, day, month, _ = _date_parts(ms)
    return t("pods.calendar.day_label_short", weekday=weekday, day=day, month=month)


def open_at(items, at):
    """Return the items open at the given timestamp."""
    return [e for e in items if e[2] <= at < e[3]]


def others(kind, n):
    """Format a count of unnamed content of a kind, such as "3 other events"."""
    if kind == "event":
        return t_count("pods.calendar.other_events", n)
    if kind == "summon":
        return t_count("pods.calendar.other_summons", n)
    return t_count("pods.calendar.other_shops", n)


def summary(items, at):
    """Open content by kind, soonest to close first; unnamed entries are counted in one line."""
    groups, unnamed = {}, {}
    for kind, name, _start, end, *_ in sorted(open_at(items, at), key=lambda e: e[3]):
        if name or kind in ("campaign", "expiry"):
            groups.setdefault(kind, []).append({"name": name, "until": short_label(end - 1)})
        else:
            unnamed[kind] = unnamed.get(kind, 0) + 1
    for kind, count in unnamed.items():
        groups.setdefault(kind, []).append({"name": others(kind, count), "until": ""})
    return groups


# The Schedule page's timeline: from a week back to three months ahead (or
# the loop's end), and what ends within a week. Times are in the dates the
# game shows; the page draws them in the phone's local time.
TIMELINE_KINDS = ("summon", "event", "shop", "arena")


def kind_names():
    """Each timeline row's name, and the name of an entry of its kind with none of its own."""
    return {
        "summon": (t("pods.calendar.kind_summons"), t("pods.calendar.unnamed_summon")),
        "event": (t("pods.calendar.kind_events"), t("pods.calendar.unnamed_event")),
        "shop": (t("pods.calendar.kind_shops"), t("pods.calendar.unnamed_shop")),
        "arena": (t("pods.calendar.kind_arena"), t("pods.calendar.unnamed_arena")),
    }


TIMELINE_BEFORE, TIMELINE_AFTER, ENDING_SOON = 7 * DAY, 92 * DAY, 7 * DAY


def timeline(state, items, now, available=None):
    """Rows of the summons, events, shops and Arena seasons in the window, and those ending soon."""
    start, end = now - TIMELINE_BEFORE, min(now + TIMELINE_AFTER, loop_end(state))
    shift = state["loopStart"] - launch_of(state) if state.get("originalDates") else 0
    labels = kind_names()

    def item(e):
        # Ends after the loop are the game data's placeholders for content that stays: no end.
        return {
            "kind": e.kind,
            "name": e.name or labels[e.kind][1],
            "start": e.start - shift,
            "end": e.end - shift if e.end <= loop_end(state) else None,
            "ref": e.ref,
            "art": "/patcher/calendar/art?path=" + quote(e.art, safe="/") if e.art and (available is None or available(e.art)) else "",
        }

    shown = sorted((e for e in items if e.kind in labels and e.start < end and e.end > start), key=lambda e: (e.start, e.end))
    soon = sorted((e for e in shown if e.start <= now < e.end <= now + ENDING_SOON), key=lambda e: e.end)
    return {
        "now": now - shift,
        "from": start - shift,
        "to": end - shift,
        "soon": [item(e) for e in soon],
        "rows": [{"kind": kind, "label": labels[kind][0], "items": [item(e) for e in shown if e.kind == kind]} for kind in TIMELINE_KINDS],
    }


def timeline_file():
    """Return the path of the timeline UI state file."""
    return config.DATA_DIR / "timeline.json"


def timeline_hidden():
    """The timeline rows the player hid. Kept here, not in the page: iOS keeps no page storage between sessions."""
    data = runtime.read_json(timeline_file(), {})
    hidden = data.get("hidden", []) if isinstance(data, dict) else []
    return [k for k in hidden if k in TIMELINE_KINDS] if isinstance(hidden, list) else []


def set_timeline_hidden(kinds):
    """Save which timeline kinds the player hid."""
    runtime.write_json(timeline_file(), {"hidden": [k for k in kinds if k in TIMELINE_KINDS]})


class UpdateDay(NamedTuple):
    at: int
    day: str
    week: int
    name: str
    more: int
    all: str


def updates(state, items, after):
    """Days in the rest of the loop when new events or summons open, named by their first event."""
    return [row._asdict() for row in _upcoming_days(state, items, after)]


def _upcoming_days(state, items, after):
    end = loop_end(state)
    starts = tuple((e[0], e[1], e[2]) for e in items if e[0] in ("event", "summon") and after < e[2] < end)
    return _update_days(starts, state["loopStart"], bunker_text.revision())


@lru_cache(maxsize=4)
def _update_days(starts, loop_start, text_revision):
    state = {"loopStart": loop_start}
    days = {}
    for _kind, name, start in sorted(starts, key=lambda e: (e[2], e[0] != "event")):
        day = days.setdefault(start_of_day(start), {"at": start, "names": [], "count": 0})
        day["count"] += 1
        if name:
            day["names"].append(name)
    return tuple(
        UpdateDay(
            v["at"],
            day_label(v["at"]),
            week_of(state, v["at"]),
            (v["names"] or [t("pods.calendar.new_content")])[0],
            v["count"] - 1,
            " ".join(v["names"]),
        )
        for _, v in sorted(days.items())
    )


# What a jump skips, by kind, in the order the Jump to page lists them.
MISSED_KINDS = ("event", "summon", "shop", "arena", "pass")


def missed_text(missed):
    """Preview's missed counts as text: "10 events, 1 Arena season"."""

    def words(kind, n):
        if kind == "event":
            return t_count("pods.calendar.missed_events", n)
        if kind == "summon":
            return t_count("pods.calendar.missed_summons", n)
        if kind == "shop":
            return t_count("pods.calendar.missed_shops", n)
        if kind == "arena":
            return t_count("pods.calendar.missed_arena", n)
        return t_count("pods.calendar.missed_passes", n)

    return t("pods.calendar.list_separator").join(words(kind, missed[kind]) for kind in MISSED_KINDS if missed.get(kind))


def preview(state, items, now, target):
    """What a jump from now to target opens, still pays out, and skips."""
    arrive = now + -(-(target - now) // DAY) * DAY
    paid, missed = [], {}
    for kind, name, start, end, *_ in items:
        if not now < end <= arrive:
            continue
        if start <= now and kind in ("arena", "pass"):
            paid.append(name)
        elif start > now and kind in ("event", "summon", "shop", "arena", "pass"):
            missed[kind] = missed.get(kind, 0) + 1
    return {
        "arrive": arrive,
        "day": day_label(arrive),
        "original": day_label(original(state, arrive)),
        "week": week_of(state, arrive),
        "days": (arrive - now) // DAY,
        "open": summary(items, arrive),
        "paid": paid,
        "missed": missed,
        "missedText": missed_text(missed),
    }


# --- Pages -------------------------------------------------------------------


def redirect(path="/patcher", **kwargs):
    """Redirect to path with query parameters and HTTP 303."""
    return RedirectResponse(path + ("?" + urlencode(kwargs) if kwargs else ""), status_code=303)


def available_banners():
    """Do not request art for historical runs whose images are absent from this edition."""
    from android_archive import revision_root  # noqa: PLC0415 - deferred Archive host import until needed
    from archive.regions import art_variants  # noqa: PLC0415 - deferred Archive helper import until needed

    root = revision_root(config.ASSETS_DIR.parent) / "assetbundle"

    @lru_cache(maxsize=256)
    def available(path):
        return any((root / name).is_file() for name in art_variants(*banner_paths(path))) or bool(campaign_thumb(path))

    return available


def banner_paths(path):
    """Return candidate bundle paths for a timeline banner path."""
    event = re.fullmatch(r"ui/quest/en/banner/event_banner_(\d{1,8})\.assetbundle", path)
    if event:
        from archive.regions import event_bundles  # noqa: PLC0415

        if int(event[1]) == 900:
            # Garden of Benediction (#512). Use its later Record poster
            # for the chart thumbnail if the launch poster is absent.
            return event_bundles(900) + event_bundles(512)
        return event_bundles(int(event[1]))
    if path.startswith("ui/gacha/en/") and path.endswith("/mom_banner.assetbundle"):
        return path, path.removesuffix("mom_banner.assetbundle") + "banner.assetbundle"
    return (path,)


def context(state):
    """Return the calendar page context for the given state."""
    now = game_now(state)
    items = entries()
    shown = original(state, now) if state.get("originalDates") else now
    return {
        "state": state,
        "loop": state["loop"],
        "week": week_of(state, now),
        "weeks": loop_weeks(state),
        "progress": round(100 * (now - state["loopStart"]) / (loop_weeks(state) * WEEK), 1),
        "today": day_label(shown),
        "originalDates": bool(state.get("originalDates")),
        "original": day_label(original(state, now)),
        "ends": day_label(loop_end(state)),
        "speed": str(state.get("speed", 1)),
        "speeds": SPEEDS,
        "now": now,
        "timeline": dict(timeline(state, items, now, available_banners()), hidden=timeline_hidden()),
    }


@router.post("/patcher/calendar/on")
def calendar_on():
    """Turn the calendar on and redirect with the result."""
    try:
        turn_on()
        return redirect(message=t("pods.calendar.on", next=runtime.next_step()))
    except Exception as exc:
        return redirect(error=str(exc))


@router.post("/patcher/calendar/off")
def calendar_off():
    """Turn the calendar off and redirect with confirmation."""
    turn_off()
    return redirect(message=t("pods.calendar.off", next=runtime.next_step()))


@router.post("/patcher/calendar/speed")
def calendar_speed(speed: str = Form(...)):
    """Set the calendar speed from the submitted form and redirect."""
    state = read_state()
    if not state:
        return redirect(error=t("pods.calendar.off_already"))
    try:
        set_speed(state, speed)
        write_state(state)
        return redirect(message=t("pods.calendar.speed_saved", next=runtime.next_step()))
    except Exception as exc:
        return redirect(error=str(exc))


# Banner art for the timeline, decoded from the game files with the same
# decoder the Archive uses, into Pod Programs' own folder: the Archive runs in
# another process and clears its older images.
_art = {}


def _notice_thumbs(stream):
    """Read only the JP campaign thumbnails from the installed notice pack.

    Their Unity bundles are made on demand for open summons. The picker also
    needs them while closed. Keep the small WebPs, never the APK handle.
    """
    images = {}
    try:
        with zipfile.ZipFile(stream) as pack:
            # Android uses the notices inside the APK. An updated pack is a standalone zip.
            prefix = "assets/notices/" if "assets/notices/notices.json" in pack.NameToInfo else ""
            index = pack.getinfo(prefix + "notices.json")
            if index.file_size > 32 * 1024 * 1024:
                return {}
            with pack.open(index) as source:
                offers = json.load(source).get("jpOnly") or []
            for offer in offers:
                key, thumb = offer.get("asset"), offer.get("thumb")
                if not isinstance(key, str) or not isinstance(thumb, str) or not re.fullmatch("[0-9a-f]{64}", thumb):
                    continue
                name = prefix + "img/" + thumb + ".webp"
                if name in pack.NameToInfo and pack.getinfo(name).file_size <= 256 * 1024:
                    data = pack.read(name)
                    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                        images[key] = data
    except (KeyError, ValueError, AttributeError, TypeError, zipfile.BadZipFile):
        pass
    return images


def campaign_thumb(path):
    """A bundled thumbnail path or matching notice WebP for an absent regional asset."""
    event = re.fullmatch(r"ui/quest/en/banner/event_banner_(\d{3,8})[.]assetbundle", path)
    if event:
        from archive.regions import event_campaign  # noqa: PLC0415

        return event_campaign(int(event[1]))
    match = re.fullmatch(r"ui/gacha/en/((?:limited|step_up)_[0-9]{1,8})/(?:mom_)?banner[.]assetbundle", path)
    if not match:
        return None
    file = Path(__file__).with_name("campaign_art") / (match[1] + ".png")
    if file.is_file():
        return file
    directory = config.ASSETS_DIR.parent / "notices"
    pack = directory / "notices.zip"
    if not pack.is_file():
        try:
            lines = (directory / "source.txt").read_text("utf-8").splitlines()
        except (OSError, UnicodeError):
            return None
        if not lines or lines[1:] not in ([], ["assets/notices/"]):
            return None
        pack = Path(lines[0])
    return (pod_file_cache.read(pack, _notice_thumbs) or {}).get(match[1])


def art_file(path):
    """The banner image path or notice WebP bytes, raising FileNotFoundError if absent."""
    from android_archive import revision_root  # noqa: PLC0415
    from archive.media import Textures  # noqa: PLC0415

    if not runtime.TEXTURE:
        thumb = campaign_thumb(path)
        if thumb:
            return thumb
        raise FileNotFoundError(path)
    key = (str(config.ASSETS_DIR), str(config.DATA_DIR), runtime.TEXTURE)
    if key not in _art:
        _art.clear()
        _art[key] = Textures(revision_root(config.ASSETS_DIR.parent) / "assetbundle", config.DATA_DIR / "art", runtime.TEXTURE)
    from archive.regions import art_variants  # noqa: PLC0415 - deferred Archive helper import until needed

    for candidate in art_variants(*banner_paths(path)):
        try:
            return _art[key].png(candidate, "thumb")
        except FileNotFoundError:
            continue
        except ValueError:
            continue  # A damaged regional bundle can still have a usable alternative.
    thumb = campaign_thumb(path)
    if thumb:
        return thumb
    raise FileNotFoundError(path)


@router.get("/patcher/calendar/launch")
def launch_week():
    """Preview the original launch week without touching the current game."""
    import bunker_content  # noqa: PLC0415 - deferred content page import until rendering

    try:
        origin_file()
    except ValueError as exc:
        return {"error": str(exc)}
    return bunker_content.launch_banners(original_banners())


@router.get("/patcher/calendar/art")
def calendar_art(path: str):
    """Serve the banner art image for a bundle path."""
    try:
        image = art_file(path)
        headers = {"Cache-Control": "private, max-age=86400"}
        if isinstance(image, bytes):
            return Response(image, media_type="image/webp", headers=headers)
        return FileResponse(image, media_type="image/jpeg" if image.suffix == ".jpg" else "image/png", headers=headers)
    except FileNotFoundError as exc:
        raise HTTPException(404) from exc


@router.post("/patcher/calendar/timeline")
def calendar_timeline(hidden: str = Form("")):
    """Save the hidden timeline kinds and return no content."""
    set_timeline_hidden([k for k in hidden.split(",") if k])
    return Response(status_code=204)


@router.post("/patcher/calendar/view")
def calendar_view(on: str = Form("")):
    """Toggle original dates from the submitted form and redirect."""
    state = read_state()
    if not state:
        return redirect(error=t("pods.calendar.off_already"))
    try:
        set_original_dates(state, on == "1")
        write_state(state)
        return redirect(message=t("pods.runtime.saved", next=runtime.next_step()))
    except Exception as exc:
        return redirect(error=str(exc))


@router.post("/patcher/calendar/jump")
def calendar_jump(target: int = Form(...)):
    """Jump the calendar clock to the submitted target and redirect."""
    state = read_state()
    if not state:
        return redirect(error=t("pods.calendar.off_already"))
    try:
        jump(state, target)
        write_state(state)
        week = week_of(state, game_now(state))
        return redirect(message=t("pods.calendar.moved", week=week, next=runtime.next_step()))
    except Exception as exc:
        return redirect(error=str(exc))


@router.post("/patcher/calendar/next-day")
def calendar_next_day():
    """Move the clock one whole day on and start a new day, as Start a new day does.

    The daily reset uses day-start.json, so the game opens on the next day. This closes the game
    (android_runtime.CLOSES).
    """
    state = read_state()
    if not state:
        return redirect(error=t("pods.calendar.off_already"))
    try:
        jump(state, game_now(state) + DAY)
    except ValueError as exc:
        return redirect(error=str(exc))
    write_state(state)
    patcher.start_new_day()
    today = day_label(game_now(state))
    return redirect(message=t("pods.calendar.next_day_done", day=today, next=runtime.next_step()))


@router.get("/patcher/calendar/next")
def calendar_next(request: Request, by: str = "update"):
    """Render the next-update or next-week preview page."""
    state = read_state()
    if not state:
        return redirect(error=t("pods.calendar.off_already"))
    now = game_now(state)
    items = entries()
    if by == "week":
        target = now + WEEK
        title = t("pods.calendar.next_week")
    else:
        upcoming = _upcoming_days(state, items, now)
        if not upcoming:
            return redirect(error=t("pods.calendar.no_more_updates"))
        target, title = upcoming[0].at, t("pods.calendar.next_update")
    if target >= loop_end(state):
        return redirect(error=t("pods.calendar.past_loop_end"))
    view = preview(state, items, now, target)

    def listed(moments):
        found = [e for e, at in moments if e[0] in ("event", "summon", "shop") and now < at <= view["arrive"]]
        return {"names": [e[1] for e in found if e[1]], "more": sum(1 for e in found if not e[1])}

    opens = listed((e, e[2]) for e in items)
    closes = listed((e, e[3]) for e in items)
    from bunker_content import preview_page  # noqa: PLC0415 - deferred content page import until rendering

    return templates.TemplateResponse(
        request,
        "calendar_next.html",
        {
            "active": "patcher",
            "title": title,
            "target": target,
            "view": view,
            "opens": opens,
            "closes": closes,
            **preview_page(request, state, items, now, view),
        },
    )


@lru_cache(maxsize=1024)
def _choice_html(template, item, hidden, checked, text_revision):
    return template.module.choice(item, hidden, checked)


@router.get("/patcher/calendar/jump")
def calendar_jump_view(request: Request, at: int = 0):
    """Render the Jump to page for upcoming calendar updates."""
    state = read_state()
    if not state:
        return redirect(error=t("pods.calendar.off_already"))
    now = game_now(state)
    items = entries()
    upcoming = _upcoming_days(state, items, now)
    week = week_of(state, now)
    target = at or (upcoming[0].at if upcoming else 0)
    view = preview(state, items, now, target) if now < target < loop_end(state) else None
    template = templates.get_template("_calendar_update_choice.html")
    revision = bunker_text.revision()
    choices = Markup("").join(_choice_html(template, item, index >= 5, item.at == target, revision) for index, item in enumerate(upcoming))
    from bunker_content import preview_page  # noqa: PLC0415 - deferred content page import until rendering

    return templates.TemplateResponse(
        request,
        "calendar_jump.html",
        {
            "active": "patcher",
            "now": now,
            "week": week,
            "today": day_label(now),
            "weeks": loop_weeks(state),
            "updates": upcoming,
            "choices": choices,
            "target": target,
            "view": view,
            "loopStart": state["loopStart"],
            "weekMillis": WEEK,
            **preview_page(request, state, items, now, view),
        },
    )
