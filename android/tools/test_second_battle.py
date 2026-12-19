#!/usr/bin/env python3
"""The second screen's battle data (second_battle.py): the live values the game writes during a fight, which
fight the save is in, and the quest's card. Needs the Android Python requirements."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
import second_battle  # noqa: E402
import second_runtime  # noqa: E402
from deckbuilder.tables import Tables  # noqa: E402

SCHEMA = """
create table user_battle (user_id integer primary key, is_active integer not null default 0);
create table user_main_quest (user_id integer primary key, progress_quest_scene_id integer default 0);
create table user_quests (user_id integer, quest_id integer, quest_state_type integer default 0, user_deck_number integer default 0,
    latest_start_datetime integer default 0, clear_count integer default 0, primary key (user_id, quest_id));
create table user_quest_missions (user_id integer, quest_id integer, quest_mission_id integer, is_clear integer default 0,
    primary key (user_id, quest_id, quest_mission_id));
create table user_event_quest (user_id integer primary key, current_quest_id integer default 0);
create table user_extra_quest (user_id integer primary key, current_quest_id integer default 0);
create table user_big_hunt_state (user_id integer primary key, current_big_hunt_quest_id integer default 0, deck_type integer default 0,
    deck_number integer default 0, latest_version integer default 0);
create table user_bunker_ext (user_id integer primary key, data text not null default '{}');
create table user_decks (user_id integer, deck_type integer, user_deck_number integer, user_deck_character_uuid01 text default '',
    user_deck_character_uuid02 text default '', user_deck_character_uuid03 text default '');
create table user_deck_characters (user_id integer, user_deck_character_uuid text, user_costume_uuid text default '',
    main_user_weapon_uuid text default '', user_companion_uuid text default '', user_thought_uuid text default '');
create table user_deck_sub_weapons (user_id integer, user_deck_character_uuid text, ordinal integer, user_weapon_uuid text);
create table user_deck_parts (user_id integer, user_deck_character_uuid text, ordinal integer, user_parts_uuid text);
create table user_costume_lottery_effects (user_id integer, user_costume_uuid text, slot_number integer, odds_number integer);
create table user_costumes (user_id integer, user_costume_uuid text, costume_id integer);
create table user_weapons (user_id integer, user_weapon_uuid text, weapon_id integer);
create table user_companions (user_id integer, user_companion_uuid text, companion_id integer);
create table user_parts (user_id integer, user_parts_uuid text, parts_id integer);
create table user_thoughts (user_id integer, user_thought_uuid text, thought_id integer);
"""

# One story quest of two waves (a fire puppet, then a dark boss with the puppet), an event quest and a Subjugation one.
TABLES = {
    "Quest": [
        {"QuestId": 305, "QuestMissionGroupId": 305, "QuestFirstClearRewardGroupId": 10101, "QuestPickupRewardGroupId": 305},
        {"QuestId": 200123, "QuestMissionGroupId": 0, "QuestFirstClearRewardGroupId": 0, "QuestPickupRewardGroupId": 0},
        {"QuestId": 500001, "QuestMissionGroupId": 0, "QuestFirstClearRewardGroupId": 0, "QuestPickupRewardGroupId": 0}],
    "EventQuestSequence": [{"EventQuestSequenceId": 1, "SortOrder": 1, "QuestId": 200123}],
    "BigHuntQuest": [{"BigHuntQuestId": 7, "QuestId": 500001}],
    "QuestMissionGroup": [
        {"QuestMissionGroupId": 305, "SortOrder": 2, "QuestMissionId": 2},
        {"QuestMissionGroupId": 305, "SortOrder": 1, "QuestMissionId": 21001},
        {"QuestMissionGroupId": 305, "SortOrder": 3, "QuestMissionId": 501},
        {"QuestMissionGroupId": 305, "SortOrder": 4, "QuestMissionId": 401},
        {"QuestMissionGroupId": 305, "SortOrder": 5, "QuestMissionId": 6101},
        {"QuestMissionGroupId": 305, "SortOrder": 6, "QuestMissionId": 1001},
        {"QuestMissionGroupId": 305, "SortOrder": 7, "QuestMissionId": 77},
        {"QuestMissionGroupId": 305, "SortOrder": 9, "QuestMissionId": 1}],
    "QuestMission": [
        {"QuestMissionId": 1, "QuestMissionConditionType": 9999, "ConditionValue": 0, "QuestMissionConditionValueGroupId": 0},
        {"QuestMissionId": 2, "QuestMissionConditionType": 1, "ConditionValue": 0, "QuestMissionConditionValueGroupId": 0},
        {"QuestMissionId": 21001, "QuestMissionConditionType": 7, "ConditionValue": 2, "QuestMissionConditionValueGroupId": 0},
        {"QuestMissionId": 501, "QuestMissionConditionType": 5, "ConditionValue": 3, "QuestMissionConditionValueGroupId": 0},
        {"QuestMissionId": 401, "QuestMissionConditionType": 4, "ConditionValue": 1008, "QuestMissionConditionValueGroupId": 0},
        {"QuestMissionId": 6101, "QuestMissionConditionType": 61, "ConditionValue": 0, "QuestMissionConditionValueGroupId": 10101},
        {"QuestMissionId": 1001, "QuestMissionConditionType": 10, "ConditionValue": 3, "QuestMissionConditionValueGroupId": 0},
        {"QuestMissionId": 77, "QuestMissionConditionType": 777, "ConditionValue": 4, "QuestMissionConditionValueGroupId": 0}],
    "QuestMissionConditionValueGroup": [
        {"QuestMissionConditionValueGroupId": 10101, "SortOrder": 2, "ConditionValue": 1009},
        {"QuestMissionConditionValueGroupId": 10101, "SortOrder": 1, "ConditionValue": 1008}],
    "QuestScene": [{"QuestSceneId": 616, "QuestId": 305, "SortOrder": 2}, {"QuestSceneId": 615, "QuestId": 305, "SortOrder": 1},
                   {"QuestSceneId": 5001, "QuestId": 500001, "SortOrder": 1}],
    "QuestSceneBattle": [{"QuestSceneId": 615, "BattleGroupId": 9}, {"QuestSceneId": 5001, "BattleGroupId": 9}],
    "BattleGroup": [{"BattleGroupId": 9, "WaveNumber": 2, "BattleId": 92}, {"BattleGroupId": 9, "WaveNumber": 1, "BattleId": 91}],
    "Battle": [{"BattleId": 91, "BattleNpcId": 7, "DeckType": 1, "BattleNpcDeckNumber": 1},
               {"BattleId": 92, "BattleNpcId": 7, "DeckType": 1, "BattleNpcDeckNumber": 2}],
    "BattleNpcDeck": [
        {"BattleNpcId": 7, "DeckType": 1, "BattleNpcDeckNumber": 1, "BattleNpcDeckCharacterUuid01": "a", "BattleNpcDeckCharacterUuid02": "",
         "BattleNpcDeckCharacterUuid03": ""},
        {"BattleNpcId": 7, "DeckType": 1, "BattleNpcDeckNumber": 2, "BattleNpcDeckCharacterUuid01": "b", "BattleNpcDeckCharacterUuid02": "a",
         "BattleNpcDeckCharacterUuid03": "gone"}],
    "BattleNpcDeckCharacter": [
        {"BattleNpcId": 7, "BattleNpcDeckCharacterUuid": "a", "BattleNpcCostumeUuid": "ca", "MainBattleNpcWeaponUuid": "wa"},
        {"BattleNpcId": 7, "BattleNpcDeckCharacterUuid": "b", "BattleNpcCostumeUuid": "cb", "MainBattleNpcWeaponUuid": "wb"}],
    "BattleNpcDeckCharacterType": [{"BattleNpcId": 7, "BattleNpcDeckCharacterUuid": "a", "BattleEnemyType": 1},
                                   {"BattleNpcId": 7, "BattleNpcDeckCharacterUuid": "b", "BattleEnemyType": 2}],
    "BattleNpcCostume": [{"BattleNpcId": 7, "BattleNpcCostumeUuid": "ca", "CostumeId": 103270576},
                         {"BattleNpcId": 7, "BattleNpcCostumeUuid": "cb", "CostumeId": 104000502}],
    "BattleNpcWeapon": [{"BattleNpcId": 7, "BattleNpcWeaponUuid": "wa", "WeaponId": 9001},
                        {"BattleNpcId": 7, "BattleNpcWeaponUuid": "wb", "WeaponId": 9002}],
    "Weapon": [{"WeaponId": 9001, "AttributeType": 2}, {"WeaponId": 9002, "AttributeType": 1}, {"WeaponId": 100001, "AttributeType": 3}],
    "QuestFirstClearRewardGroup": [
        {"QuestFirstClearRewardGroupId": 10101, "SortOrder": 2, "PossessionType": 5, "PossessionId": 100001, "Count": 3},
        {"QuestFirstClearRewardGroupId": 10101, "SortOrder": 1, "PossessionType": 12, "PossessionId": 0, "Count": 100}],
    "QuestPickupRewardGroup": [{"QuestPickupRewardGroupId": 305, "SortOrder": 1, "BattleDropRewardId": 5401},
                               {"QuestPickupRewardGroupId": 305, "SortOrder": 2, "BattleDropRewardId": 404}],
    "BattleDropReward": [{"BattleDropRewardId": 5401, "PossessionType": 5, "PossessionId": 100002, "Count": 2}],
}
NAMES = {
    "quests": [{"id": 305, "name": "Quest 1"}, {"id": 200123, "name": "Quest 3"}],
    "quest_missions": [
        {"id": 1, "name": "Clear all missions"}, {"id": 2, "name": "Clear with {0} or fewer incapacitations"},
        {"id": 21001, "name": "Clear using weapon skills {0} time(s)"}, {"id": 501, "name": "Clear with a {0}-affinity main weapon"},
        {"id": 401, "name": "Clear with {0} in your loadout"}, {"id": 6101, "name": "Clear with {0} in your loadout"},
        {"id": 1001, "name": "Clear with any character whose preferred weapon is: {0}"}, {"id": 77, "name": "Do the {0} thing"}],
    "costumes": [{"id": 103270576, "name": "Mage Puppet: Fire"}, {"id": 104000502, "name": "Sea Creature Type: Dark"},
                 {"id": 20001, "name": "Abyssal", "character_name": "Rion"}, {"id": 30001, "name": "Divergent", "character_name": "2B"}],
    "characters": [{"id": 1008, "name": "Rion"}, {"id": 1009, "name": "Dimos"}],
    "materials": [{"id": 100001, "name": "Stone"}, {"id": 100002, "name": "Leaf"}],
    "weapons": [{"id": 100001, "name": "Iron Pipe"}],
}


class Case(unittest.TestCase):
    """A made-up save and the game's tables, in a folder of their own."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.root = root
        (root / "master").mkdir()
        (root / "names").mkdir()
        for name, rows in TABLES.items():
            (root / "master" / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        for kind, records in NAMES.items():
            (root / "names" / f"{kind}.json").write_text(json.dumps({"records": [dict(r, name_found=True) for r in records]}))
        self.tables = Tables(root / "master", root / "names")
        self.save = str(root / "game.db")
        self.live_path = root / "battle.now"
        self.db = sqlite3.connect(self.save)
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.run_sql("insert into user_battle values (1, 0)", "insert into user_main_quest values (1, 0)", "insert into user_event_quest values (1, 0)",
                     "insert into user_extra_quest values (1, 0)", "insert into user_big_hunt_state values (1, 0, 0, 0, 0)")

    def run_sql(self, *statements):
        for sql in statements:
            self.db.execute(sql)
        self.db.commit()

    def ext(self, data):
        self.run_sql("delete from user_bunker_ext")
        self.db.execute("insert into user_bunker_ext values (1, ?)", (json.dumps(data),))
        self.db.commit()

    def quest(self, quest, state=1, deck=1, started=1000):
        self.db.execute("insert or replace into user_quests (user_id, quest_id, quest_state_type, user_deck_number, latest_start_datetime)"
                        " values (1, ?, ?, ?, ?)", (quest, state, deck, started))
        self.db.commit()

    def write_live(self, t, **more):
        self.live_path.write_text(json.dumps({"t": t, "wave": 1, "waves": 1, "end": 0, "paused": False, "party": [], "enemies": [], **more}))

    def current(self):
        return second_battle.current(self.save, 1)

    def card(self, current=None):
        return second_battle.card(self.tables, self.save, 1, current or self.current())


class Live(Case):
    def test_fresh_values_are_given(self):
        self.write_live(10_000, wave=2)
        self.assertEqual(second_battle.live(self.live_path, 12_999)["wave"], 2)

    def test_values_older_than_three_seconds_are_not(self):
        self.write_live(10_000)
        self.assertIsNotNone(second_battle.live(self.live_path, 13_000))
        self.assertIsNone(second_battle.live(self.live_path, 13_001))

    def test_no_file(self):
        self.assertIsNone(second_battle.live(self.live_path, 0))

    def test_garbage(self):
        for text in (b"\xff\xfe\x00garbage", b"", b"[1, 2]", b'{"wave": 1}', b'{"t": "soon"}', b'{"t": 5, "party": 3, "enemies": []}', b'{"t": 5'):
            self.live_path.write_bytes(text)
            self.assertIsNone(second_battle.live(self.live_path, 5), text)

    def test_a_clock_set_back_does_not_keep_old_values(self):
        # Written "in the future" by more than the three seconds: the device's clock was changed; not shown.
        self.write_live(20_000)
        self.assertIsNone(second_battle.live(self.live_path, 10_000))
        self.assertIsNotNone(second_battle.live(self.live_path, 19_000))


class Current(Case):
    def test_nothing_running(self):
        self.quest(305, state=2)
        self.assertIsNone(self.current())

    def test_no_save(self):
        self.assertIsNone(second_battle.current(self.save + ".missing", 1))
        self.assertIsNone(second_battle.current(self.save, None))

    def test_the_quest_in_play(self):
        self.quest(305, deck=4)
        self.assertEqual(self.current(), {"kind": "main", "quest_id": 305, "deck_type": 1, "deck_number": 4, "fighting": False})

    def test_the_quest_started_last_wins(self):
        self.quest(305, started=1000)
        self.quest(200123, started=2000)
        self.assertEqual(self.current()["quest_id"], 200123)
        self.quest(305, started=3000)
        self.assertEqual(self.current()["quest_id"], 305)

    def test_an_event_quest(self):
        self.quest(200123)
        self.run_sql("update user_event_quest set current_quest_id = 200123")
        self.assertEqual(self.current()["kind"], "event")

    def test_an_extra_quest(self):
        self.quest(81)
        self.run_sql("update user_extra_quest set current_quest_id = 81")
        self.assertEqual(self.current()["kind"], "extra")

    def test_the_deck_the_waves_are_fought_with(self):
        # The server notes the deck of the waves fought; before the first wave the quest's own row has it.
        self.quest(305, deck=4)
        self.run_sql("update user_battle set is_active = 1")
        self.ext({"quest": {"battle": {"deckType": 1, "deckNumber": 9}}})
        self.assertEqual((self.current()["deck_type"], self.current()["deck_number"]), (1, 9))
        self.ext({"quest": {"battle": {}}})
        self.assertEqual((self.current()["deck_type"], self.current()["deck_number"]), (1, 4))
        self.ext({"quest": "broken"})
        self.assertEqual(self.current()["deck_number"], 4)

    def test_fighting(self):
        self.quest(305)
        self.assertFalse(self.current()["fighting"])
        self.run_sql("update user_battle set is_active = 1")
        self.assertTrue(self.current()["fighting"])

    def test_a_subjugation_battle(self):
        self.run_sql("update user_big_hunt_state set current_big_hunt_quest_id = 7, deck_type = 3, deck_number = 2",
                     "update user_battle set is_active = 1")
        self.assertEqual(self.current(), {"kind": "bighunt", "quest_id": None, "big_hunt_quest_id": 7, "deck_type": 3, "deck_number": 2,
                                          "fighting": True})

    def test_an_arena_battle(self):
        self.quest(305)  # the story quest stays in play while the Arena is visited
        self.run_sql("update user_battle set is_active = 1")
        self.ext({"pvp": {"opponent": 9000001, "battleDeck": {"power": 5, "costumes": [30001, 0, 0]}}, "quest": {"battle": {"deckType": 2, "deckNumber": 3}}})
        self.assertEqual(self.current(), {"kind": "arena", "quest_id": None, "deck_type": 2, "deck_number": 3, "fighting": True,
                                          "opponent": [30001]})

    ARENA_NOTE = {"opponent": 9000001, "battleDeck": {"power": 5, "costumes": [30001, 0, 0]}}

    def test_an_arena_note_left_behind_does_not_place_a_quests_fight(self):
        # The game closed in an Arena fight: the opponent stays noted. The fight under way is the one whose deck
        # the server noted at its wave's start (the Arena's decks are type 2).
        self.quest(305, deck=4)
        self.run_sql("update user_battle set is_active = 1")
        self.ext({"pvp": self.ARENA_NOTE, "quest": {"battle": {"deckType": 1, "deckNumber": 4}}})
        self.assertEqual(self.current(), {"kind": "main", "quest_id": 305, "deck_type": 1, "deck_number": 4, "fighting": True})

    def test_an_arena_note_left_behind_before_the_quests_first_wave(self):
        self.quest(305, deck=4)
        self.run_sql("update user_battle set is_active = 1")   # left on too
        self.ext({"pvp": self.ARENA_NOTE})
        self.assertEqual(self.current()["kind"], "main")

    def test_an_arena_deck_note_is_not_a_quests_deck(self):
        # The flag and the deck note left by an Arena fight that was settled: a quest shows its own deck.
        self.quest(305, deck=4)
        self.run_sql("update user_battle set is_active = 1")
        self.ext({"quest": {"battle": {"deckType": 2, "deckNumber": 9}}})
        self.assertEqual(self.current(), {"kind": "main", "quest_id": 305, "deck_type": 1, "deck_number": 4, "fighting": True})

    def test_a_subjugation_left_behind_gives_way_to_a_quest_started_later(self):
        self.run_sql("update user_big_hunt_state set current_big_hunt_quest_id = 7, deck_type = 3, deck_number = 2, latest_version = 1000")
        self.quest(305, started=5000)
        self.assertEqual(self.current()["kind"], "main")

    def test_a_subjugation_started_after_the_quest_in_play(self):
        self.run_sql("update user_big_hunt_state set current_big_hunt_quest_id = 7, deck_type = 3, deck_number = 2, latest_version = 9000")
        self.quest(305, started=5000)
        self.assertEqual(self.current()["kind"], "bighunt")

    def test_the_battle_flag_alone_places_nothing(self):
        # The server leaves the flag on when a fight is quit or the game is closed in one: with no quest in play
        # it says nothing.
        self.run_sql("update user_battle set is_active = 1")
        self.assertIsNone(self.current())

    def test_a_cleared_quest_fought_again(self):
        # The game leaves a cleared quest cleared while it is played again and keeps the scene it is at
        # (user_main_quest): the quest is the one started last.
        self.run_sql("insert into user_quests values (1, 305, 2, 3, 5000, 1)", "insert into user_quests values (1, 306, 2, 1, 4000, 1)",
                     "update user_main_quest set progress_quest_scene_id = 77", "update user_battle set is_active = 1")
        self.assertEqual(self.current(), {"kind": "main", "quest_id": 305, "deck_type": 1, "deck_number": 3, "fighting": True})

    def test_a_cleared_quest_that_was_quit_is_not_in_play(self):
        self.run_sql("insert into user_quests values (1, 305, 2, 3, 5000, 1)", "update user_battle set is_active = 1")
        self.assertIsNone(self.current())

    def test_a_save_without_the_scene_table(self):
        self.run_sql("insert into user_quests values (1, 305, 2, 3, 5000, 1)", "drop table user_main_quest", "update user_battle set is_active = 1")
        self.assertIsNone(self.current())

    def test_another_players_rows_are_not_read(self):
        self.db.execute("insert into user_quests (user_id, quest_id, quest_state_type) values (2, 305, 1)")
        self.db.commit()
        self.assertIsNone(self.current())


class Card(Case):
    def setUp(self):
        super().setUp()
        self.quest(305)

    def test_name_and_kind(self):
        card = self.card()
        self.assertEqual((card["name"], card["kind"]), ("Quest 1", "main"))

    def test_missions_in_the_games_order_with_what_is_done(self):
        self.run_sql("insert into user_quest_missions values (1, 305, 21001, 1)", "insert into user_quest_missions values (1, 305, 2, 0)")
        self.assertEqual(self.card()["missions"][:2], [
            {"text": "Clear using weapon skills 2 time(s)", "done": True},
            {"text": "Clear with no members incapacitated", "done": False}])

    def test_mission_values(self):
        texts = [m["text"] for m in self.card()["missions"]]
        self.assertEqual(texts[2:], [
            "Clear with a Light-affinity main weapon",
            "Clear with Rion in your loadout",
            "Clear with Rion or Dimos in your loadout",
            "Clear with any character whose preferred weapon is: Large Sword",
            "Do the 4 thing"])

    def test_the_mission_for_all_missions_is_not_listed(self):
        self.assertNotIn("Clear all missions", [m["text"] for m in self.card()["missions"]])

    def test_a_mission_without_its_text_is_left_out(self):
        (self.tables.names_dir / "quest_missions.json").write_text(json.dumps({"records": []}))
        self.assertNotIn("missions", self.card())

    def test_waves(self):
        self.assertEqual(self.card()["waves"], [
            [{"name": "Mage Puppet: Fire", "boss": False, "element": "fire", "element_name": "Fire", "weak_to": "water", "weak_name": "Water"}],
            [{"name": "Sea Creature Type: Dark", "boss": True, "element": "dark", "element_name": "Dark", "weak_to": "light", "weak_name": "Light"},
             {"name": "Mage Puppet: Fire", "boss": False, "element": "fire", "element_name": "Fire", "weak_to": "water", "weak_name": "Water"}]])

    def test_weak_to_is_what_the_simulator_says_beats_it(self):
        # The simulator's ADV, read from its source: importing it needs the simulator's whole data.
        import ast
        source = (Path(second_battle.__file__).parent / "deckbuilder/sim/rules.py").read_text()
        adv = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                   if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "ADV")
        beats = {defender: attacker for (attacker, defender), factor in adv.items() if factor > 1}
        self.assertEqual(second_battle.WEAK_TO, beats)
        self.assertEqual(set(beats), set(second_battle.ELEMENTS.values()))
        for wave in self.card()["waves"]:
            for enemy in wave:
                self.assertGreater(adv[(enemy["weak_to"], enemy["element"])], 1)

    def test_an_enemy_without_a_name_or_weapon(self):
        (self.tables.names_dir / "costumes.json").write_text(json.dumps({"records": []}))
        (self.tables.master_dir / "EntityMBattleNpcWeaponTable.json").write_text("[]")
        self.assertEqual(self.card()["waves"][0], [{"name": "", "boss": False}])

    def test_drops(self):
        self.assertEqual(self.card()["drops"], {
            "first_clear": [{"name": "Gems", "count": 100}, {"name": "Stone", "count": 3}],
            "pickup": [{"name": "Leaf", "count": 2}]})

    def test_no_drops_no_key(self):
        self.quest(200123, started=5000)
        card = self.card()
        self.assertEqual(card["name"], "Quest 3")
        for key in ("drops", "missions", "waves"):
            self.assertNotIn(key, card)

    def test_an_event_quest_is_known_from_the_games_tables_too(self):
        self.quest(200123, started=5000)
        self.assertEqual(self.card()["kind"], "event")

    def test_an_earlier_runs_copy_of_a_quest_shows_the_quest(self):
        # Reruns play copies of a quest (quest + (100 + n) * 10,000,000) the tables here may not have.
        self.quest(1_000_000_305, started=5000)
        self.run_sql("insert into user_quest_missions values (1, 1000000305, 21001, 1)")
        card = self.card()
        self.assertEqual(card["name"], "Quest 1")
        self.assertTrue(card["missions"][0]["done"])
        self.assertEqual(len(card["waves"]), 2)

    def test_a_quest_the_tables_do_not_have(self):
        self.quest(4242, started=5000)
        self.assertEqual(self.card(), {"name": "", "kind": "main"})

    def test_the_deck(self):
        self.run_sql("insert into user_decks values (1, 1, 1, 'd1', '', 'd3')",
                     "insert into user_deck_characters values (1, 'd1', 'c1', 'w1', '', '')",
                     "insert into user_deck_characters values (1, 'd3', 'c3', '', '', '')",
                     "insert into user_costumes values (1, 'c1', 20001)", "insert into user_costumes values (1, 'c3', 30001)",
                     "insert into user_weapons values (1, 'w1', 100001)")
        self.assertEqual(self.card()["deck"], [
            {"name": "Abyssal Rion", "portrait": "/decks/portrait/20001.png",
             "pieces": [{"kind": "weapon", "name": "Iron Pipe", "icon": "/decks/icon/weapon/100001.png"}]},
            {"name": "Divergent 2B", "portrait": "/decks/portrait/30001.png", "pieces": []}])

    def test_no_deck_no_key(self):
        self.assertNotIn("deck", self.card())

    def test_an_arena_battle_has_no_missions_or_drops(self):
        self.run_sql("update user_battle set is_active = 1")
        self.ext({"pvp": {"opponent": 9000001, "battleDeck": {"costumes": [30001, 20001, 0]}},
                  "quest": {"battle": {"deckType": 2, "deckNumber": 1}}})
        card = self.card()
        self.assertEqual((card["name"], card["kind"]), ("Arena", "arena"))
        self.assertEqual(card["waves"], [[{"name": "Divergent 2B", "boss": False}, {"name": "Abyssal Rion", "boss": False}]])
        for key in ("missions", "drops"):
            self.assertNotIn(key, card)

    def test_a_subjugation_battle(self):
        self.run_sql("update user_big_hunt_state set current_big_hunt_quest_id = 7", "update user_battle set is_active = 1",
                     "update user_quests set quest_state_type = 2")
        card = self.card()
        self.assertEqual((card["name"], card["kind"]), ("Subjugation Battle", "bighunt"))
        self.assertEqual(card["waves"][1][0]["boss"], True)

    def test_a_fight_the_save_cannot_place_has_no_card(self):
        self.run_sql("update user_battle set is_active = 1", "update user_quests set quest_state_type = 2")
        self.assertIsNone(second_battle.current(self.save, 1))


class Routes(Case):
    def setUp(self):
        super().setUp()
        for name, value in (("_tables", lambda: self.tables), ("_save", lambda: (self.save, 1)), ("_live_path", lambda: self.live_path),
                            ("_now_ms", lambda: 50_000)):
            patch = mock.patch.object(second_battle, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        from fastapi.testclient import TestClient
        self.client = TestClient(second_runtime.create_app("token", "http://testserver"))
        self.client.cookies.set("lunar_second", "token")

    def state(self):
        return self.client.get("/second/state").json()

    def test_no_fight(self):
        self.assertEqual(self.state(), {"battle": False})
        self.assertEqual(self.client.get("/second/battle/state").json()["live"], None)
        self.assertEqual(self.client.get("/second/battle/state").json()["card"], None)

    def test_fresh_live_values_mean_a_fight(self):
        self.write_live(49_000)
        self.assertEqual(self.state(), {"battle": True})

    def test_stale_live_values_and_no_active_battle_mean_none(self):
        self.write_live(40_000)
        self.quest(305)  # in play, walking between fights
        self.assertEqual(self.state(), {"battle": False})

    def test_the_saves_battle_flag_alone_is_no_fight(self):
        # The flag stays on after a fight is quit, so only the game's own values say a fight is running.
        self.quest(305)
        self.run_sql("update user_battle set is_active = 1")
        self.assertEqual(self.state(), {"battle": False})
        self.assertEqual(self.client.get("/second/battle/state").json()["card"]["name"], "Quest 1")

    def test_the_battle_state(self):
        self.quest(305)
        self.write_live(49_500, wave=2, waves=3)
        got = self.client.get("/second/battle/state").json()
        self.assertEqual((got["live"]["wave"], got["card"]["name"]), (2, "Quest 1"))
        self.assertTrue(got["version"])

    def test_the_version_follows_the_card_not_the_live_values(self):
        self.quest(305)
        self.write_live(49_500)
        first = self.client.get("/second/battle/state").json()["version"]
        self.write_live(49_900, wave=2)
        self.assertEqual(self.client.get("/second/battle/state").json()["version"], first)
        self.run_sql("insert into user_quest_missions values (1, 305, 21001, 1)")
        self.assertNotEqual(self.client.get("/second/battle/state").json()["version"], first)

    def test_battle_card_and_version_cached_until_the_card_changes(self):
        self.quest(305)
        self.write_live(49_500)
        with mock.patch.object(second_battle, "card", wraps=second_battle.card) as make:
            first = self.client.get("/second/battle/state").json()
            second = self.client.get("/second/battle/state").json()
            self.assertEqual(first["version"], second["version"])
            self.assertEqual(make.call_count, 1)
            self.write_live(49_900, wave=2)
            third = self.client.get("/second/battle/state").json()
            self.assertEqual(third["live"]["wave"], 2)
            self.assertEqual(third["version"], first["version"])
            self.assertEqual(make.call_count, 1)
        self.run_sql("insert into user_quest_missions values (1, 305, 21001, 1)")
        changed = self.client.get("/second/battle/state").json()
        self.assertNotEqual(changed["version"], first["version"])

    def test_a_broken_save_is_no_fight(self):
        self.db.close()
        Path(self.save).write_bytes(b"not a database")
        self.assertEqual(self.state(), {"battle": False})
        self.assertEqual(self.client.get("/second/battle/state").json(), {"live": None, "card": None, "version": ""})

    def test_needs_the_cookie(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/second/battle/state").status_code, 403)


class CardCache(Case):
    """The card/version cache follows language/name/table/save inputs and object identities."""

    def setUp(self):
        super().setUp()
        import bunker_text
        from web import config
        self.bunker_text = bunker_text
        patches = [
            mock.patch.object(config, "MASTERDATA_DIR", self.root / "master", create=True),
            mock.patch.object(config, "NAMES_DIR", self.root / "names", create=True),
            mock.patch.object(second_battle, "_save", lambda: (self.save, 1)),
            mock.patch.object(second_battle, "_names_ready", lambda: None),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        second_battle._tables_for.cache_clear()
        second_battle._card_cache.clear()
        self.addCleanup(second_battle._tables_for.cache_clear)
        self.addCleanup(second_battle._card_cache.clear)
        self.quest(305)
        self.current = second_battle.current(self.save, 1)

    def test_cache_hit_and_language_switch_invalidate(self):
        old = (dict(self.bunker_text._translation), self.bunker_text._language)
        try:
            with mock.patch.object(second_battle, "card", wraps=second_battle.card) as make:
                first, version = second_battle._card_entry(self.current)
                again, same_version = second_battle._card_entry(self.current)
                self.assertEqual(make.call_count, 1)
                self.assertEqual((first, version), (again, same_version))
                drops = first["drops"]["first_clear"]
                self.assertIn(self.bunker_text.t("pods.gift.gems"), [d["name"] for d in drops])
                self.bunker_text.use({"pods.gift.gems": "Juwelen"}, "de")
                switched, switched_version = second_battle._card_entry(self.current)
                self.assertEqual(make.call_count, 2)
                self.assertIn("Juwelen", [d["name"] for d in switched["drops"]["first_clear"]])
                self.assertNotEqual(switched_version, version)
        finally:
            self.bunker_text.use(old[0] or None, old[1])

    def test_names_table_and_atomic_replace_invalidate_and_change_version(self):
        with mock.patch.object(second_battle, "card", wraps=second_battle.card) as make:
            quests = self.root / "names" / "quests.json"
            original, version = second_battle._card_entry(self.current)
            self.assertEqual(original["name"], "Quest 1")
            # A name-file change completely unrelated to the old weak stamps.
            lib = self.root / "master" / "EntityMWeaponTable.json"
            weapons = json.loads(lib.read_text())
            for row in weapons:
                if row["WeaponId"] == 9002:
                    row["AttributeType"] = 5
            lib.write_text(json.dumps(weapons))
            table_changed, table_version = second_battle._card_entry(self.current)
            self.assertEqual(make.call_count, 2)
            self.assertNotEqual(table_version, version)
            self.assertNotEqual(table_changed, original)
            # Atomic replacement with the same size and mtime must still invalidate (inode/ctime key).
            data = json.loads(quests.read_text())
            for record in data["records"]:
                if record["id"] == 305:
                    record["name"] = "Quest 2"
            before = quests.stat()
            pending = quests.with_suffix(".tmp")
            pending.write_text(json.dumps(data))
            os.utime(pending, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual(pending.stat().st_size, before.st_size)
            os.replace(pending, quests)
            replaced, replaced_version = second_battle._card_entry(self.current)
            self.assertEqual(make.call_count, 3)
            self.assertEqual(replaced["name"], "Quest 2")
            self.assertNotEqual(replaced_version, table_version)
            # A changed save WAL snapshot invalidates the card key too.
            second_battle._card_entry(self.current)
            wal = Path(self.save + "-wal")
            wal.write_bytes(b"wal changed")
            try:
                with mock.patch.object(second_battle, "card", wraps=second_battle.card) as wal_card:
                    second_battle._card_entry(self.current)
                    self.assertEqual(wal_card.call_count, 1)
            finally:
                wal.unlink(missing_ok=True)
                second_battle._tables_for.cache_clear()


if __name__ == "__main__":
    unittest.main()
