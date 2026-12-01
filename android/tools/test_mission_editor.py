#!/usr/bin/env python3
"""Pod Programs › Mission Editor (android_missions.py): the list read from the
game data and the save, and what a change sends to the editing shim, with the
shim and backups stubbed. Needs the Android Python requirements."""
from pathlib import Path
import json, sqlite3, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
from web import config  # noqa: E402

NOW = 1_700_000_000_000
TABLES = {
    "Mission": [  # out of order: the list follows the group's label order, then the mission's own
        {"MissionId": 12, "MissionGroupId": 1, "SortOrderInMissionGroup": 20, "ClearConditionValue": 5, "MissionTermId": 1},
        {"MissionId": 11, "MissionGroupId": 1, "SortOrderInMissionGroup": 10, "ClearConditionValue": 1, "MissionTermId": 1},
        {"MissionId": 13, "MissionGroupId": 1, "SortOrderInMissionGroup": 30, "ClearConditionValue": 3, "MissionTermId": 2},
        {"MissionId": 21, "MissionGroupId": 2, "SortOrderInMissionGroup": 10, "ClearConditionValue": 100, "MissionTermId": 1},
        {"MissionId": 99, "MissionGroupId": 9, "SortOrderInMissionGroup": 10, "ClearConditionValue": 1, "MissionTermId": 1},
    ],
    "MissionGroup": [{"MissionGroupId": 1, "MissionCategoryType": 1, "SortOrderInLabel": 1},
                     {"MissionGroupId": 2, "MissionCategoryType": 2, "SortOrderInLabel": 1},
                     {"MissionGroupId": 9, "MissionCategoryType": 8, "SortOrderInLabel": 1}],  # a category the game never shows
    "MissionTerm": [{"MissionTermId": 1, "StartDatetime": 0, "EndDatetime": NOW + 1},
                    {"MissionTermId": 2, "StartDatetime": NOW + 1, "EndDatetime": NOW + 2}],
}
NAMES = {"records": [{"id": 11, "name": "Log in", "name_found": True}, {"id": 12, "name": "Clear a quest 5 times", "name_found": True},
                     {"id": 13, "name": "Mission 13", "name_found": False}]}


class MissionEditor(unittest.TestCase):
    def setUp(self):
        import android_missions as missions
        self.m = missions
        self.dir = Path(tempfile.mkdtemp())
        master, names = self.dir / "masterdata", self.dir / "names"
        master.mkdir(); names.mkdir()
        for name, rows in TABLES.items():
            (master / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        (names / "missions.json").write_text(json.dumps(NAMES))
        db = sqlite3.connect(self.dir / "game.db")
        db.execute("create table user_missions (user_id integer, mission_id integer, progress_value integer, mission_progress_status_type integer)")
        db.executemany("insert into user_missions values (1, ?, ?, ?)", [(11, 1, 9), (12, 2, 1), (21, 100, 2)])
        db.commit(); db.close()
        self.sent, self.backups = [], []
        def shim(payload):
            self.sent.append(payload)
            return {"ok": True, "applied": len(payload["mission_edit"]["missions"])}
        self.patches = [mock.patch.object(config, "GAME_DB_PATH", self.dir / "game.db"),
                        mock.patch.object(config, "MASTERDATA_DIR", master), mock.patch.object(config, "NAMES_DIR", names),
                        mock.patch.object(missions, "_now", lambda: NOW), mock.patch.object(missions, "_shim", shim),
                        mock.patch.object(missions, "_backup", lambda: self.backups.append(1) or "backup.db")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_list(self):
        view = self.m.view(1, 1)
        self.assertEqual(view["rows"], [[11, "Log in", 1, True, 9, 1], [12, "Clear a quest 5 times", 5, True, 1, 2],
                                        [13, "Mission 13", 3, False, 0, 0]])
        self.assertEqual(view["counts"][1], {"total": 3, "done": 1, "open": 2, "open_done": 1})
        self.assertEqual(view["counts"][2], {"total": 1, "done": 1, "open": 1, "open_done": 1})
        self.assertNotIn(8, view["counts"])

    def test_complete_leaves_cleared_missions_alone(self):
        out = self.m.set_missions(1, "clear", [11, 12, 13, 99])
        self.assertEqual(self.sent[0]["action"], "set_missions")
        self.assertEqual(self.sent[0]["mission_edit"], {"status": 2, "missions": [{"id": 12, "target": 5}, {"id": 13, "target": 3}]})
        self.assertEqual((out["changed"], out["backup"], len(self.backups)), (2, "backup.db", 1))
        self.assertIn("2 missions completed", out["message"])

    def test_complete_as_claimed(self):
        self.m.set_missions(1, "received", [12])
        self.assertEqual(self.sent[0]["mission_edit"], {"status": 9, "missions": [{"id": 12, "target": 5}]})

    def test_reset_only_what_the_save_has(self):
        self.m.set_missions(1, "reset", [11, 12, 13])
        self.assertEqual([m["id"] for m in self.sent[0]["mission_edit"]["missions"]], [11, 12])
        self.assertEqual(self.sent[0]["mission_edit"]["status"], 1)

    def test_every_mission_open_now(self):
        self.m.set_missions(1, "clear", None, open_only=True)
        self.assertEqual([m["id"] for m in self.sent[0]["mission_edit"]["missions"]], [12])
        self.m.set_missions(1, "clear", None)
        self.assertEqual([m["id"] for m in self.sent[1]["mission_edit"]["missions"]], [12, 13])

    def test_nothing_to_change_writes_nothing(self):
        out = self.m.set_missions(1, "clear", [11, 21])
        self.assertEqual((out["changed"], self.sent, self.backups), (0, [], []))

    def test_refusals(self):
        for status, ids in (("done", [12]), ("clear", "12"), ("clear", [True]), ("clear", ["12"])):
            with self.subTest(status=status, ids=ids), self.assertRaises(self.m.MissionError):
                self.m.set_missions(1, status, ids)
        self.assertEqual((self.sent, self.backups), ([], []))


if __name__ == "__main__":
    unittest.main()
