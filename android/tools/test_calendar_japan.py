#!/usr/bin/env python3
"""The Original calendar on Japan's timeline (android_calendar.JAPAN): a loop on
Japanese master data replays Japan's dates and runs, and a Japanese calendar
started before Japan's timeline was added keeps Global's until its loop ends.
Needs the Android Python requirements (fastapi, msgpack)."""
from datetime import datetime, timezone
from pathlib import Path
import json, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
from web import config  # noqa: E402
import android_calendar as cal  # noqa: E402


def ms(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp() * 1000)


class Timelines(unittest.TestCase):
    def test_japan_starts_on_the_global_grid_at_its_launch(self):
        self.assertEqual(cal.JAPAN.launch, ms("2021-02-17T02:00:00"))
        self.assertEqual((cal.LAUNCH - cal.JAPAN.launch) % cal.WEEK, 0)
        self.assertEqual(cal.JAPAN.launch + cal.JAPAN.first_summons, ms("2021-02-18T03:00:00"))
        # Both loops end at the same moment (2024-04-24, before the service closed).
        self.assertEqual(cal.JAPAN.launch + cal.JAPAN.weeks * cal.WEEK, cal.LAUNCH + cal.LOOP_WEEKS * cal.WEEK)

    def test_calendar_json_names_the_japanese_timeline(self):
        real = ms("2026-12-19T12:00:00")
        state = cal.new_state(real, cal.JAPAN)
        self.assertEqual((state["launch"], state["weeks"]), (cal.JAPAN.launch, 167))
        self.assertIs(cal.timeline_of(state), cal.JAPAN)
        self.assertEqual((state["loopStart"] - cal.JAPAN.launch) % cal.WEEK, 0)
        self.assertEqual(cal.loop_end(state), state["loopStart"] + 167 * cal.WEEK)
        # Week 1 of the loop is Japan's launch week.
        self.assertEqual(cal.original(state, state["loopStart"]), cal.JAPAN.launch)
        self.assertGreaterEqual(cal.game_now(state, real), state["loopStart"] + cal.JAPAN.first_summons)

    def test_a_calendar_without_a_timeline_is_global(self):
        real = ms("2026-12-19T12:00:00")
        state = cal.new_state(real, cal.GLOBAL)
        self.assertNotIn("launch", state)
        self.assertNotIn("weeks", state)
        self.assertIs(cal.timeline_of(state), cal.GLOBAL)
        self.assertEqual(cal.loop_end(state), state["loopStart"] + cal.LOOP_WEEKS * cal.WEEK)

    def test_runs_come_from_the_timeline_and_the_master_data_region(self):
        self.assertIs(cal.data_timeline(cal.JAPAN, True), cal.JAPAN)
        # A calendar started before Japan's timeline was added on Japanese data keeps Global's runs.
        self.assertIs(cal.data_timeline(cal.GLOBAL, True), cal.GLOBAL)
        # Master data switched to Global's mid-loop.
        self.assertIs(cal.data_timeline(cal.JAPAN, False), cal.GLOBAL)
        self.assertIsNone(cal.JAPAN.event_banners)
        self.assertEqual(cal.event_banner_data(None), {})


class LegacyJapaneseCalendars(unittest.TestCase):
    """A Japanese calendar started before Japan's timeline was added replays Global's timeline: its
    loop stays as it is, and the next loop is Japan's."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.saved = config.DATA_DIR, config.RELEASE_DIR, config.GAME_DB_PATH
        config.DATA_DIR = self.root / "tools"
        config.RELEASE_DIR = self.root / "assets/release"
        config.GAME_DB_PATH = self.root / "saves/game.db"
        for folder in (config.DATA_DIR, config.RELEASE_DIR, config.GAME_DB_PATH.parent):
            folder.mkdir(parents=True)
        self.built = []
        patches = [
            mock.patch.object(cal, "region_timeline", return_value=cal.JAPAN),
            mock.patch.object(cal, "origin_file", return_value=self.root / "origin.bin.e"),
            mock.patch.object(cal, "build_master", side_effect=self.build),
            mock.patch.object(cal, "open_chapters", return_value=set()),
            mock.patch.object(cal.patcher, "activate"),
            mock.patch("android_challenges.finish"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        config.DATA_DIR, config.RELEASE_DIR, config.GAME_DB_PATH = self.saved

    def build(self, origin, output, offset, view=False, open_chapters=None, timeline=None):
        self.built.append((offset, timeline or cal.GLOBAL))
        Path(output).write_bytes(b"built")

    def legacy(self, loop_start):
        return {"version": 1, "loop": 1, "loopStart": loop_start, "jumpMillis": 0, "speed": 1,
                "speedSince": loop_start, "dataVersion": 14, "next": cal.NEXT_NAME, "nextLoop": 2}

    def test_the_loop_in_use_keeps_global_and_the_next_is_japans(self):
        start = cal.LAUNCH + 280 * cal.WEEK
        cal.write_state(self.legacy(start))
        cal.next_file().write_bytes(b"old next loop")
        state = cal.read_state()
        current, upcoming = self.built
        # The loop in use is built as before: Global's offset and runs.
        self.assertEqual(current, (start - cal.LAUNCH, cal.GLOBAL))
        # The next loop starts where this one ends, on Japan's timeline.
        end = start + cal.LOOP_WEEKS * cal.WEEK
        self.assertEqual(upcoming, (end - cal.JAPAN.launch, cal.JAPAN))
        self.assertEqual(upcoming[0] % cal.WEEK, 0)
        self.assertIs(cal.timeline_of(state), cal.GLOBAL)
        self.assertEqual((state["nextLaunch"], state["nextWeeks"]), (cal.JAPAN.launch, cal.JAPAN.weeks))
        saved = json.loads(cal.state_path().read_text())
        self.assertEqual((saved["nextLaunch"], saved["dataVersion"]), (cal.JAPAN.launch, cal.DATA_VERSION))

    def test_rolling_over_starts_japans_timeline(self):
        start = cal.LAUNCH + 280 * cal.WEEK
        state = dict(self.legacy(start), dataVersion=cal.DATA_VERSION, nextLaunch=cal.JAPAN.launch, nextWeeks=cal.JAPAN.weeks)
        end = start + cal.LOOP_WEEKS * cal.WEEK
        self.assertTrue(cal.roll_over(state, real=end + cal.DAY))
        self.assertEqual(state["loop"], 2)
        self.assertEqual(state["loopStart"], end)
        self.assertIs(cal.timeline_of(state), cal.JAPAN)
        self.assertEqual(cal.loop_end(state), end + cal.JAPAN.weeks * cal.WEEK)
        self.assertNotIn("nextLaunch", cal.read_state() or {})
        # The new loop's data counts from Japan's launch; its next is Japan's too.
        self.assertEqual(self.built[0], (end - cal.JAPAN.launch, cal.JAPAN))
        self.assertEqual(self.built[-1], (end + cal.JAPAN.weeks * cal.WEEK - cal.JAPAN.launch, cal.JAPAN))

    def test_a_global_calendar_on_global_data_is_unchanged(self):
        with mock.patch.object(cal, "region_timeline", return_value=cal.GLOBAL):
            start = cal.LAUNCH + 280 * cal.WEEK
            state = dict(self.legacy(start), dataVersion=cal.DATA_VERSION)
            cal.prepare_next(state)
            self.assertEqual(self.built[-1], (start + cal.LOOP_WEEKS * cal.WEEK - cal.LAUNCH, cal.GLOBAL))
            self.assertNotIn("nextLaunch", state)
            self.assertNotIn("launch", state)


class JapaneseLaunchSummons(unittest.TestCase):
    """Japan's summons from before medals show on the schedule (server: bunker_japanese_launch.go)."""

    def tables(self, offset=0, japanese=True):
        start, end = ms("2021-03-31T03:00:00"), ms("2021-05-08T01:59:59")
        data = {
            "EventQuestLink": [{"EventQuestLinkId": 7, "DestinationDomainType": 3, "DestinationDomainId": 10001,
                                "PossessionType": 6, "PossessionId": 11 if japanese else 35}],
            "CatalogTerm": [{"CatalogTermId": 3010, "StartDatetime": start}, {"CatalogTermId": 1, "StartDatetime": start + 3600000}],
            "MomBanner": [
                {"DestinationDomainType": 1, "DestinationDomainId": 8, "BannerAssetName": "limited_08", "StartDatetime": start + offset, "EndDatetime": end + offset},
                {"DestinationDomainType": 1, "DestinationDomainId": 22, "BannerAssetName": "limited_22", "StartDatetime": start + offset, "EndDatetime": start + offset},
                {"DestinationDomainType": 1, "DestinationDomainId": 9, "BannerAssetName": "limited_09", "StartDatetime": start + 3600000 + offset, "EndDatetime": end + offset},
            ],
        }
        return lambda name: data.get(name, [])

    def test_a_banner_with_its_own_catalog_term(self):
        self.assertEqual(cal.japanese_launch_summons(self.tables()), {8})

    def test_in_a_loop_the_banner_dates_are_moved(self):
        offset = 300 * cal.WEEK
        self.assertEqual(cal.japanese_launch_summons(self.tables(offset), offset), {8})
        self.assertEqual(cal.japanese_launch_summons(self.tables(offset)), set())

    def test_global_master_data_has_none(self):
        self.assertEqual(cal.japanese_launch_summons(self.tables(japanese=False)), set())


class JapaneseRuns(unittest.TestCase):
    """The runs the Japanese master data files recorded (calendar_history.py --region jp)."""

    def test_history(self):
        rows = cal.history(cal.JAPAN.history)
        chapters = rows["m_event_quest_chapter"]["rows"]
        # Automata's second event: three Japanese runs, its 2021 rerun once
        # (the end moved from 30 November to 1 December while it ran).
        self.assertEqual(chapters["501"], [[ms("2021-02-28T03:00:00"), ms("2021-03-13T02:59:59")],
                                           [ms("2021-11-20T02:00:00"), ms("2021-12-01T01:59:59")],
                                           [ms("2023-06-23T02:00:00"), ms("2023-07-10T01:59:59")]])
        # Daily quests open from Japan's launch (placeholder dates until 25 September 2021).
        self.assertEqual(chapters["1"], [[ms("2021-02-18T03:00:00"), ms("2021-09-25T01:59:59")]])
        for table in rows.values():
            for runs in table["rows"].values():
                starts = [run[0] for run in runs]
                self.assertEqual(len(starts), len(set(starts)))

    def test_event_runs_and_towers(self):
        runs = cal.event_run_data(cal.JAPAN.event_runs)
        self.assertEqual(len(runs["501"]), 3)
        self.assertIsNone(runs["501"][-1])
        floors = json.loads(cal.JAPAN.tower_floors.read_text())["floors"]
        history = cal.history(cal.JAPAN.history)["m_event_quest_chapter"]["rows"]
        for tower, counts in floors.items():
            self.assertEqual(len(counts), len(history[tower]))
        # The server reads the same Japanese runs.
        server = Path(cal.__file__).resolve().parents[5] / "overlays/server/internal/masterdata/event_runs_jp.json"
        self.assertEqual(server.read_bytes(), cal.JAPAN.event_runs.read_bytes())


if __name__ == "__main__":
    unittest.main()
