"""The Original calendar on Japan's timeline (android_calendar.JAPAN).

A loop on Japanese master data replays Japan's dates and runs, and a Japanese calendar
started before Japan's timeline was added keeps Global's until its loop ends.
Needs the uv environment (fastapi, msgpack).
"""

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import android_calendar as cal
import bunker_content
import pytest
from lunar_base.web import config


def ms(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp() * 1000)


class TestTimelines:
    @pytest.mark.skipif(not os.environ.get("BUNKER_TEST_JP_MASTER"), reason="needs JP master")
    def test_home_cards_have_packaged_art_and_replay_only_on_jp(self, monkeypatch, tmp_path):
        monkeypatch.setattr(cal, "origin_file", lambda: Path(os.environ["BUNKER_TEST_JP_MASTER"]))
        monkeypatch.setattr(config, "ASSETS_DIR", tmp_path / "assets")
        cards = cal.home_placements()
        assert len(cards) == len(cal.JP_HOME_IMAGES) == 14
        assert {c.art for c in cards} == set(cal.JP_HOME_IMAGES)
        available = cal.available_banners()
        assert all(available(c.art) and cal.campaign_thumb(c.art).is_file() for c in cards)
        now = ms("2026-12-19T12:00:00")
        state = cal.new_state(now, cal.JAPAN)
        shift = state["loopStart"] - cal.JAPAN.launch
        data = bunker_content.calendar_data(state, [], now)
        assert data["rows"] == [["banner", c.name, c.start + shift, c.end + shift, c.ref, c.art] for c in cards]
        assert not bunker_content.calendar_data(cal.new_state(now, cal.GLOBAL), [], now)["rows"]
        monkeypatch.setattr(cal, "region_timeline", lambda: cal.GLOBAL)
        assert not cal.home_placements()

    def test_japan_starts_on_the_global_grid_at_its_launch(self):
        assert cal.JAPAN.launch == ms("2021-02-17T02:00:00")
        assert (cal.LAUNCH - cal.JAPAN.launch) % cal.WEEK == 0
        assert cal.JAPAN.launch + cal.JAPAN.first_summons == ms("2021-02-18T03:00:00")
        # Both loops end at the same moment (2024-04-24, before the service closed).
        assert cal.JAPAN.launch + cal.JAPAN.weeks * cal.WEEK == cal.LAUNCH + cal.LOOP_WEEKS * cal.WEEK

    def test_calendar_json_names_the_japanese_timeline(self):
        real = ms("2026-12-19T12:00:00")
        state = cal.new_state(real, cal.JAPAN)
        assert (state["launch"], state["weeks"]) == (cal.JAPAN.launch, 167)
        assert cal.timeline_of(state) is cal.JAPAN
        assert (state["loopStart"] - cal.JAPAN.launch) % cal.WEEK == 0
        assert cal.loop_end(state) == state["loopStart"] + 167 * cal.WEEK
        # Week 1 of the loop is Japan's launch week.
        assert cal.original(state, state["loopStart"]) == cal.JAPAN.launch
        assert cal.game_now(state, real) >= state["loopStart"] + cal.JAPAN.first_summons

    def test_a_calendar_without_a_timeline_is_global(self):
        real = ms("2026-12-19T12:00:00")
        state = cal.new_state(real, cal.GLOBAL)
        assert "launch" not in state
        assert "weeks" not in state
        assert cal.timeline_of(state) is cal.GLOBAL
        assert cal.loop_end(state) == state["loopStart"] + cal.LOOP_WEEKS * cal.WEEK

    def test_runs_come_from_the_timeline_and_the_master_data_region(self):
        assert cal.data_timeline(cal.JAPAN, True) is cal.JAPAN
        # A calendar started before Japan's timeline was added on Japanese data keeps Global's runs.
        assert cal.data_timeline(cal.GLOBAL, True) is cal.GLOBAL
        # Master data switched to Global's mid-loop.
        assert cal.data_timeline(cal.JAPAN, False) is cal.GLOBAL
        assert cal.JAPAN.event_banners is None
        assert cal.event_banner_data(None) == {}


class TestLegacyJapaneseCalendars:
    """A Japanese calendar started before Japan's timeline was added replays Global's timeline.

    Its loop stays as it is, and the next loop is Japan's.
    """

    @pytest.fixture(autouse=True)
    def _legacy_calendar(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        self.saved = config.DATA_DIR, config.RELEASE_DIR, config.GAME_DB_PATH
        try:
            self.root = Path(self._tmp.name)
            config.DATA_DIR = self.root / "tools"
            config.RELEASE_DIR = self.root / "assets/release"
            config.GAME_DB_PATH = self.root / "saves/game.db"
            for folder in (config.DATA_DIR, config.RELEASE_DIR, config.GAME_DB_PATH.parent):
                folder.mkdir(parents=True)
            self.built = []
            monkeypatch.setattr(cal, "region_timeline", lambda *args, **kwargs: cal.JAPAN)
            monkeypatch.setattr(cal, "origin_file", lambda *args, **kwargs: self.root / "origin.bin.e")
            monkeypatch.setattr(cal, "build_master", self.build)
            monkeypatch.setattr(cal, "open_chapters", lambda *args, **kwargs: set())
            monkeypatch.setattr(cal.patcher, "activate", lambda *args, **kwargs: None)
            monkeypatch.setattr("android_challenges.finish", lambda *args, **kwargs: None)
            yield
        finally:
            try:
                config.DATA_DIR, config.RELEASE_DIR, config.GAME_DB_PATH = self.saved
            finally:
                self._tmp.cleanup()

    def build(self, origin, output, offset, view=False, open_chapters=None, timeline=None):
        self.built.append((offset, timeline or cal.GLOBAL))
        Path(output).write_bytes(b"built")

    def legacy(self, loop_start):
        return {
            "version": 1,
            "loop": 1,
            "loopStart": loop_start,
            "jumpMillis": 0,
            "speed": 1,
            "speedSince": loop_start,
            "dataVersion": 14,
            "next": cal.NEXT_NAME,
            "nextLoop": 2,
        }

    def test_the_loop_in_use_keeps_global_and_the_next_is_japans(self):
        start = cal.LAUNCH + 280 * cal.WEEK
        cal.write_state(self.legacy(start))
        cal.next_file().write_bytes(b"old next loop")
        state = cal.read_state()
        current, upcoming = self.built
        # The loop in use is built as before: Global's offset and runs.
        assert current == (start - cal.LAUNCH, cal.GLOBAL)
        # The next loop starts where this one ends, on Japan's timeline.
        end = start + cal.LOOP_WEEKS * cal.WEEK
        assert upcoming == (end - cal.JAPAN.launch, cal.JAPAN)
        assert upcoming[0] % cal.WEEK == 0
        assert cal.timeline_of(state) is cal.GLOBAL
        assert (state["nextLaunch"], state["nextWeeks"]) == (cal.JAPAN.launch, cal.JAPAN.weeks)
        saved = json.loads(cal.state_path().read_text())
        assert (saved["nextLaunch"], saved["dataVersion"]) == (cal.JAPAN.launch, cal.DATA_VERSION)

    def test_rolling_over_starts_japans_timeline(self):
        start = cal.LAUNCH + 280 * cal.WEEK
        state = dict(self.legacy(start), dataVersion=cal.DATA_VERSION, nextLaunch=cal.JAPAN.launch, nextWeeks=cal.JAPAN.weeks)
        end = start + cal.LOOP_WEEKS * cal.WEEK
        assert cal.roll_over(state, real=end + cal.DAY)
        assert state["loop"] == 2
        assert state["loopStart"] == end
        assert cal.timeline_of(state) is cal.JAPAN
        assert cal.loop_end(state) == end + cal.JAPAN.weeks * cal.WEEK
        assert "nextLaunch" not in (cal.read_state() or {})
        # The new loop's data counts from Japan's launch; its next is Japan's too.
        assert self.built[0] == (end - cal.JAPAN.launch, cal.JAPAN)
        assert self.built[-1] == (end + cal.JAPAN.weeks * cal.WEEK - cal.JAPAN.launch, cal.JAPAN)

    def test_a_global_calendar_on_global_data_is_unchanged(self, monkeypatch):
        monkeypatch.setattr(cal, "region_timeline", lambda *args, **kwargs: cal.GLOBAL)
        start = cal.LAUNCH + 280 * cal.WEEK
        state = dict(self.legacy(start), dataVersion=cal.DATA_VERSION)
        cal.prepare_next(state)
        assert self.built[-1] == (start + cal.LOOP_WEEKS * cal.WEEK - cal.LAUNCH, cal.GLOBAL)
        assert "nextLaunch" not in state
        assert "launch" not in state


class TestJapaneseLaunchSummons:
    """Japan's summons from before medals show on the schedule (server: bunker_japanese_launch.go)."""

    def tables(self, offset=0, japanese=True):
        start, end = ms("2021-03-31T03:00:00"), ms("2021-05-08T01:59:59")
        data = {
            "EventQuestLink": [
                {
                    "EventQuestLinkId": 7,
                    "DestinationDomainType": 3,
                    "DestinationDomainId": 10001,
                    "PossessionType": 6,
                    "PossessionId": 11 if japanese else 35,
                }
            ],
            "CatalogTerm": [{"CatalogTermId": 3010, "StartDatetime": start}, {"CatalogTermId": 1, "StartDatetime": start + 3600000}],
            "MomBanner": [
                {
                    "DestinationDomainType": 1,
                    "DestinationDomainId": 8,
                    "BannerAssetName": "limited_08",
                    "StartDatetime": start + offset,
                    "EndDatetime": end + offset,
                },
                {
                    "DestinationDomainType": 1,
                    "DestinationDomainId": 22,
                    "BannerAssetName": "limited_22",
                    "StartDatetime": start + offset,
                    "EndDatetime": start + offset,
                },
                {
                    "DestinationDomainType": 1,
                    "DestinationDomainId": 9,
                    "BannerAssetName": "limited_09",
                    "StartDatetime": start + 3600000 + offset,
                    "EndDatetime": end + offset,
                },
            ],
        }
        return lambda name: data.get(name, [])

    def test_a_banner_with_its_own_catalog_term(self):
        assert cal.japanese_launch_summons(self.tables()) == {8}

    def test_in_a_loop_the_banner_dates_are_moved(self):
        offset = 300 * cal.WEEK
        assert cal.japanese_launch_summons(self.tables(offset), offset) == {8}
        assert cal.japanese_launch_summons(self.tables(offset)) == set()

    def test_global_master_data_has_none(self):
        assert cal.japanese_launch_summons(self.tables(japanese=False)) == set()


class TestJapaneseRuns:
    """The runs the Japanese master data files recorded (calendar_history.py --region jp)."""

    def test_history(self):
        rows = cal.history(cal.JAPAN.history)
        chapters = rows["m_event_quest_chapter"]["rows"]
        # Automata's second event: three Japanese runs, its 2021 rerun once
        # (the end moved from 30 November to 1 December while it ran).
        assert chapters["501"] == [
            [ms("2021-02-28T03:00:00"), ms("2021-03-13T02:59:59")],
            [ms("2021-11-20T02:00:00"), ms("2021-12-01T01:59:59")],
            [ms("2023-06-23T02:00:00"), ms("2023-07-10T01:59:59")],
        ]
        # Daily quests open from Japan's launch (placeholder dates until 25 September 2021).
        assert chapters["1"] == [[ms("2021-02-18T03:00:00"), ms("2021-09-25T01:59:59")]]
        for table in rows.values():
            for runs in table["rows"].values():
                starts = [run[0] for run in runs]
                assert len(starts) == len(set(starts))

    def test_event_runs_and_towers(self):
        runs = cal.event_run_data(cal.JAPAN.event_runs)
        assert len(runs["501"]) == 3
        assert runs["501"][-1] is None
        floors = json.loads(cal.JAPAN.tower_floors.read_text())["floors"]
        history = cal.history(cal.JAPAN.history)["m_event_quest_chapter"]["rows"]
        for tower, counts in floors.items():
            assert len(counts) == len(history[tower])
        # The server reads the same Japanese runs.
        server = Path(cal.__file__).resolve().parents[1] / "overlays/server/internal/masterdata/event_runs_jp.json"
        assert server.read_bytes() == cal.JAPAN.event_runs.read_bytes()
