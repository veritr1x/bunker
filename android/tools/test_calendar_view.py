#!/usr/bin/env python3
"""The Original calendar's "Show original dates" setting (android_calendar.py),
with the game data build stubbed. Needs the uv environment."""

import sqlite3
import tempfile
from pathlib import Path

import android_calendar as cal
import android_patcher as ap
import pytest

from web import config

WEEK = cal.WEEK


@pytest.fixture
def state_factory():
    def state(**kw):
        return dict(
            {"version": 1, "loop": 1, "loopStart": cal.LAUNCH + 100 * WEEK, "jumpMillis": 0, "speed": 1, "dataVersion": cal.DATA_VERSION},
            **kw,
        )

    return state


class TestOriginalDates:
    @pytest.fixture(autouse=True)
    def original_dates_environment(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        (self.dir / "release").mkdir()
        (self.dir / "saves").mkdir()
        (self.dir / "data").mkdir()
        monkeypatch.setattr(config, "RELEASE_DIR", self.dir / "release")
        monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "saves/game.db")
        monkeypatch.setattr(config, "DATA_DIR", self.dir / "data")
        monkeypatch.setattr(cal, "origin_file", lambda: self.dir / "origin.bin.e")
        self.builds, self.chapters = [], []
        self.reached = {101}
        self.real_reached_chapters = cal.reached_chapters
        self.real_all_chapters = cal.all_chapters
        monkeypatch.setattr(cal, "reached_chapters", lambda: set(self.reached))
        monkeypatch.setattr(cal, "all_chapters", lambda: {101, 102, 103})

        def build(origin, out, offset, view=False, open_chapters=None, timeline=None):
            self.builds.append(offset)
            self.chapters.append(open_chapters)
            Path(out).write_bytes(b"view")

        monkeypatch.setattr(cal, "build_master", build)
        try:
            yield
        finally:
            self._tmp.cleanup()

    def test_setting_off_by_default(self, state_factory):
        assert not state_factory().get("originalDates", False)

    def test_turning_on_builds_the_view_copy_once(self, state_factory):
        state = state_factory()
        cal.set_original_dates(state, True)
        cal.set_original_dates(state, True)
        assert state["originalDates"]
        assert self.builds == [0]
        assert cal.view_file().exists()
        assert cal.view_file().name == "calendar-view.bin.e"
        cal.set_original_dates(state, False)
        assert not state["originalDates"]

    def test_view_copy_records_its_version(self, state_factory):
        cal.set_original_dates(state_factory(), True)
        assert cal.view_version_file().read_text() == cal.VIEW_VERSION + ":1"

    def test_outdated_view_copy_is_rebuilt_when_the_calendar_is_read(self, state_factory):
        # A copy built before a fix to the copy (no version, or an older one) is rebuilt once.
        cal.view_file().write_bytes(b"old view")
        cal.write_state(state_factory(originalDates=True))
        cal.read_state()
        assert self.builds == [0]
        assert cal.view_file().read_bytes() == b"view"
        cal.read_state()
        assert self.builds == [0]

    def test_an_update_rebuilds_the_view_copy_without_pod_programs(self, state_factory):
        # 1.6.1 built the copy; the launcher runs this before the server starts.
        cal.view_file().write_bytes(b"old view")
        cal.write_state(state_factory(originalDates=True))
        assert ap.update_for("1.6.2")
        assert self.builds == [0]
        assert cal.view_file().read_bytes() == b"view"
        assert ap.updated_file().read_text() == "1.6.2"

    def test_an_update_runs_once_per_version(self, state_factory):
        cal.write_state(state_factory(originalDates=True))
        ap.update_for("1.6.2")
        assert not ap.update_for("1.6.2")
        assert ap.update_for("1.6.3")
        assert ap.updated_file().read_text() == "1.6.3"

    def test_an_update_rebuilds_game_data_from_before(self, state_factory, monkeypatch):
        cal.write_state({k: v for k, v in state_factory().items() if k != "dataVersion"})
        monkeypatch.setattr(cal.patcher, "activate", lambda *args, **kwargs: None)
        ap.update_for("1.6.2")
        assert self.builds == [100 * WEEK]

    def test_no_view_copy_is_built_with_original_dates_off(self, state_factory):
        cal.write_state(state_factory())
        cal.read_state()
        assert self.builds == []

    def test_loop_one_opens_only_reached_chapters(self, state_factory, monkeypatch):
        monkeypatch.setattr(cal.patcher, "activate", lambda candidate, label: None)
        cal.activate_loop(state_factory())
        cal.activate_loop(state_factory(loop=2))
        assert self.chapters == [{101}, {101, 102, 103}]

    def test_view_opens_reached_chapters_in_loop_one_and_all_later(self, state_factory):
        cal.set_original_dates(state_factory(), True)
        cal.view_file().unlink()
        cal.set_original_dates(state_factory(loop=2), True)
        assert self.chapters == [{101}, {101, 102, 103}]

    def test_view_built_for_loop_one_is_rebuilt_in_loop_two(self, state_factory):
        cal.set_original_dates(state_factory(), True)
        cal.write_state(state_factory(loop=2, originalDates=True, dataVersion=cal.DATA_VERSION))
        cal.read_state()
        assert len(self.builds) == 2

    def test_game_data_from_before_is_rebuilt_once(self, state_factory, monkeypatch):
        activated = []
        monkeypatch.setattr(cal.patcher, "activate", lambda candidate, label: activated.append(label))
        monkeypatch.setattr(cal, "prepare_next", lambda state: None)
        old = state_factory()
        del old["dataVersion"]  # a calendar from before
        cal.write_state(old)
        cal.read_state()
        cal.read_state()
        assert len(activated) == 1
        assert cal.read_state.__module__ == "android_calendar"
        assert cal.runtime.read_json(cal.state_path())["dataVersion"] == cal.DATA_VERSION

    def test_reached_chapters_from_the_save(self, monkeypatch):
        db = sqlite3.connect(config.GAME_DB_PATH)
        db.execute("create table user_quests (user_id, quest_id, quest_state_type, clear_count)")
        db.executemany("insert into user_quests values (?, ?, ?, ?)", [(1, 1, 2, 1), (1, 12, 2, 1), (2, 22, 1, 0)])
        db.commit()
        db.close()
        tables = {
            "MainQuestChapter": [{"MainQuestChapterId": c, "MainQuestSequenceGroupId": c} for c in (1, 2, 3, 4)],
            "MainQuestSequenceGroup": [{"MainQuestSequenceGroupId": c, "MainQuestSequenceId": c * 10} for c in (1, 2, 3, 4)],
            "MainQuestSequence": [
                {"MainQuestSequenceId": 10, "QuestId": 1},
                {"MainQuestSequenceId": 30, "QuestId": 12},
                {"MainQuestSequenceId": 40, "QuestId": 22},
            ],
        }
        # Use the real functions against the temporary save.
        monkeypatch.setattr(cal, "reached_chapters", self.real_reached_chapters)
        monkeypatch.setattr(cal, "all_chapters", self.real_all_chapters)
        monkeypatch.setattr(cal, "table", lambda name: tables.get(name, []))
        assert cal.reached_chapters() == {1, 3}
        assert cal.all_chapters() == {1, 2, 3, 4}

    def test_turning_off_the_calendar_removes_the_view(self, state_factory):
        cal.set_original_dates(state_factory(), True)
        cal.turn_off()
        assert not cal.view_file().exists()

    def test_today_shows_the_original_year(self, state_factory, monkeypatch):
        state = state_factory(originalDates=True)
        now = cal.LAUNCH + 120 * WEEK
        monkeypatch.setattr(cal, "game_now", lambda s, real=None: now)
        monkeypatch.setattr(cal, "entries", list)
        ctx = cal.context(state)
        assert ctx["originalDates"]
        assert ctx["today"] == cal.day_label(now - 100 * WEEK)
        assert cal.context(state_factory())["today"] == cal.day_label(now)

    def test_the_game_forgets_its_day_markers_when_its_clock_goes_back(self, state_factory):
        reset = cal.client_days_file()
        assert reset.parent == self.dir / "saves"  # beside the save, where the launchers look
        state = state_factory()
        # Showing original dates moves the clock back by the loop's offset.
        cal.set_original_dates(state, True)
        assert reset.exists()
        reset.unlink()
        # Back to this loop's dates: forward, the markers stay.
        cal.set_original_dates(state, False)
        assert not reset.exists()
        # Turning the calendar off after a jump ahead: back to real time.
        cal.write_state(dict(state, jumpMillis=100 * WEEK))
        cal.turn_off()
        assert reset.exists()
        reset.unlink()
        # Off from a calendar at real time: no change.
        cal.write_state(state_factory())
        cal.turn_off()
        assert not reset.exists()


class TestMissedText:
    """What a jump skips, as the Jump to page lists it."""

    def test_lists_only_what_is_missed_with_singular_and_plural(self):
        assert cal.missed_text({"event": 10, "summon": 11, "shop": 13, "arena": 1}) == "10 events, 11 summons, 13 shops, 1 Arena season"
        assert cal.missed_text({"pass": 1, "event": 1}) == "1 event, 1 monthly pass"
        assert cal.missed_text({"arena": 2}) == "2 Arena seasons"
        assert cal.missed_text({}) == ""
