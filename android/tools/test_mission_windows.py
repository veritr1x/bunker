#!/usr/bin/env python3
"""The patcher leaves replaced daily mission sets and monthly passes on their
own dates, so only the newest of each stays open. Synthetic rows."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
from patcher import patch_masterdata as pm  # noqa: E402

PLACEHOLDER = pm.MAX_PATCH_MS + 1


def mission(mid, group, term):
    row = [0] * 17
    row[0], row[1], row[12] = mid, group, term
    return row


class Windows(unittest.TestCase):
    def test_newest_daily_set_and_pass_stay_open(self):
        groups = [[1, 1], [240, 1], [20001, 9], [20002, 10], [20003, 9], [500, 3]]
        terms = [[1001, PLACEHOLDER, 0], [1004, 100, 0], [1006, 200, 0], [1007, 300, 0], [1005, 150, 0],
                 [20001, 100, 0], [20003, 200, 0], [77, 100, 0]]
        missions = [mission(1, 1, 1001), mission(31, 1, 1004), mission(51, 1, 1006), mission(61, 1, 1007),
                    mission(41, 240, 1005),
                    mission(2000101, 20001, 20001), mission(2000201, 20002, 20001), mission(2000301, 20003, 20003),
                    mission(9, 500, 1004)]  # a special mission shares term 1004
        passes = [[10001, 100, 0], [10002, 200, 0], [10099, PLACEHOLDER, 0]]
        pass_groups = [[10001, 20001], [10001, 20002], [10002, 20003]]
        terms_out, passes_out = pm.superseded_windows(missions, groups, terms, passes, pass_groups)
        self.assertEqual(terms_out, {1006, 20001})  # 1004 stays: a special mission uses it
        self.assertEqual(passes_out, {10001})


if __name__ == "__main__":
    unittest.main()
