#!/usr/bin/env python3
"""Pod Programs › Story Jump: the Original calendar opening the chapter a save
was jumped to (android_calendar.py) and the page (android_story.py), with the
editing shim, backups and game data builds stubbed. Needs the uv
environment."""

import json
import sqlite3
import tempfile
from pathlib import Path

import android_calendar as cal
import android_players
import android_runtime
import android_story as story
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web import config

# Chapter 15 is quest 301; chapter 16 is quests 305-306 (scenes 611, 612...).
TABLES = {
    "MainQuestSequence": [
        {"QuestId": 301, "MainQuestSequenceId": 15},
        {"QuestId": 305, "MainQuestSequenceId": 16},
        {"QuestId": 306, "MainQuestSequenceId": 16},
    ],
    "MainQuestSequenceGroup": [
        {"MainQuestSequenceId": 15, "MainQuestSequenceGroupId": 15},
        {"MainQuestSequenceId": 16, "MainQuestSequenceGroupId": 16},
    ],
    "MainQuestChapter": [
        {"MainQuestSequenceGroupId": 15, "MainQuestChapterId": 15},
        {"MainQuestSequenceGroupId": 16, "MainQuestChapterId": 16},
    ],
    "QuestScene": [{"QuestSceneId": 600, "QuestId": 301}, {"QuestSceneId": 611, "QuestId": 305}, {"QuestSceneId": 620, "QuestId": 306}],
}


def make_save(path, cleared, head):
    db = sqlite3.connect(path)
    db.executescript("""
        create table user_quests (user_id integer, quest_id integer, clear_count integer);
        create table user_main_quest (user_id integer, head_quest_scene_id integer);
    """)
    db.executemany("insert into user_quests values (1, ?, 1)", [(q,) for q in cleared])
    db.execute("insert into user_main_quest values (1, ?)", (head,))
    db.commit()
    db.close()


class TestCalendarReach:
    @pytest.fixture(autouse=True)
    def calendar_reach(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
            monkeypatch.setattr(cal, "table", lambda name: TABLES.get(name, []))
            yield
        finally:
            self._tmp.cleanup()

    def test_story_position_counts_as_reached(self):
        make_save(config.GAME_DB_PATH, [301], 611)
        assert cal.reached_chapters() == {15, 16}

    def test_no_save(self):
        assert cal.reached_chapters() == set()


class TestReopen:
    def run_with(self, monkeypatch, state):
        calls = []
        monkeypatch.setattr(cal, "read_state", lambda: state)
        monkeypatch.setattr(cal, "activate_loop", lambda s: calls.append("loop"))
        monkeypatch.setattr(cal, "build_view", lambda s: calls.append("view"))
        return cal.reopen_reached_chapters(), calls

    def test_calendar_off(self, monkeypatch):
        assert self.run_with(monkeypatch, None) == (False, [])

    def test_first_loop(self, monkeypatch):
        assert self.run_with(monkeypatch, {"loopStart": 1, "loop": 1}) == (True, ["loop"])

    def test_first_loop_with_original_dates(self, monkeypatch):
        assert self.run_with(monkeypatch, {"loopStart": 1, "loop": 1, "originalDates": True}) == (True, ["loop", "view"])

    def test_later_loop(self, monkeypatch):
        assert self.run_with(monkeypatch, {"loopStart": 1, "loop": 2}) == (False, [])


# A story for the page: route 1 (chapter 1: q1 q2), season 2 route 2
# (chapter 15: q301, chapter 16: q305 q306) or route 3 (chapter 23: q401),
# season 3 route 4 (chapter 31: q500).
PAGE_TABLES = {
    "MainQuestRoute": [
        {"MainQuestRouteId": 1, "MainQuestSeasonId": 1, "SortOrder": 1},
        {"MainQuestRouteId": 2, "MainQuestSeasonId": 2, "SortOrder": 1},
        {"MainQuestRouteId": 3, "MainQuestSeasonId": 2, "SortOrder": 2},
        {"MainQuestRouteId": 4, "MainQuestSeasonId": 3, "SortOrder": 1},
    ],
    "MainQuestChapter": [
        {"MainQuestChapterId": c, "MainQuestRouteId": r, "SortOrder": o, "MainQuestSequenceGroupId": c}
        for c, r, o in ((1, 1, 1), (15, 2, 1), (16, 2, 2), (23, 3, 1), (31, 4, 1))
    ],
    "MainQuestSequenceGroup": [{"MainQuestSequenceGroupId": c, "DifficultyType": 1, "MainQuestSequenceId": c} for c in (1, 15, 16, 23, 31)]
    + [{"MainQuestSequenceGroupId": 16, "DifficultyType": 2, "MainQuestSequenceId": 1016}],
    "MainQuestSequence": [
        {"MainQuestSequenceId": s, "SortOrder": o, "QuestId": q}
        for s, o, q in ((1, 1, 1), (1, 2, 2), (15, 1, 301), (16, 1, 305), (16, 2, 306), (23, 1, 401), (31, 1, 500), (1016, 1, 10305))
    ],
    "QuestScene": [{"QuestSceneId": q * 2, "QuestId": q, "SortOrder": q * 2} for q in (1, 2, 301, 305, 306, 401, 500)],
}


class TestPage:
    @pytest.fixture(autouse=True)
    def page_env(self, monkeypatch):
        self.story = story
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            # _position reads the scene index directly from the installed catalog.
            (self.dir / "EntityMQuestSceneTable.json").write_text(json.dumps(PAGE_TABLES["QuestScene"]))
            self.calls = []
            self.shim_reply = {
                "ok": True,
                "applied": 2,
                "data": {
                    "cleared": [305, 306],
                    "grants": [{"possession_type": 3, "possession_id": 4, "count": 1}],
                    "gems": 300,
                    "dry_run": False,
                },
            }

            def shim(payload):
                self.calls.append(("shim", payload["action"], payload["story"]))
                if isinstance(self.shim_reply, Exception):
                    raise self.shim_reply
                return self.shim_reply

            def backup():
                self.calls.append(("backup",))
                return "backup_x_story jump.db"

            def reopen():
                self.calls.append(("reopen",))
                if isinstance(self.reopen, Exception):
                    raise self.reopen
                return self.reopen

            self.reopen = True
            masterdata = self.dir / "masterdata"
            masterdata.mkdir()
            (masterdata / "EntityMQuestSceneTable.json").write_text(json.dumps(PAGE_TABLES["QuestScene"]), encoding="utf-8")
            monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
            monkeypatch.setattr(config, "MASTERDATA_DIR", masterdata)
            monkeypatch.setattr(cal, "table", lambda name: PAGE_TABLES.get(name, []))
            monkeypatch.setattr(story, "_shim", shim)
            monkeypatch.setattr(story, "_backup", backup)
            monkeypatch.setattr(story, "_name", lambda t, i: f"name {t}/{i}")
            monkeypatch.setattr(cal, "reopen_reached_chapters", reopen)
            make_save(config.GAME_DB_PATH, [1, 2, 301], 305 * 2)
            yield
        finally:
            self._tmp.cleanup()

    def test_jump_backs_up_first(self):
        out = self.story.jump(1, 500, 2)
        # A trial run first (it refuses before anything is written), then the backup, then the jump.
        assert [c[0] for c in self.calls] == ["shim", "backup", "shim", "reopen"]
        assert self.calls[0][1:] == ("story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": True})
        assert self.calls[2][1:] == ("story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": False})
        assert out["ok"]
        assert out["calendar"] == "rebuilt"
        assert out["backup"] == "backup_x_story jump.db"

    def test_preview_writes_nothing(self):
        self.shim_reply["data"]["dry_run"] = True
        out = self.story.preview(1, 500, 2)
        assert self.calls == [("shim", "story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": True})]
        assert out["cleared_count"] == 2
        assert out["chapters"] == "16"
        assert out["gems"] == 300
        assert out["grants"] == [{"kind": "Companion", "name": "name 3/4", "count": 1}]

    def test_refusal_surfaces(self):
        self.shim_reply = self.story.StoryError("the save is already at or past that point")
        with pytest.raises(self.story.StoryError, match="already at or past"):
            self.story.jump(1, 2, 2)
        assert ("reopen",) not in self.calls
        assert ("backup",) not in self.calls  # a refused jump leaves no backup behind

    def test_calendar_failure_keeps_jump(self):
        self.reopen = RuntimeError("disk full")
        out = self.story.jump(1, 500, 2)
        assert out["ok"]
        assert out["calendar"].startswith("failed"), out["calendar"]

    def test_calendar_not_needed(self):
        self.reopen = False
        assert self.story.jump(1, 500, 2)["calendar"] == "not needed"

    def test_chapters_states(self):
        view = self.story.chapters(1)
        assert view["route"] == 2
        rows = {c["id"]: c for s in view["seasons"] for c in s["chapters"]}
        assert rows[1]["state"] == "cleared"
        assert rows[15]["state"] == "cleared"
        assert rows[16]["state"] == "here"
        assert [(q["id"], q["state"]) for q in rows[16]["quests"]] == [(305, "here"), (306, "ahead")]
        assert rows[31]["state"] == "ahead"
        assert 23 not in rows  # route 3 isn't shown while route 2 is picked
        route3 = {c["id"]: c for s in self.story.chapters(1, 3)["seasons"] for c in s["chapters"]}
        assert route3[23]["state"] == "other"  # this save took route 2
        assert route3[31]["state"] == "other"

    def test_page_renders(self):
        app = FastAPI()
        app.include_router(self.story.router)
        r = TestClient(app).get("/users/1/story")
        assert r.status_code == 200, r.text[:500]
        assert "Story Jump" in r.text
        assert "Jump to start" in r.text
        # counts take the forms the language uses (Intl.PluralRules), not a one/other pair
        assert "new Intl.PluralRules(" in r.text
        assert 'gems: {"one": "{n} gem", "other": "{n} gems"}' in r.text

    def test_story_opens_the_player_in_use(self, monkeypatch):
        app = FastAPI()
        app.include_router(self.story.router)
        monkeypatch.setattr(android_players, "device_player", lambda: 2)
        r = TestClient(app).get("/story", follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/users/2/story"

    def test_preview_leaves_the_game_running(self):
        app = FastAPI()
        app.include_router(self.story.router)
        self.shim_reply["data"]["dry_run"] = True
        r = TestClient(app).post("/users/1/story/preview", json={"quest_id": 500, "season2_route": 2})
        assert r.status_code == 200
        assert not android_runtime.changed_game(r), "a preview sent the game back to its title screen"

    def test_routes_report_refusal(self):
        app = FastAPI()
        app.include_router(self.story.router)
        self.shim_reply = self.story.StoryError("the save is already at or past that point")
        r = TestClient(app).post("/users/1/story/jump", json={"quest_id": 2, "season2_route": 2})
        assert r.status_code == 400
        assert r.json() == {"ok": False, "error": "the save is already at or past that point"}
