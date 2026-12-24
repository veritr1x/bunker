"""The Original calendar's game data keeps every table in its key order.

The game finds rows by binary search (MasterMemory): the restored runs' chapter copies (ids + COPY_STEP), written beside the rows they copy, left the event chapter table and those keyed by it out of order, and CalculatorQuest.TryGetEventQuestType no longer found chapters, so every auto-repeat stopped after one clear with "The quest period has ended".
"""

import itertools
import tempfile
from pathlib import Path
from types import SimpleNamespace

import android_calendar as cal
import pytest
from deckbuilder_testlib import MASTER_BIN
from test_calendar_history import cells, row, table


@pytest.fixture(scope="class")
def built_calendar():
    # Optional master-data decoder dependencies are only imported when master data exists.
    from tools import dump_masterdata  # noqa: PLC0415 - optional master-data decoder dependency

    if not Path(MASTER_BIN).exists():
        pytest.skip("no master data")
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "calendar.bin.e"
        cal.build_master(MASTER_BIN, out, 0)
        schemas = dump_masterdata.load_schemas()
        otoc, oblob = cal.read_master(MASTER_BIN)
        ctoc, cblob = cal.read_master(out)
    return SimpleNamespace(otoc=otoc, oblob=oblob, ctoc=ctoc, cblob=cblob, schemas=schemas)


class TestKeyOrder:
    def test_rows_go_back_in_key_order(self):
        blob = cal.keep_key_order(table(row(510, 1), row(510 + cal.COPY_STEP, 2), row(511, 3), row(511, 4)))
        assert cells(blob) == [[510, 1], [511, 3], [511, 4], [510 + cal.COPY_STEP, 2]]  # ties keep their order

    def test_a_calendar_in_use_is_rebuilt(self):
        """Calendars built before the fix are rebuilt on update (read_state compares the data version).

        The "Show original dates" copy is too.
        """
        assert cal.DATA_VERSION >= 2
        assert int(cal.VIEW_VERSION) >= 3

    @pytest.mark.parametrize(
        "table_name",
        [
            "m_event_quest_chapter",
            "m_event_quest_sequence",
            "m_event_quest_sequence_group",
            "m_event_quest_tower_accumulation_reward",
            "m_event_quest_tower_asset",
            "m_webview_mission",
            "m_webview_panel_mission",
        ],
        ids=[
            "event_chapter",
            "event_sequence",
            "sequence_group",
            "tower_reward",
            "tower_asset",
            "webview_mission",
            "webview_panel_mission",
        ],
    )
    def test_a_built_calendar_keeps_every_sorted_table_sorted(self, built_calendar, table_name):
        firsts = lambda toc, blob, t: [
            r[0] for r in cal._read(toc, blob, {}, built_calendar.schemas, t, built_calendar.schemas[t][1][0][2])
        ]
        in_order = lambda ids: all(a <= b for a, b in itertools.pairwise(ids))
        assert in_order(firsts(built_calendar.otoc, built_calendar.oblob, table_name))
        ids = firsts(built_calendar.ctoc, built_calendar.cblob, table_name)
        assert len(ids) > len(firsts(built_calendar.otoc, built_calendar.oblob, table_name)) - 1
        assert in_order(ids), table_name
