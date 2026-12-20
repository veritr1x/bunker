#!/usr/bin/env python3
"""Pod Programs › Mission Editor (android_missions.py): the list read from the
game data and the save, and what a change sends to the editing shim, with the
shim and backups stubbed. Needs the uv environment."""

import json
import sqlite3

import android_missions as missions
import pytest

from web import config

NOW = 1_700_000_000_000
TABLES = {
    "Mission": [  # out of order: the list follows the group's label order, then the mission's own
        {"MissionId": 12, "MissionGroupId": 1, "SortOrderInMissionGroup": 20, "ClearConditionValue": 5, "MissionTermId": 1},
        {"MissionId": 11, "MissionGroupId": 1, "SortOrderInMissionGroup": 10, "ClearConditionValue": 1, "MissionTermId": 1},
        {"MissionId": 13, "MissionGroupId": 1, "SortOrderInMissionGroup": 30, "ClearConditionValue": 3, "MissionTermId": 2},
        {"MissionId": 21, "MissionGroupId": 2, "SortOrderInMissionGroup": 10, "ClearConditionValue": 100, "MissionTermId": 1},
        {"MissionId": 99, "MissionGroupId": 9, "SortOrderInMissionGroup": 10, "ClearConditionValue": 1, "MissionTermId": 1},
    ],
    "MissionGroup": [
        {"MissionGroupId": 1, "MissionCategoryType": 1, "SortOrderInLabel": 1},
        {"MissionGroupId": 2, "MissionCategoryType": 2, "SortOrderInLabel": 1},
        {"MissionGroupId": 9, "MissionCategoryType": 8, "SortOrderInLabel": 1},
    ],  # a category the game never shows
    "MissionTerm": [
        {"MissionTermId": 1, "StartDatetime": 0, "EndDatetime": NOW + 1},
        {"MissionTermId": 2, "StartDatetime": NOW + 1, "EndDatetime": NOW + 2},
    ],
}
NAMES = {
    "records": [
        {"id": 11, "name": "Log in", "name_found": True},
        {"id": 12, "name": "Clear a quest 5 times", "name_found": True},
        {"id": 13, "name": "Mission 13", "name_found": False},
    ]
}


class TestMissionEditor:
    @pytest.fixture(autouse=True)
    def _mission_editor(self, tmp_path, monkeypatch):
        self.m = missions
        self.dir = tmp_path
        master, names = self.dir / "masterdata", self.dir / "names"
        master.mkdir()
        names.mkdir()
        for name, rows in TABLES.items():
            (master / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        (names / "missions.json").write_text(json.dumps(NAMES))
        db = sqlite3.connect(self.dir / "game.db")
        db.execute(
            "create table user_missions (user_id integer, mission_id integer, progress_value integer, mission_progress_status_type integer)"
        )
        db.executemany("insert into user_missions values (1, ?, ?, ?)", [(11, 1, 9), (12, 2, 1), (21, 100, 2)])
        db.commit()
        db.close()
        self.sent, self.backups = [], []

        def shim(payload):
            self.sent.append(payload)
            return {"ok": True, "applied": len(payload["mission_edit"]["missions"])}

        monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
        monkeypatch.setattr(config, "MASTERDATA_DIR", master)
        monkeypatch.setattr(config, "NAMES_DIR", names)
        monkeypatch.setattr(missions, "_now", lambda: NOW)
        monkeypatch.setattr(missions, "_shim", shim)
        monkeypatch.setattr(missions, "_backup", lambda: self.backups.append(1) or "backup.db")
        yield

    def test_list(self):
        view = self.m.view(1, 1)
        assert view["rows"] == [
            [11, "Log in", 1, True, 9, 1],
            [12, "Clear a quest 5 times", 5, True, 1, 2],
            [13, "Mission 13", 3, False, 0, 0],
        ]
        assert view["counts"][1] == {"total": 3, "done": 1, "open": 2, "open_done": 1}
        assert view["counts"][2] == {"total": 1, "done": 1, "open": 1, "open_done": 1}
        assert 8 not in view["counts"]

    def test_complete_leaves_cleared_missions_alone(self):
        out = self.m.set_missions(1, "clear", [11, 12, 13, 99])
        assert self.sent[0]["action"] == "set_missions"
        assert self.sent[0]["mission_edit"] == {"status": 2, "missions": [{"id": 12, "target": 5}, {"id": 13, "target": 3}]}
        assert (out["changed"], out["backup"], len(self.backups)) == (2, "backup.db", 1)
        assert "2 missions completed" in out["message"]

    def test_complete_as_claimed(self):
        self.m.set_missions(1, "received", [12])
        assert self.sent[0]["mission_edit"] == {"status": 9, "missions": [{"id": 12, "target": 5}]}

    def test_reset_only_what_the_save_has(self):
        self.m.set_missions(1, "reset", [11, 12, 13])
        assert [m["id"] for m in self.sent[0]["mission_edit"]["missions"]] == [11, 12]
        assert self.sent[0]["mission_edit"]["status"] == 1

    def test_every_mission_open_now(self):
        self.m.set_missions(1, "clear", None, open_only=True)
        assert [m["id"] for m in self.sent[0]["mission_edit"]["missions"]] == [12]
        self.m.set_missions(1, "clear", None)
        assert [m["id"] for m in self.sent[1]["mission_edit"]["missions"]] == [12, 13]

    def test_nothing_to_change_writes_nothing(self):
        out = self.m.set_missions(1, "clear", [11, 21])
        assert (out["changed"], self.sent, self.backups) == (0, [], [])

    @pytest.mark.parametrize(
        ("status", "ids"),
        [
            pytest.param("done", [12], id="done"),
            pytest.param("clear", "12", id="clear-string"),
            pytest.param("clear", [True], id="clear-bool"),
            pytest.param("clear", ["12"], id="clear-string-list"),
        ],
    )
    def test_refusals(self, status, ids):
        with pytest.raises(self.m.MissionError):
            self.m.set_missions(1, status, ids)
        assert (self.sent, self.backups) == ([], [])
