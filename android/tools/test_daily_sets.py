#!/usr/bin/env python3
"""The patcher's daily quest sets: one a day after the last recorded set, the
recorded week's pattern by weekday, never two open at once; and the daily
quest unlock the live game used. Synthetic rows; no master data needed."""
from pathlib import Path
import sys
import unittest

import msgpack

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
from patcher import patch_masterdata as pm  # noqa: E402

DAY = pm.DAY_MS
# 2023-07-24 08:00 UTC, a Monday: a week of recorded sets, rewards 1..7.
MONDAY = 1690185600000


def recorded():
    return [[280 + i, MONDAY + i * DAY, MONDAY + (i + 1) * DAY - 1000, 1 if i else 104, i + 1, 1] for i in range(7)]


class DailySets(unittest.TestCase):
    def setUp(self):
        self.rows = msgpack.unpackb(pm.patch_daily_groups(bytearray(msgpack.packb(recorded()))), raw=False)

    def test_one_set_a_day_after_the_last(self):
        added = [r for r in self.rows if r[0] >= pm.DAILY_GROUP_FIRST_NEW_ID]
        self.assertEqual(added[0][:3], [1001, MONDAY + 7 * DAY, MONDAY + 8 * DAY - 1000])
        for a, b in zip(added, added[1:]):
            self.assertEqual(b[1] - a[1], DAY)
            self.assertLess(a[2], b[1])
        self.assertLessEqual(added[-1][2], pm.TARGET_END_MS)
        self.assertGreater(added[-1][2], pm.TARGET_END_MS - DAY)

    def test_the_recorded_week_repeats(self):
        added = [r for r in self.rows if r[0] >= pm.DAILY_GROUP_FIRST_NEW_ID]
        self.assertEqual([r[4] for r in added[:8]], [1, 2, 3, 4, 5, 6, 7, 1])
        self.assertEqual(added[0][3], 104)  # Monday's target chapters
        self.assertEqual(added[1][3], 1)

    def test_at_most_one_open(self):
        for at in (MONDAY + 3 * DAY + 5, MONDAY + 7 * DAY, MONDAY + 400 * DAY - 1000):
            self.assertEqual(sum(1 for r in self.rows if r[1] <= at <= r[2]), 1)

    def test_patching_again_changes_nothing(self):
        self.assertIsNone(pm.patch_daily_groups(bytearray(msgpack.packb(self.rows))))


class Config(unittest.TestCase):
    def test_daily_quests_unlock_with_quest_21(self):
        rows = [["FUNCTION_UNLOCK_QUEST_ID_FOR_DAILY_QUEST", "0"], ["FUNCTION_UNLOCK_QUEST_ID_FOR_PVP", "61"]]
        out = msgpack.unpackb(pm.patch_config_values(bytearray(msgpack.packb(rows))), raw=False)
        self.assertEqual(out, [["FUNCTION_UNLOCK_QUEST_ID_FOR_DAILY_QUEST", "21"], ["FUNCTION_UNLOCK_QUEST_ID_FOR_PVP", "61"]])
        self.assertIsNone(pm.patch_config_values(bytearray(msgpack.packb(out))))


if __name__ == "__main__":
    unittest.main()
