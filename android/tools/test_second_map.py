#!/usr/bin/env python3
"""The second screen's map (second_map.py): where a chapter's start points, obelisks and pickups are on its map
picture, and which of them the save has reached or found. Needs the uv environment."""

import contextlib
import sqlite3
import tempfile
from pathlib import Path

import android_calendar
import pytest
import second_map
import second_runtime
from fastapi.testclient import TestClient

# Two chapters' maps as the game files give them (wm_map_016 and wm_map_015): pictures turned two and one
# quarter turns.
DAWN = {"orthographicSize": 280.0, "imageSize": [1024.0, 1024.0], "cameraPosition": [-250.0, 150.0, 200.0], "imageDirection": 2}
PROLOGUE = {"orthographicSize": 250.0, "imageSize": [1024.0, 1024.0], "cameraPosition": [0.0, 500.0, -100.0], "imageDirection": 1}
# Where the game's own Map screen draws them (emulator, 2 December 2026), as fractions of the picture as shown:
# four pickups of The Sun I: The Dawn (two Lost Items, two Hidden Black Birds) and the Prologue's start point.
SEEN = [
    (DAWN, -240.65, 204.22, 0.484, 0.506),
    (DAWN, -276.90, 180.40, 0.550, 0.464),
    (DAWN, -380.03, 270.65, 0.733, 0.626),
    (DAWN, -356.764, 277.548, 0.693, 0.638),
    (PROLOGUE, 0.0, 0.0, 0.300, 0.500),
]
SEEN_IDS = [f"{'dawn' if item[0] is DAWN else 'prologue'}-x{item[1]:g}-z{item[2]:g}" for item in SEEN]

SCHEMA = """
CREATE TABLE user_main_quest (user_id INTEGER PRIMARY KEY, current_quest_scene_id INTEGER NOT NULL DEFAULT 0,
    head_quest_scene_id INTEGER NOT NULL DEFAULT 0);
CREATE TABLE user_quests (user_id INTEGER NOT NULL, quest_id INTEGER NOT NULL, clear_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, quest_id));
CREATE TABLE user_gimmick_progress (user_id INTEGER NOT NULL, gimmick_sequence_schedule_id INTEGER NOT NULL,
    gimmick_sequence_id INTEGER NOT NULL, gimmick_id INTEGER NOT NULL, is_gimmick_cleared INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, gimmick_sequence_schedule_id, gimmick_sequence_id, gimmick_id));
CREATE TABLE user_gimmick_ornament_progress (user_id INTEGER NOT NULL, gimmick_sequence_schedule_id INTEGER NOT NULL,
    gimmick_sequence_id INTEGER NOT NULL, gimmick_id INTEGER NOT NULL, gimmick_ornament_index INTEGER NOT NULL,
    progress_value_bit INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, gimmick_sequence_schedule_id, gimmick_sequence_id, gimmick_id, gimmick_ornament_index));
CREATE TABLE user_portal_cage (user_id INTEGER PRIMARY KEY, is_current_progress INTEGER NOT NULL DEFAULT 0,
    drop_item_start_datetime INTEGER NOT NULL DEFAULT 0);
CREATE TABLE user_gimmick_sequences (user_id INTEGER NOT NULL, gimmick_sequence_schedule_id INTEGER NOT NULL,
    gimmick_sequence_id INTEGER NOT NULL, is_gimmick_sequence_cleared INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, gimmick_sequence_schedule_id, gimmick_sequence_id));
"""

# One season, one route, chapters 1 and 2 of two quests each, two scenes a quest (scenes 1 to 8 in play order).
TABLES = {
    "MainQuestRoute": [{"MainQuestRouteId": 1, "MainQuestSeasonId": 1, "SortOrder": 1}],
    "MainQuestSequenceGroup": [
        {"MainQuestSequenceGroupId": 10, "DifficultyType": 1, "MainQuestSequenceId": 10},
        {"MainQuestSequenceGroupId": 20, "DifficultyType": 1, "MainQuestSequenceId": 20},
    ],
    "MainQuestSequence": [
        {"MainQuestSequenceId": 10, "SortOrder": 1, "QuestId": 101},
        {"MainQuestSequenceId": 10, "SortOrder": 2, "QuestId": 102},
        {"MainQuestSequenceId": 20, "SortOrder": 1, "QuestId": 201},
        {"MainQuestSequenceId": 20, "SortOrder": 2, "QuestId": 202},
    ],
    "MainQuestChapter": [
        {"MainQuestChapterId": 1, "MainQuestRouteId": 1, "SortOrder": 1, "MainQuestSequenceGroupId": 10},
        {"MainQuestChapterId": 2, "MainQuestRouteId": 1, "SortOrder": 2, "MainQuestSequenceGroupId": 20},
    ],
    "QuestScene": [
        {"QuestSceneId": scene, "QuestId": quest, "SortOrder": scene}
        for scene, quest in ((1, 101), (2, 101), (3, 102), (4, 102), (5, 201), (6, 201), (7, 202), (8, 202))
    ],
    # Chapter 1: Hidden Stories (one icon), Fickle Black Birds (an icon of five) and a Lost Archive of another sequence.
    # Mama's Room (chapter 0): the lost items that build up there, one every eight hours.
    "Gimmick": [
        {"GimmickId": 9001, "GimmickType": 9, "GimmickOrnamentGroupId": 9001},
        {"GimmickId": 1001, "GimmickType": 1, "GimmickOrnamentGroupId": 1001},
        {"GimmickId": 10001, "GimmickType": 10, "GimmickOrnamentGroupId": 10001},
        {"GimmickId": 81001001, "GimmickType": 8, "GimmickOrnamentGroupId": 81001001},
    ],
    "GimmickInterval": [{"GimmickId": 81001001, "InitialValue": 0, "MaxValue": 3, "IntervalValue": 480}],
    "GimmickOrnament": [
        {
            "GimmickOrnamentGroupId": 9001,
            "GimmickOrnamentIndex": 1,
            "Count": 1,
            "ChapterId": 1,
            "PositionX": 20.0,
            "PositionY": 0.0,
            "PositionZ": 30.0,
        },
        {
            "GimmickOrnamentGroupId": 1001,
            "GimmickOrnamentIndex": 1,
            "Count": 5,
            "ChapterId": 1,
            "PositionX": -40.0,
            "PositionY": 0.0,
            "PositionZ": 10.0,
        },
        {
            "GimmickOrnamentGroupId": 10001,
            "GimmickOrnamentIndex": 1,
            "Count": 1,
            "ChapterId": 1,
            "PositionX": 5.0,
            "PositionY": 0.0,
            "PositionZ": 5.0,
        },
        {
            "GimmickOrnamentGroupId": 81001001,
            "GimmickOrnamentIndex": 1,
            "Count": 0,
            "ChapterId": 0,
            "PositionX": 0.0,
            "PositionY": 0.0,
            "PositionZ": 0.0,
        },
    ],
    "GimmickGroup": [
        {"GimmickGroupId": 1, "GroupIndex": 1, "GimmickId": 9001},
        {"GimmickGroupId": 2, "GroupIndex": 1, "GimmickId": 1001},
        {"GimmickGroupId": 3, "GroupIndex": 1, "GimmickId": 10001},
        {"GimmickGroupId": 4, "GroupIndex": 1, "GimmickId": 81001001},
    ],
    "GimmickSequence": [
        {"GimmickSequenceId": 501, "GimmickGroupId": 1},
        {"GimmickSequenceId": 502, "GimmickGroupId": 2},
        {"GimmickSequenceId": 503, "GimmickGroupId": 3},
        {"GimmickSequenceId": 504, "GimmickGroupId": 4},
    ],
}
MAPS = {
    1: {
        "orthographicSize": 100.0,
        "imageSize": [1024.0, 1024.0],
        "cameraPosition": [0.0, 500.0, 0.0],
        "imageDirection": 0,
        "picture": "map/one.assetbundle",
        "levels": [
            {"sceneId": 1, "startPoint": [0.0, 0.0, 0.0], "hasObelisk": False, "obeliskPoint": [0.0, 0.0, 0.0]},
            {"sceneId": 3, "startPoint": [50.0, 0.0, -50.0], "hasObelisk": True, "obeliskPoint": [80.0, 0.0, 80.0]},
        ],
    },
    2: {
        "orthographicSize": 100.0,
        "imageSize": [1024.0, 1024.0],
        "cameraPosition": [0.0, 500.0, 0.0],
        "imageDirection": 0,
        "picture": "map/two.assetbundle",
        "levels": [
            {"sceneId": 5, "startPoint": [10.0, 0.0, 10.0], "hasObelisk": False, "obeliskPoint": [0.0, 0.0, 0.0]},
            {"sceneId": 7, "startPoint": [20.0, 0.0, 20.0], "hasObelisk": False, "obeliskPoint": [0.0, 0.0, 0.0]},
        ],
    },
}
USER = 7


@pytest.fixture
def client():
    def make_client():
        c = TestClient(second_runtime.create_app("token", "http://testserver"), follow_redirects=False)
        c.cookies.set("lunar_second", "token")
        return c

    return make_client


class Files:
    """The game files as the map needs them: each chapter's map, and whether its picture can be shown."""

    def __init__(self, maps=MAPS, pictures=True):
        self.maps, self.pictures = maps, pictures

    def world_map(self, chapter):
        return self.maps.get(chapter)

    def picture(self, chapter):
        return f"/second/map/picture/{chapter}.png" if self.pictures and chapter in self.maps else None

    def picture_file(self, chapter):
        return None


class Save:
    @pytest.fixture(autouse=True)
    def save_database(self):
        self._folder = tempfile.TemporaryDirectory()
        try:
            self.save = str(Path(self._folder.name) / "game.db")
            self.run_sql(SCHEMA, script=True)
            yield
        finally:
            self._folder.cleanup()

    def run_sql(self, sql, *values, script=False):
        with contextlib.closing(sqlite3.connect(self.save)) as db:
            db.executescript(sql) if script else db.execute(sql, values)
            db.commit()

    def at(self, current, head, cleared=()):
        self.run_sql("insert or replace into user_main_quest values (?, ?, ?)", USER, current, head)
        for quest in cleared:
            self.run_sql("insert or replace into user_quests values (?, ?, 1)", USER, quest)

    def holds(self, sequence, schedule=None):
        self.run_sql("insert or replace into user_gimmick_sequences values (?, ?, ?, 0)", USER, schedule or sequence, sequence)

    def state(self, chapter=1, files=None, tables=TABLES):
        return second_map.chapter_state(tables, self.save, USER, chapter, files or Files())


class TestProjection:
    @pytest.mark.parametrize(("info", "x", "z", "u", "v"), SEEN, ids=SEEN_IDS)
    def test_matches_the_games_own_map(self, info, x, z, u, v):
        got = second_map.project(info, x, z)
        assert got[0] == pytest.approx(u, abs=0.01)
        assert got[1] == pytest.approx(v, abs=0.01)

    def test_a_picture_not_turned(self):
        # 1024 pixels show 200 units: 50 to the right is a quarter of the picture right of the middle, 50 north a quarter up.
        assert second_map.project(MAPS[1], 50.0, 50.0) == (0.75, 0.25)

    def test_turn_for_the_page(self):
        # The game turns the picture counter-clockwise by quarter turns; the page turns its copy the same way.
        assert [second_map.turn({"imageDirection": d}) for d in (0, 1, 2, 3)] == [0, 270, 180, 90]


class TestChapter(Save):
    def test_start_points_past_the_save_are_locked(self):
        self.at(current=3, head=3, cleared=(101,))
        assert [(s["number"], s["locked"]) for s in self.state(1)["starts"]] == [(1, False), (2, False)]
        assert [(s["number"], s["locked"]) for s in self.state(2)["starts"]] == [(1, True), (2, True)]

    def test_start_points_are_placed(self):
        self.at(current=3, head=3)
        second = self.state(1)["starts"][1]
        assert (second["u"], second["v"]) == (0.75, 0.75)
        assert self.state(1)["obelisks"] == [{"u": 0.9, "v": 0.1}]

    def test_here_is_the_start_of_the_level_the_save_is_in(self):
        self.at(current=4, head=4, cleared=(101,))  # scene 4 is in the level that starts at scene 3
        assert self.state(1)["here"] == {"u": 0.75, "v": 0.75}

    def test_here_is_nowhere_on_another_chapters_map(self):
        self.at(current=4, head=4, cleared=(101,))
        assert self.state(2)["here"] is None

    def test_a_pickup_counts_what_was_found(self):
        self.holds(502)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 502, 502, 1001, 1, ?)", USER, 0b00111)
        (birds,) = self.state(1)["pickups"]
        assert (birds["type"], birds["done"], birds["of"]) == ("birds", 3, 5)
        assert (birds["u"], birds["v"]) == (0.3, 0.45)
        assert birds["name"] == "Fickle Black Birds"

    def test_a_cleared_pickup_is_all_found(self):
        self.holds(501)
        self.run_sql("insert into user_gimmick_progress values (?, 501, 501, 9001, 1)", USER)
        (story,) = self.state(1)["pickups"]
        assert (story["type"], story["done"], story["of"]) == ("stories", 1, 1)

    def test_pickups_the_game_has_not_been_given_are_absent(self):
        # The server gives the game the sequences that are open (schedule begun, its quest cleared) and keeps
        # them in the save (user_gimmick_sequences); the map shows those and no others.
        self.holds(501)
        assert [p["type"] for p in self.state(1)["pickups"]] == ["stories"]
        assert self.state(2)["pickups"] == []

    def test_a_pickup_held_twice_is_shown_once(self):
        self.holds(502, schedule=1)
        self.holds(502, schedule=2)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 2, 502, 1001, 1, 1)", USER)
        (birds,) = self.state(1)["pickups"]
        assert birds["done"] == 1

    def test_picture_missing_keeps_the_icons(self):
        self.at(current=3, head=3)
        self.holds(501)
        got = self.state(1, files=Files(pictures=False))
        assert got["picture"] is None
        assert len(got["starts"]) == 2
        assert len(got["pickups"]) == 1

    def test_no_map_for_the_chapter(self):
        got = self.state(1, files=Files(maps={}))
        assert (got["picture"], got["starts"], got["obelisks"], got["pickups"], got["here"]) == (None, [], [], [], None)

    def test_version_changes_only_with_what_is_shown(self):
        self.holds(502)
        first = self.state(1)["version"]
        assert self.state(1)["version"] == first
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 502, 502, 1001, 1, 1)", USER)
        assert self.state(1)["version"] != first

    def test_the_picture_and_its_turn(self):
        got = self.state(1)
        assert (got["picture"], got["turn"]) == ("/second/map/picture/1.png", 0)


class TestChapters(Save):
    def test_a_new_save_starts_in_the_first_chapter(self):
        got = second_map.chapters(TABLES, self.save, USER)
        assert [(c["id"], c["reached"], c["current"]) for c in got] == [(0, True, False), (1, True, True), (2, False, False)]
        self.state(1)  # and nothing raises
        self.state(2)

    def test_no_save_at_all(self):
        got = second_map.chapters(TABLES, str(Path(self.save).with_name("none.db")), USER)
        assert [c["current"] for c in got] == [False, True, False]
        assert second_map.chapter_state(TABLES, str(Path(self.save).with_name("none.db")), USER, 1, Files())["pickups"] == []

    def test_the_chapter_the_save_is_in(self):
        self.at(current=6, head=6, cleared=(101, 102))
        got = second_map.chapters(TABLES, self.save, USER)
        assert [(c["id"], c["reached"], c["current"]) for c in got] == [(0, True, False), (1, True, False), (2, True, True)]

    def test_chapters_behind_the_save_are_reached(self):
        # A save brought forward without its earlier quests marked cleared still has those chapters behind it.
        self.at(current=6, head=6)
        assert [c["reached"] for c in second_map.chapters(TABLES, self.save, USER)] == [True, True, True]

    def test_names(self):
        got = second_map.chapters(TABLES, self.save, USER, titles={2: {"name": "The Girl of Light"}})
        assert [c["name"] for c in got] == ["Mama's Room", "Chapter 1", "The Girl of Light"]
        assert [c["group"] for c in got] == [0, 1, 1]


class TestRoutes(Save):
    def served(self, monkeypatch, client, files=None):
        monkeypatch.setattr(second_map, "_tables", lambda: TABLES)
        monkeypatch.setattr(second_map, "_save", lambda: (self.save, USER))
        monkeypatch.setattr(second_map, "_files", lambda: files or Files())
        return client()

    def test_state_of_the_chapter_the_save_is_in(self, client, monkeypatch):
        self.at(current=6, head=6, cleared=(101, 102))
        got = self.served(monkeypatch, client).get("/second/map/state").json()
        assert got["chapter"] == 2
        assert [c["id"] for c in got["chapters"]] == [0, 1, 2]
        assert len(got["starts"]) == 2

    def test_state_of_a_chosen_chapter(self, client, monkeypatch):
        got = self.served(monkeypatch, client).get("/second/map/state?chapter=1").json()
        assert (got["chapter"], got["picture"]) == (1, "/second/map/picture/1.png")

    def test_a_chapter_that_is_not_one(self, client, monkeypatch):
        assert self.served(monkeypatch, client).get("/second/map/state?chapter=99").json()["chapter"] == 1
        assert self.served(monkeypatch, client).get("/second/map/state?chapter=x").status_code == 422

    def test_picture_not_there(self, client, monkeypatch):
        assert self.served(monkeypatch, client, Files(pictures=False)).get("/second/map/picture/1.png").status_code == 404
        assert self.served(monkeypatch, client).get("/second/map/picture/..%2F1.png").status_code == 404


class TestLive:
    """The place the game writes while the second screen is open (saves/map.now)."""

    @pytest.fixture(autouse=True)
    def map_now(self):
        folder = tempfile.TemporaryDirectory()
        try:
            self.path = Path(folder.name) / "map.now"
            yield
        finally:
            folder.cleanup()

    def written(self, text):
        self.path.write_text(text)
        return second_map.live(self.path, 10_000)

    def test_reads_what_the_game_wrote(self):
        assert self.written('{"t":9000,"x":-42.5,"y":-5,"z":106,"yaw":270.0}') == {"x": -42.5, "z": 106.0, "yaw": 270.0}

    def test_a_place_with_no_facing_yet(self):
        assert self.written('{"t":9000,"x":1,"y":0,"z":2,"yaw":null}') == {"x": 1.0, "z": 2.0, "yaw": None}

    def test_older_than_three_seconds_is_not_given(self):
        assert self.written('{"t":6999,"x":1,"y":0,"z":2,"yaw":0}') is None
        assert self.written('{"t":7000,"x":1,"y":0,"z":2,"yaw":0}') is not None

    def test_from_a_clock_ahead_of_ours_is_not_given(self):
        assert self.written('{"t":13001,"x":1,"y":0,"z":2,"yaw":0}') is None

    def test_no_file(self):
        assert second_map.live(self.path, 10_000) is None

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("", id="empty"),
            pytest.param("[]", id="empty-list"),
            pytest.param("{", id="truncated-json"),
            pytest.param('{"t":9000}', id="no-position"),
            pytest.param('{"t":true,"x":1,"z":2}', id="bool-time"),
            pytest.param('{"t":9000,"x":"1","z":2,"yaw":0}', id="string-x"),
            pytest.param('{"t":9000,"x":1e999,"z":2,"yaw":0}', id="infinite-x"),
            pytest.param('{"t":9000,"x":1,"z":2,"yaw":"north"}', id="string-yaw"),
            pytest.param('{"t":9000,"x":true,"z":2}', id="bool-x"),
        ],
    )
    def test_not_what_the_game_writes(self, text):
        assert self.written(text) is None, text


class TestLivePlace(Save):
    """Where that place is on the map shown."""

    def placed(self, chapter=1, values=None, files=None):
        return second_map.live_place(TABLES, self.save, USER, chapter, files or Files(), values or {"x": 50.0, "z": -50.0, "yaw": 0.0})

    def test_on_the_chapter_the_save_is_in(self):
        self.at(current=3, head=3)
        assert self.placed() == {"u": 0.75, "v": 0.75, "turn": 0}

    def test_is_where_the_level_start_of_the_same_place_is(self):
        self.at(current=3, head=3)
        here = self.placed()
        start = self.state()["starts"][1]
        assert (here["u"], here["v"]) == (start["u"], start["v"])

    def test_facing_east_points_right(self):
        self.at(current=3, head=3)
        assert self.placed(values={"x": 0.0, "z": 0.0, "yaw": 90.0})["turn"] == 90

    def test_facing_on_a_picture_shown_turned(self):
        self.at(current=3, head=3)
        turned = {1: dict(MAPS[1], imageDirection=2)}
        assert self.placed(values={"x": 0.0, "z": 0.0, "yaw": 0.0}, files=Files(turned))["turn"] == 180
        quarter = {1: dict(MAPS[1], imageDirection=1)}
        assert self.placed(values={"x": 0.0, "z": 0.0, "yaw": 0.0}, files=Files(quarter))["turn"] == 270

    def test_no_facing_known(self):
        self.at(current=3, head=3)
        assert self.placed(values={"x": 0.0, "z": 0.0, "yaw": None})["turn"] is None

    def test_not_on_another_chapters_map(self):
        self.at(current=3, head=3)
        assert self.placed(chapter=2) is None

    def test_nothing_read(self):
        self.at(current=3, head=3)
        assert second_map.live_place(TABLES, self.save, USER, 1, Files(), None) is None

    def test_a_place_off_the_picture_is_not_shown(self):
        self.at(current=3, head=3)
        assert self.placed(values={"x": 500.0, "z": 0.0, "yaw": 0.0}) is None

    def test_no_map_for_the_chapter(self):
        self.at(current=3, head=3)
        assert self.placed(files=Files({})) is None

    def test_in_mamas_room_it_is_on_that_map_only(self):
        self.at(current=3, head=3)
        self.run_sql("insert into user_portal_cage values (?, 1, 0)", USER)
        room = {**MAPS, 0: dict(MAPS[1])}
        assert self.placed(files=Files(room)) is None
        assert self.placed(chapter=0, files=Files(room))["u"] == 0.75

    def test_out_of_mamas_room_it_is_not_on_that_map(self):
        self.at(current=3, head=3)
        self.run_sql("insert into user_portal_cage values (?, 0, 0)", USER)
        assert self.placed(chapter=0, files=Files({**MAPS, 0: dict(MAPS[1])})) is None
        assert self.placed() is not None


class TestLiveRoute(TestRoutes):
    def asked(self, monkeypatch, client, text, chapter=1):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "map.now"
            if text is not None:
                path.write_text(text)
            monkeypatch.setattr(second_map, "_live_path", lambda: path)
            monkeypatch.setattr(second_map, "_now_ms", lambda: 10_000)
            return self.served(monkeypatch, client).get(f"/second/map/live?chapter={chapter}")

    def test_the_place_on_the_map_shown(self, client, monkeypatch):
        self.at(current=3, head=3)
        assert self.asked(monkeypatch, client, '{"t":9500,"x":50,"y":0,"z":-50,"yaw":90}').json() == {
            "here": {"u": 0.75, "v": 0.75, "turn": 90}
        }

    def test_nothing_written(self, client, monkeypatch):
        self.at(current=3, head=3)
        assert self.asked(monkeypatch, client, None).json() == {"here": None}

    def test_old_values(self, client, monkeypatch):
        self.at(current=3, head=3)
        assert self.asked(monkeypatch, client, '{"t":1,"x":50,"y":0,"z":-50,"yaw":90}').json() == {"here": None}

    def test_another_chapter(self, client, monkeypatch):
        self.at(current=3, head=3)
        assert self.asked(monkeypatch, client, '{"t":9500,"x":50,"y":0,"z":-50,"yaw":90}', chapter=2).json() == {"here": None}

    def test_is_not_kept_by_the_browser(self, client, monkeypatch):
        assert "no-store" in self.asked(monkeypatch, client, None).headers.get("cache-control", "")


class TestRoomPile(Save):
    """The lost items that build up in Mama's Room. The game shows them there only while the story has no next scene
    to play, so the map says nothing of them before."""

    NOW = 1_800_000_000_000
    HOUR = 3_600_000

    @pytest.fixture(autouse=True)
    def _room_pile(self, save_database, monkeypatch):
        self.monkeypatch = monkeypatch
        self.holds(504)

    def out(self, now=NOW, opens=0, route2=False):
        """Whether the map tells of them, with chapter 2 (or the next season) opening then."""
        first, second = TABLES["MainQuestChapter"]
        tables = dict(TABLES, MainQuestChapter=[dict(first, StartDatetime=0), dict(second, StartDatetime=opens)])
        if route2:  # chapter 2 is the next season's
            tables["MainQuestRoute"] = [*TABLES["MainQuestRoute"], {"MainQuestRouteId": 2, "MainQuestSeasonId": 2, "SortOrder": 2}]
            tables["MainQuestChapter"][1]["MainQuestRouteId"] = 2
        with self.monkeypatch.context() as patch:
            patch.setattr(second_map, "_game_now", lambda: now)
            told = [n["text"] for n in second_map.notices(tables, self.save, USER) if n["chapter"] == second_map.CAGE]
            left = second_map.chapters(tables, self.save, USER)[0]["left"]
            shown = [p["type"] for p in self.state(second_map.CAGE, files=Files({0: MAPS[1]}), tables=tables)["pickups"]]
        assert (told, shown) == ((["Lost items are piling up."], ["items"]) if left else ([], []))
        return bool(left)

    @pytest.mark.parametrize("scene", range(1, 8))
    def test_not_while_there_is_story_to_play(self, scene):
        self.at(scene, scene)
        assert not self.out()

    def test_at_the_end_of_the_story(self):
        self.at(8, 8)
        assert self.out()

    def test_until_the_next_chapter_opens(self):
        self.at(4, 4)
        assert self.out(opens=self.NOW + 1)
        assert not self.out(opens=self.NOW)
        self.at(3, 3)  # chapter 1 itself is not finished
        assert not self.out(opens=self.NOW + 1)

    def test_a_season_ends_at_the_furthest_scene(self):
        self.at(4, 4)
        assert not self.out(route2=True)
        self.at(4, 3)
        assert self.out(route2=True)

    def test_picked_up_the_next_one_takes_eight_hours(self):
        self.at(8, 8)
        self.run_sql("insert into user_portal_cage values (?, 0, ?)", USER, self.NOW)
        assert not self.out(now=self.NOW + 8 * self.HOUR - 1)
        assert self.out(now=self.NOW + 8 * self.HOUR)

    def test_follows_the_games_own_clock(self, monkeypatch):
        monkeypatch.setattr(android_calendar, "now_ms", lambda: self.NOW)
        monkeypatch.setattr(android_calendar, "peek_state", lambda: None)
        assert second_map._game_now() == self.NOW
        monkeypatch.setattr(android_calendar, "peek_state", lambda: {"loopStart": 1, "jumpMillis": -5000})
        assert second_map._game_now() == self.NOW - 5000


class TestNotices(Save):
    """What is left to find, by chapter and kind, as the game's Notifications list tells it."""

    def notices(self):
        return second_map.notices(TABLES, self.save, USER, {1: {"name": "The Dawn"}})

    def test_one_line_for_each_kind_left_in_a_chapter(self):
        self.at(current=3, head=3)
        self.holds(501), self.holds(502)
        assert self.notices() == [
            {"chapter": 1, "name": "The Dawn", "kind": "birds", "text": second_map.t("pods.second.map.notice.birds"), "left": 1},
            {"chapter": 1, "name": "The Dawn", "kind": "stories", "text": second_map.t("pods.second.map.notice.stories"), "left": 1},
        ]

    def test_found_ones_are_not_listed(self):
        self.at(current=3, head=3)
        self.holds(501), self.holds(502)
        self.run_sql("insert into user_gimmick_progress values (?, 501, 501, 9001, 1)", USER)
        assert [n["kind"] for n in self.notices()] == ["birds"]

    def test_a_pickup_of_several_counts_once_until_all_are_found(self):
        self.at(current=3, head=3)
        self.holds(502)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 502, 502, 1001, 1, 7)", USER)
        assert [(n["kind"], n["left"]) for n in self.notices()] == [("birds", 1)]
        self.run_sql("update user_gimmick_ornament_progress set progress_value_bit = 31")
        assert self.notices() == []

    def test_the_chapter_the_save_is_in_comes_first(self):
        # The game's own list is about the chapter the player is in.
        tables = dict(TABLES, GimmickOrnament=[*TABLES["GimmickOrnament"][:1], dict(TABLES["GimmickOrnament"][1], ChapterId=2)])
        self.holds(501), self.holds(502)
        self.at(current=3, head=6, cleared=(101, 102))
        assert [n["chapter"] for n in second_map.notices(tables, self.save, USER, {})] == [1, 2]
        self.at(current=6, head=6, cleared=(101, 102))
        assert [n["chapter"] for n in second_map.notices(tables, self.save, USER, {})] == [2, 1]

    def test_nothing_held_nothing_listed(self):
        self.at(current=3, head=3)
        assert self.notices() == []

    def test_chapters_ahead_of_the_save_are_not_listed(self):
        tables = dict(TABLES, GimmickOrnament=[dict(row, ChapterId=2) for row in TABLES["GimmickOrnament"]])
        self.at(current=3, head=3)
        self.holds(501)
        assert second_map.notices(tables, self.save, USER, {}) == []
        self.at(current=6, head=6, cleared=(101, 102))
        assert [n["chapter"] for n in second_map.notices(tables, self.save, USER, {})] == [2]

    def test_a_chapter_with_no_title_has_its_number(self):
        self.at(current=3, head=3)
        self.holds(501)
        assert second_map.notices(TABLES, self.save, USER, {})[0]["name"] == second_map.t("pods.story.chapter_n", n=1)

    def test_each_chapter_says_how_many_are_left(self):
        self.at(current=3, head=3)
        self.holds(501), self.holds(502)
        assert [(c["id"], c["left"]) for c in second_map.chapters(TABLES, self.save, USER)] == [(0, 0), (1, 2), (2, 0)]

    def test_the_state_carries_the_notices(self, client, monkeypatch):
        self.at(current=3, head=3)
        self.holds(501)
        got = TestRoutes.served(self, monkeypatch, client).get("/second/map/state").json()
        assert [(n["chapter"], n["kind"]) for n in got["notices"]] == [(1, "stories")]


class TestGameFiles:
    """second_map.Files: the chapter's map read once by the native library, and kept."""

    @pytest.fixture(autouse=True)
    def game_files(self):
        folder = tempfile.TemporaryDirectory()
        try:
            self.root = Path(folder.name)
            self.bundles = self.root / "assetbundle"
            (self.bundles / "ui/world_map/map").mkdir(parents=True)
            (self.bundles / "ui/world_map/map/wm_map_001.assetbundle").write_bytes(b"map")
            (self.bundles / "ui/world_map/map/one.assetbundle").write_bytes(b"picture")
            self.calls = []
            getattr(second_map, "_partial", {}).clear()
            yield
        finally:
            folder.cleanup()

    def files(self, convert=None, texture=None):
        def world_map(bundle, target):
            self.calls.append(bundle)
            Path(target).write_text('{"imageDirection": 0, "picture": "map/one.assetbundle", "levels": [{"level": 1}]}')
            return ""

        def decode(bundle, target, size):
            Path(target).write_bytes(b"png")
            return ""

        return second_map.Files(self.bundles, self.root / "cache", convert or world_map, texture or decode)

    def test_reads_a_map_once(self):
        files = self.files()
        assert files.world_map(1)["picture"] == "map/one.assetbundle"
        assert self.files().world_map(1)["picture"] == "map/one.assetbundle"
        assert len(self.calls) == 1

    def test_reads_again_when_the_bundle_changes(self):
        self.files().world_map(1)
        (self.bundles / "ui/world_map/map/wm_map_001.assetbundle").write_bytes(b"another map")
        self.files().world_map(1)
        assert len(self.calls) == 2

    def test_a_file_cut_off_while_it_was_written_is_read_again(self):
        # The screen's process ends when the screen closes; a file half written then must not stay for good.
        self.files().world_map(1)
        kept = next((self.root / "cache").glob("wm_001-*.json"))
        kept.write_text('{"imageDirection": 0, "pict')
        assert self.files().world_map(1)["picture"] == "map/one.assetbundle"
        assert len(self.calls) == 2

    def partial(self, text):
        def world_map(bundle, target):
            self.calls.append(bundle)
            Path(target).write_text(text)
            return ""

        return world_map

    def test_a_map_read_before_its_picture_arrived_is_not_kept(self):
        # Game files still being copied: the map's own bundle is there, the picture's is not yet. The next
        # time the screen opens, the map is read again.
        partial = self.partial('{"imageDirection": 0, "picture": "", "levels": [{"level": 1}]}')
        assert self.files(convert=partial).world_map(1)["picture"] == ""
        assert list((self.root / "cache").glob("wm_001-*.json")) == []
        second_map._partial.clear()  # the screen opened again: a new process
        assert self.files().world_map(1)["picture"] == "map/one.assetbundle"
        assert len(self.calls) == 2

    def test_a_map_read_before_its_levels_arrived_is_not_kept(self):
        partial = self.partial('{"imageDirection": 0, "picture": "map/one.assetbundle", "levels": []}')
        self.files(convert=partial).world_map(1)
        assert list((self.root / "cache").glob("wm_001-*.json")) == []

    def test_a_map_with_a_part_missing_is_read_again_only_after_a_minute(self, monkeypatch):
        # The page asks every two seconds; the bundles are not gone through each time.
        partial = self.partial('{"imageDirection": 0, "picture": "", "levels": [{"level": 1}]}')
        now = [100.0]
        monkeypatch.setattr(second_map, "_clock", lambda: now[0])
        # A reader is made for each question the page asks.
        self.files(convert=partial).world_map(1)
        now[0] += 59
        assert self.files(convert=partial).world_map(1)["picture"] == ""
        assert len(self.calls) == 1
        now[0] += 2
        self.files(convert=partial).world_map(1)
        assert len(self.calls) == 2

    def test_no_bundle_no_map(self):
        assert self.files().world_map(2) is None

    def test_a_map_that_cannot_be_read(self):
        assert self.files(convert=lambda bundle, target: "no world map").world_map(1) is None

    def test_no_reader(self):
        assert second_map.Files(self.bundles, self.root / "cache", None, None).world_map(1) is None

    def test_picture_address_and_file(self):
        files = self.files()
        assert files.picture(1) == "/second/map/picture/1.png"
        assert files.picture_file(1).read_bytes() == b"png"

    def test_picture_bundle_missing(self):
        (self.bundles / "ui/world_map/map/one.assetbundle").unlink()
        files = self.files()
        assert files.picture(1) is None
        assert files.picture_file(1) is None

    def test_a_picture_outside_the_map_folder_is_not_served(self):
        def world_map(bundle, target):
            Path(target).write_text('{"imageDirection": 0, "picture": "../../secret.assetbundle", "levels": []}')
            return ""

        (self.bundles / "secret.assetbundle").write_bytes(b"x")
        assert self.files(convert=world_map).picture(1) is None
