#!/usr/bin/env python3
"""The second screen's map (second_map.py): where a chapter's start points, obelisks and pickups are on its map
picture, and which of them the save has reached or found. Needs the Android Python requirements."""
import contextlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
import second_map  # noqa: E402
import second_runtime  # noqa: E402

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
CREATE TABLE user_gimmick_sequences (user_id INTEGER NOT NULL, gimmick_sequence_schedule_id INTEGER NOT NULL,
    gimmick_sequence_id INTEGER NOT NULL, is_gimmick_sequence_cleared INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, gimmick_sequence_schedule_id, gimmick_sequence_id));
"""

# One season, one route, chapters 1 and 2 of two quests each, two scenes a quest (scenes 1 to 8 in play order).
TABLES = {
    "MainQuestRoute": [{"MainQuestRouteId": 1, "MainQuestSeasonId": 1, "SortOrder": 1}],
    "MainQuestSequenceGroup": [{"MainQuestSequenceGroupId": 10, "DifficultyType": 1, "MainQuestSequenceId": 10},
                               {"MainQuestSequenceGroupId": 20, "DifficultyType": 1, "MainQuestSequenceId": 20}],
    "MainQuestSequence": [{"MainQuestSequenceId": 10, "SortOrder": 1, "QuestId": 101}, {"MainQuestSequenceId": 10, "SortOrder": 2, "QuestId": 102},
                          {"MainQuestSequenceId": 20, "SortOrder": 1, "QuestId": 201}, {"MainQuestSequenceId": 20, "SortOrder": 2, "QuestId": 202}],
    "MainQuestChapter": [{"MainQuestChapterId": 1, "MainQuestRouteId": 1, "SortOrder": 1, "MainQuestSequenceGroupId": 10},
                         {"MainQuestChapterId": 2, "MainQuestRouteId": 1, "SortOrder": 2, "MainQuestSequenceGroupId": 20}],
    "QuestScene": [{"QuestSceneId": scene, "QuestId": quest, "SortOrder": scene}
                   for scene, quest in ((1, 101), (2, 101), (3, 102), (4, 102), (5, 201), (6, 201), (7, 202), (8, 202))],
    # Chapter 1: Hidden Stories (one icon), Fickle Black Birds (an icon of five) and a Lost Archive of another sequence.
    "Gimmick": [{"GimmickId": 9001, "GimmickType": 9, "GimmickOrnamentGroupId": 9001},
                {"GimmickId": 1001, "GimmickType": 1, "GimmickOrnamentGroupId": 1001},
                {"GimmickId": 10001, "GimmickType": 10, "GimmickOrnamentGroupId": 10001}],
    "GimmickOrnament": [
        {"GimmickOrnamentGroupId": 9001, "GimmickOrnamentIndex": 1, "Count": 1, "ChapterId": 1, "PositionX": 20.0, "PositionY": 0.0, "PositionZ": 30.0},
        {"GimmickOrnamentGroupId": 1001, "GimmickOrnamentIndex": 1, "Count": 5, "ChapterId": 1, "PositionX": -40.0, "PositionY": 0.0, "PositionZ": 10.0},
        {"GimmickOrnamentGroupId": 10001, "GimmickOrnamentIndex": 1, "Count": 1, "ChapterId": 1, "PositionX": 5.0, "PositionY": 0.0, "PositionZ": 5.0}],
    "GimmickGroup": [{"GimmickGroupId": 1, "GroupIndex": 1, "GimmickId": 9001}, {"GimmickGroupId": 2, "GroupIndex": 1, "GimmickId": 1001},
                     {"GimmickGroupId": 3, "GroupIndex": 1, "GimmickId": 10001}],
    "GimmickSequence": [{"GimmickSequenceId": 501, "GimmickGroupId": 1}, {"GimmickSequenceId": 502, "GimmickGroupId": 2},
                        {"GimmickSequenceId": 503, "GimmickGroupId": 3}],
}
MAPS = {
    1: {"orthographicSize": 100.0, "imageSize": [1024.0, 1024.0], "cameraPosition": [0.0, 500.0, 0.0], "imageDirection": 0,
        "picture": "map/one.assetbundle",
        "levels": [{"sceneId": 1, "startPoint": [0.0, 0.0, 0.0], "hasObelisk": False, "obeliskPoint": [0.0, 0.0, 0.0]},
                   {"sceneId": 3, "startPoint": [50.0, 0.0, -50.0], "hasObelisk": True, "obeliskPoint": [80.0, 0.0, 80.0]}]},
    2: {"orthographicSize": 100.0, "imageSize": [1024.0, 1024.0], "cameraPosition": [0.0, 500.0, 0.0], "imageDirection": 0,
        "picture": "map/two.assetbundle",
        "levels": [{"sceneId": 5, "startPoint": [10.0, 0.0, 10.0], "hasObelisk": False, "obeliskPoint": [0.0, 0.0, 0.0]},
                   {"sceneId": 7, "startPoint": [20.0, 0.0, 20.0], "hasObelisk": False, "obeliskPoint": [0.0, 0.0, 0.0]}]},
}
USER = 7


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


class Save(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.save = str(Path(folder.name) / "game.db")
        self.run_sql(SCHEMA, script=True)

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


class Projection(unittest.TestCase):
    def test_matches_the_games_own_map(self):
        for info, x, z, u, v in SEEN:
            with self.subTest(x=x, z=z):
                got = second_map.project(info, x, z)
                self.assertAlmostEqual(got[0], u, delta=0.01)
                self.assertAlmostEqual(got[1], v, delta=0.01)

    def test_a_picture_not_turned(self):
        # 1024 pixels show 200 units: 50 to the right is a quarter of the picture right of the middle, 50 north a quarter up.
        self.assertEqual(second_map.project(MAPS[1], 50.0, 50.0), (0.75, 0.25))

    def test_turn_for_the_page(self):
        # The game turns the picture counter-clockwise by quarter turns; the page turns its copy the same way.
        self.assertEqual([second_map.turn({"imageDirection": d}) for d in (0, 1, 2, 3)], [0, 270, 180, 90])


class Chapter(Save):
    def test_start_points_past_the_save_are_locked(self):
        self.at(current=3, head=3, cleared=(101,))
        self.assertEqual([(s["number"], s["locked"]) for s in self.state(1)["starts"]], [(1, False), (2, False)])
        self.assertEqual([(s["number"], s["locked"]) for s in self.state(2)["starts"]], [(1, True), (2, True)])

    def test_start_points_are_placed(self):
        self.at(current=3, head=3)
        second = self.state(1)["starts"][1]
        self.assertEqual((second["u"], second["v"]), (0.75, 0.75))
        self.assertEqual(self.state(1)["obelisks"], [{"u": 0.9, "v": 0.1}])

    def test_here_is_the_start_of_the_level_the_save_is_in(self):
        self.at(current=4, head=4, cleared=(101,))   # scene 4 is in the level that starts at scene 3
        self.assertEqual(self.state(1)["here"], {"u": 0.75, "v": 0.75})

    def test_here_is_nowhere_on_another_chapters_map(self):
        self.at(current=4, head=4, cleared=(101,))
        self.assertIsNone(self.state(2)["here"])

    def test_a_pickup_counts_what_was_found(self):
        self.holds(502)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 502, 502, 1001, 1, ?)", USER, 0b00111)
        (birds,) = self.state(1)["pickups"]
        self.assertEqual((birds["type"], birds["done"], birds["of"]), ("birds", 3, 5))
        self.assertEqual((birds["u"], birds["v"]), (0.3, 0.45))
        self.assertEqual(birds["name"], "Fickle Black Birds")

    def test_a_cleared_pickup_is_all_found(self):
        self.holds(501)
        self.run_sql("insert into user_gimmick_progress values (?, 501, 501, 9001, 1)", USER)
        (story,) = self.state(1)["pickups"]
        self.assertEqual((story["type"], story["done"], story["of"]), ("stories", 1, 1))

    def test_pickups_the_game_has_not_been_given_are_absent(self):
        # The server gives the game the sequences that are open (schedule begun, its quest cleared) and keeps
        # them in the save (user_gimmick_sequences); the map shows those and no others.
        self.holds(501)
        self.assertEqual([p["type"] for p in self.state(1)["pickups"]], ["stories"])
        self.assertEqual(self.state(2)["pickups"], [])

    def test_a_pickup_held_twice_is_shown_once(self):
        self.holds(502, schedule=1)
        self.holds(502, schedule=2)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 2, 502, 1001, 1, 1)", USER)
        (birds,) = self.state(1)["pickups"]
        self.assertEqual(birds["done"], 1)

    def test_picture_missing_keeps_the_icons(self):
        self.at(current=3, head=3)
        self.holds(501)
        got = self.state(1, files=Files(pictures=False))
        self.assertIsNone(got["picture"])
        self.assertEqual(len(got["starts"]), 2)
        self.assertEqual(len(got["pickups"]), 1)

    def test_no_map_for_the_chapter(self):
        got = self.state(1, files=Files(maps={}))
        self.assertEqual((got["picture"], got["starts"], got["obelisks"], got["pickups"], got["here"]), (None, [], [], [], None))

    def test_version_changes_only_with_what_is_shown(self):
        self.holds(502)
        first = self.state(1)["version"]
        self.assertEqual(self.state(1)["version"], first)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 502, 502, 1001, 1, 1)", USER)
        self.assertNotEqual(self.state(1)["version"], first)

    def test_the_picture_and_its_turn(self):
        got = self.state(1)
        self.assertEqual((got["picture"], got["turn"]), ("/second/map/picture/1.png", 0))


class Chapters(Save):
    def test_a_new_save_starts_in_the_first_chapter(self):
        got = second_map.chapters(TABLES, self.save, USER)
        self.assertEqual([(c["id"], c["reached"], c["current"]) for c in got], [(0, True, False), (1, True, True), (2, False, False)])
        self.state(1)   # and nothing raises
        self.state(2)

    def test_no_save_at_all(self):
        got = second_map.chapters(TABLES, str(Path(self.save).with_name("none.db")), USER)
        self.assertEqual([c["current"] for c in got], [False, True, False])
        self.assertEqual(second_map.chapter_state(TABLES, str(Path(self.save).with_name("none.db")), USER, 1, Files())["pickups"], [])

    def test_the_chapter_the_save_is_in(self):
        self.at(current=6, head=6, cleared=(101, 102))
        got = second_map.chapters(TABLES, self.save, USER)
        self.assertEqual([(c["id"], c["reached"], c["current"]) for c in got], [(0, True, False), (1, True, False), (2, True, True)])

    def test_chapters_behind_the_save_are_reached(self):
        # A save brought forward without its earlier quests marked cleared still has those chapters behind it.
        self.at(current=6, head=6)
        self.assertEqual([c["reached"] for c in second_map.chapters(TABLES, self.save, USER)], [True, True, True])

    def test_names(self):
        got = second_map.chapters(TABLES, self.save, USER, titles={2: {"name": "The Girl of Light"}})
        self.assertEqual([c["name"] for c in got], ["Mama's Room", "Chapter 1", "The Girl of Light"])
        self.assertEqual([c["group"] for c in got], [0, 1, 1])


class Routes(Save):
    def client(self):
        from fastapi.testclient import TestClient
        c = TestClient(second_runtime.create_app("token", "http://testserver"), follow_redirects=False)
        c.cookies.set("lunar_second", "token")
        return c

    def served(self, files=None):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(second_map, "_tables", lambda: TABLES))
        stack.enter_context(mock.patch.object(second_map, "_save", lambda: (self.save, USER)))
        stack.enter_context(mock.patch.object(second_map, "_files", lambda: files or Files()))
        return self.client()

    def test_state_of_the_chapter_the_save_is_in(self):
        self.at(current=6, head=6, cleared=(101, 102))
        got = self.served().get("/second/map/state").json()
        self.assertEqual(got["chapter"], 2)
        self.assertEqual([c["id"] for c in got["chapters"]], [0, 1, 2])
        self.assertEqual(len(got["starts"]), 2)

    def test_state_cache_reuses_story_and_save_read_and_invalidates_on_save_change(self):
        self.at(current=3, head=3)
        client = self.served()
        import android_story
        second_map._story_cache.clear()
        with mock.patch.object(second_map, "_read_uncached", wraps=second_map._read_uncached) as read, \
                mock.patch.object(android_story, "_build_story", wraps=android_story._build_story) as story:
            first = client.get("/second/map/state").json()
            second = client.get("/second/map/state").json()
            self.assertEqual(first, second)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(story.call_count, 1)
            self.run_sql("insert or replace into user_main_quest values (?, ?, ?)", USER, 6, 6)
            third = client.get("/second/map/state").json()
            self.assertEqual(read.call_count, 2)
            self.assertEqual(story.call_count, 2)
            self.assertNotEqual(first["chapter"], third["chapter"])

    def test_state_of_a_chosen_chapter(self):
        got = self.served().get("/second/map/state?chapter=1").json()
        self.assertEqual((got["chapter"], got["picture"]), (1, "/second/map/picture/1.png"))

    def test_a_chapter_that_is_not_one(self):
        self.assertEqual(self.served().get("/second/map/state?chapter=99").json()["chapter"], 1)
        self.assertEqual(self.served().get("/second/map/state?chapter=x").status_code, 422)

    def test_picture_not_there(self):
        self.assertEqual(self.served(Files(pictures=False)).get("/second/map/picture/1.png").status_code, 404)
        self.assertEqual(self.served().get("/second/map/picture/..%2F1.png").status_code, 404)


class Live(unittest.TestCase):
    """The place the game writes while the second screen is open (saves/map.now)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "map.now"

    def written(self, text):
        self.path.write_text(text)
        return second_map.live(self.path, 10_000)

    def test_reads_what_the_game_wrote(self):
        self.assertEqual(self.written('{"t":9000,"x":-42.5,"y":-5,"z":106,"yaw":270.0}'), {"x": -42.5, "z": 106.0, "yaw": 270.0})

    def test_a_place_with_no_facing_yet(self):
        self.assertEqual(self.written('{"t":9000,"x":1,"y":0,"z":2,"yaw":null}'), {"x": 1.0, "z": 2.0, "yaw": None})

    def test_older_than_three_seconds_is_not_given(self):
        self.assertIsNone(self.written('{"t":6999,"x":1,"y":0,"z":2,"yaw":0}'))
        self.assertIsNotNone(self.written('{"t":7000,"x":1,"y":0,"z":2,"yaw":0}'))

    def test_from_a_clock_ahead_of_ours_is_not_given(self):
        self.assertIsNone(self.written('{"t":13001,"x":1,"y":0,"z":2,"yaw":0}'))

    def test_no_file(self):
        self.assertIsNone(second_map.live(self.path, 10_000))

    def test_not_what_the_game_writes(self):
        for text in ("", "[]", "{", '{"t":9000}', '{"t":true,"x":1,"z":2}', '{"t":9000,"x":"1","z":2,"yaw":0}',
                     '{"t":9000,"x":1e999,"z":2,"yaw":0}', '{"t":9000,"x":1,"z":2,"yaw":"north"}', '{"t":9000,"x":true,"z":2}'):
            self.assertIsNone(self.written(text), text)


class LivePlace(Save):
    """Where that place is on the map shown."""

    def placed(self, chapter=1, values=None, files=None):
        return second_map.live_place(TABLES, self.save, USER, chapter, files or Files(), values or {"x": 50.0, "z": -50.0, "yaw": 0.0})

    def test_on_the_chapter_the_save_is_in(self):
        self.at(current=3, head=3)
        self.assertEqual(self.placed(), {"u": 0.75, "v": 0.75, "turn": 0})

    def test_is_where_the_level_start_of_the_same_place_is(self):
        self.at(current=3, head=3)
        here = self.placed()
        start = self.state()["starts"][1]
        self.assertEqual((here["u"], here["v"]), (start["u"], start["v"]))

    def test_facing_east_points_right(self):
        self.at(current=3, head=3)
        self.assertEqual(self.placed(values={"x": 0.0, "z": 0.0, "yaw": 90.0})["turn"], 90)

    def test_facing_on_a_picture_shown_turned(self):
        self.at(current=3, head=3)
        turned = {1: dict(MAPS[1], imageDirection=2)}
        self.assertEqual(self.placed(values={"x": 0.0, "z": 0.0, "yaw": 0.0}, files=Files(turned))["turn"], 180)
        quarter = {1: dict(MAPS[1], imageDirection=1)}
        self.assertEqual(self.placed(values={"x": 0.0, "z": 0.0, "yaw": 0.0}, files=Files(quarter))["turn"], 270)

    def test_no_facing_known(self):
        self.at(current=3, head=3)
        self.assertIsNone(self.placed(values={"x": 0.0, "z": 0.0, "yaw": None})["turn"])

    def test_not_on_another_chapters_map(self):
        self.at(current=3, head=3)
        self.assertIsNone(self.placed(chapter=2))

    def test_nothing_read(self):
        self.at(current=3, head=3)
        self.assertIsNone(second_map.live_place(TABLES, self.save, USER, 1, Files(), None))

    def test_a_place_off_the_picture_is_not_shown(self):
        self.at(current=3, head=3)
        self.assertIsNone(self.placed(values={"x": 500.0, "z": 0.0, "yaw": 0.0}))

    def test_no_map_for_the_chapter(self):
        self.at(current=3, head=3)
        self.assertIsNone(self.placed(files=Files({})))

    def test_in_mamas_room_it_is_on_that_map_only(self):
        self.at(current=3, head=3)
        self.run_sql("CREATE TABLE user_portal_cage (user_id INTEGER PRIMARY KEY, is_current_progress INTEGER NOT NULL DEFAULT 0)")
        self.run_sql("insert into user_portal_cage values (?, 1)", USER)
        room = {**MAPS, 0: dict(MAPS[1])}
        self.assertIsNone(self.placed(files=Files(room)))
        self.assertEqual(self.placed(chapter=0, files=Files(room))["u"], 0.75)

    def test_out_of_mamas_room_it_is_not_on_that_map(self):
        self.at(current=3, head=3)
        self.run_sql("CREATE TABLE user_portal_cage (user_id INTEGER PRIMARY KEY, is_current_progress INTEGER NOT NULL DEFAULT 0)")
        self.run_sql("insert into user_portal_cage values (?, 0)", USER)
        self.assertIsNone(self.placed(chapter=0, files=Files({**MAPS, 0: dict(MAPS[1])})))
        self.assertIsNotNone(self.placed())


class LiveRoute(Routes):
    def asked(self, text, chapter=1):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "map.now"
        if text is not None:
            path.write_text(text)
        with mock.patch.object(second_map, "_live_path", lambda: path), mock.patch.object(second_map, "_now_ms", lambda: 10_000):
            return self.served().get(f"/second/map/live?chapter={chapter}")

    def test_the_place_on_the_map_shown(self):
        self.at(current=3, head=3)
        self.assertEqual(self.asked('{"t":9500,"x":50,"y":0,"z":-50,"yaw":90}').json(), {"here": {"u": 0.75, "v": 0.75, "turn": 90}})

    def test_nothing_written(self):
        self.at(current=3, head=3)
        self.assertEqual(self.asked(None).json(), {"here": None})

    def test_old_values(self):
        self.at(current=3, head=3)
        self.assertEqual(self.asked('{"t":1,"x":50,"y":0,"z":-50,"yaw":90}').json(), {"here": None})

    def test_another_chapter(self):
        self.at(current=3, head=3)
        self.assertEqual(self.asked('{"t":9500,"x":50,"y":0,"z":-50,"yaw":90}', chapter=2).json(), {"here": None})

    def test_is_not_kept_by_the_browser(self):
        self.assertIn("no-store", self.asked(None).headers.get("cache-control", ""))


class Notices(Save):
    """What is left to find, by chapter and kind, as the game's Notifications list tells it."""

    def notices(self):
        return second_map.notices(TABLES, self.save, USER, {1: {"name": "The Dawn"}})

    def test_one_line_for_each_kind_left_in_a_chapter(self):
        self.at(current=3, head=3)
        self.holds(501), self.holds(502)
        self.assertEqual(self.notices(), [
            {"chapter": 1, "name": "The Dawn", "kind": "birds", "text": second_map.t("pods.second.map.notice.birds"), "left": 1},
            {"chapter": 1, "name": "The Dawn", "kind": "stories", "text": second_map.t("pods.second.map.notice.stories"), "left": 1}])

    def test_found_ones_are_not_listed(self):
        self.at(current=3, head=3)
        self.holds(501), self.holds(502)
        self.run_sql("insert into user_gimmick_progress values (?, 501, 501, 9001, 1)", USER)
        self.assertEqual([n["kind"] for n in self.notices()], ["birds"])

    def test_a_pickup_of_several_counts_once_until_all_are_found(self):
        self.at(current=3, head=3)
        self.holds(502)
        self.run_sql("insert into user_gimmick_ornament_progress values (?, 502, 502, 1001, 1, 7)", USER)
        self.assertEqual([(n["kind"], n["left"]) for n in self.notices()], [("birds", 1)])
        self.run_sql("update user_gimmick_ornament_progress set progress_value_bit = 31")
        self.assertEqual(self.notices(), [])

    def test_the_chapter_the_save_is_in_comes_first(self):
        # The game's own list is about the chapter the player is in.
        tables = dict(TABLES, GimmickOrnament=TABLES["GimmickOrnament"][:1] + [dict(TABLES["GimmickOrnament"][1], ChapterId=2)])
        self.holds(501), self.holds(502)
        self.at(current=3, head=6, cleared=(101, 102))
        self.assertEqual([n["chapter"] for n in second_map.notices(tables, self.save, USER, {})], [1, 2])
        self.at(current=6, head=6, cleared=(101, 102))
        self.assertEqual([n["chapter"] for n in second_map.notices(tables, self.save, USER, {})], [2, 1])

    def test_nothing_held_nothing_listed(self):
        self.at(current=3, head=3)
        self.assertEqual(self.notices(), [])

    def test_chapters_ahead_of_the_save_are_not_listed(self):
        tables = dict(TABLES, GimmickOrnament=[dict(row, ChapterId=2) for row in TABLES["GimmickOrnament"]])
        self.at(current=3, head=3)
        self.holds(501)
        self.assertEqual(second_map.notices(tables, self.save, USER, {}), [])
        self.at(current=6, head=6, cleared=(101, 102))
        self.assertEqual([n["chapter"] for n in second_map.notices(tables, self.save, USER, {})], [2])

    def test_a_chapter_with_no_title_has_its_number(self):
        self.at(current=3, head=3)
        self.holds(501)
        self.assertEqual(second_map.notices(TABLES, self.save, USER, {})[0]["name"], second_map.t("pods.story.chapter_n", n=1))

    def test_each_chapter_says_how_many_are_left(self):
        self.at(current=3, head=3)
        self.holds(501), self.holds(502)
        self.assertEqual([(c["id"], c["left"]) for c in second_map.chapters(TABLES, self.save, USER)], [(0, 0), (1, 2), (2, 0)])

    def test_the_state_carries_the_notices(self):
        self.at(current=3, head=3)
        self.holds(501)
        got = Routes.served(self).get("/second/map/state").json()
        self.assertEqual([(n["chapter"], n["kind"]) for n in got["notices"]], [(1, "stories")])

    client = Routes.client


class GameFiles(unittest.TestCase):
    """second_map.Files: the chapter's map read once by the native library, and kept."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bundles = self.root / "assetbundle"
        (self.bundles / "ui/world_map/map").mkdir(parents=True)
        (self.bundles / "ui/world_map/map/wm_map_001.assetbundle").write_bytes(b"map")
        (self.bundles / "ui/world_map/map/one.assetbundle").write_bytes(b"picture")
        self.calls = []
        getattr(second_map, "_partial", {}).clear()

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
        self.assertEqual(files.world_map(1)["picture"], "map/one.assetbundle")
        self.assertEqual(self.files().world_map(1)["picture"], "map/one.assetbundle")
        self.assertEqual(len(self.calls), 1)

    def test_reads_again_when_the_bundle_changes(self):
        self.files().world_map(1)
        (self.bundles / "ui/world_map/map/wm_map_001.assetbundle").write_bytes(b"another map")
        self.files().world_map(1)
        self.assertEqual(len(self.calls), 2)

    def test_a_file_cut_off_while_it_was_written_is_read_again(self):
        # The screen's process ends when the screen closes; a file half written then must not stay for good.
        self.files().world_map(1)
        kept = next((self.root / "cache").glob("wm_001-*.json"))
        kept.write_text('{"imageDirection": 0, "pict')
        self.assertEqual(self.files().world_map(1)["picture"], "map/one.assetbundle")
        self.assertEqual(len(self.calls), 2)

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
        self.assertEqual(self.files(convert=partial).world_map(1)["picture"], "")
        self.assertEqual(list((self.root / "cache").glob("wm_001-*.json")), [])
        second_map._partial.clear()   # the screen opened again: a new process
        self.assertEqual(self.files().world_map(1)["picture"], "map/one.assetbundle")
        self.assertEqual(len(self.calls), 2)

    def test_a_map_read_before_its_levels_arrived_is_not_kept(self):
        partial = self.partial('{"imageDirection": 0, "picture": "map/one.assetbundle", "levels": []}')
        self.files(convert=partial).world_map(1)
        self.assertEqual(list((self.root / "cache").glob("wm_001-*.json")), [])

    def test_a_map_with_a_part_missing_is_read_again_only_after_a_minute(self):
        # The page asks every two seconds; the bundles are not gone through each time.
        partial = self.partial('{"imageDirection": 0, "picture": "", "levels": [{"level": 1}]}')
        now = [100.0]
        with mock.patch.object(second_map, "_clock", lambda: now[0]):
            # A reader is made for each question the page asks.
            self.files(convert=partial).world_map(1)
            now[0] += 59
            self.assertEqual(self.files(convert=partial).world_map(1)["picture"], "")
            self.assertEqual(len(self.calls), 1)
            now[0] += 2
            self.files(convert=partial).world_map(1)
            self.assertEqual(len(self.calls), 2)

    def test_no_bundle_no_map(self):
        self.assertIsNone(self.files().world_map(2))

    def test_a_map_that_cannot_be_read(self):
        self.assertIsNone(self.files(convert=lambda bundle, target: "no world map").world_map(1))

    def test_unreadable_kept_map_is_left_but_malformed_json_is_removed(self):
        cache = self.root / "cache"
        cache.mkdir()
        kept = cache / "wm_001-kept.json"
        kept.write_text('{"imageDirection": 0, "picture": "map/one.assetbundle", "levels": [{"level": 1}]}')
        with mock.patch.object(Path, "open", side_effect=PermissionError("transient read failure")):
            self.assertIsNone(second_map.Files._kept(kept))
        self.assertTrue(kept.exists())
        kept.write_text('{"imageDirection": 0, "pict')
        self.assertIsNone(second_map.Files._kept(kept))
        self.assertFalse(kept.exists())

    def test_no_reader(self):
        self.assertIsNone(second_map.Files(self.bundles, self.root / "cache", None, None).world_map(1))

    def test_picture_address_and_file(self):
        files = self.files()
        self.assertEqual(files.picture(1), "/second/map/picture/1.png")
        self.assertEqual(files.picture_file(1).read_bytes(), b"png")

    def test_picture_bundle_missing(self):
        (self.bundles / "ui/world_map/map/one.assetbundle").unlink()
        files = self.files()
        self.assertIsNone(files.picture(1))
        self.assertIsNone(files.picture_file(1))

    def test_a_picture_outside_the_map_folder_is_not_served(self):
        def world_map(bundle, target):
            Path(target).write_text('{"imageDirection": 0, "picture": "../../secret.assetbundle", "levels": []}')
            return ""
        (self.bundles / "secret.assetbundle").write_bytes(b"x")
        self.assertIsNone(self.files(convert=world_map).picture(1))


if __name__ == "__main__":
    unittest.main()
