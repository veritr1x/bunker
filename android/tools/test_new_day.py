#!/usr/bin/env python3
"""Pod Programs › Content › Start a new day: day-start.json for the server
(gametime.StartOfDay), the client-days reset, and the game closed so it starts
the new day fresh. Needs fastapi and jinja2."""

import json
import tempfile
from pathlib import Path

import android_calendar
import android_patcher
import android_runtime
import pytest

from web import config

ROOT = Path(__file__).resolve().parents[2]


class TestNewDay:
    @pytest.fixture(autouse=True)
    def _new_day(self, monkeypatch):
        self.dir = tempfile.TemporaryDirectory()
        monkeypatch.setattr(config, "GAME_DB_PATH", Path(self.dir.name) / "game.db")
        try:
            yield
        finally:
            self.dir.cleanup()

    def test_press_writes_the_file(self):
        android_patcher.start_new_day(1_700_000_000_123)
        saved = json.loads((Path(self.dir.name) / "day-start.json").read_text())
        assert saved == {"pressedRealMillis": 1_700_000_000_123}

    def test_press_marks_the_client_days_reset(self):
        android_patcher.start_new_day(1_700_000_000_000)
        assert android_calendar.client_days_file().exists()

    def test_new_day_today(self):
        android_patcher.start_new_day(1_700_000_000_000)
        assert android_patcher.new_day_today(1_700_000_000_000 + 60_000)
        assert not android_patcher.new_day_today(1_700_000_000_000 + 2 * 86_400_000)

    def test_new_day_today_reads_the_calendar_clock_without_its_upkeep(self, monkeypatch):
        # GET /mods asks this: it follows a moved calendar clock, but must not
        # rebuild calendar files as read_state does.
        hour = 3_600_000
        day = android_calendar.start_of_day(1_700_000_000_000 + 30 * 86_400_000)  # a game day's start
        jump = 12 * hour
        state = Path(self.dir.name) / "calendar.json"
        state.write_text(json.dumps({"loopStart": 1, "jumpMillis": jump}))
        pressed = day + hour - jump  # real time; on the game clock, 01:00 that day
        android_patcher.start_new_day(pressed)

        def fail_upkeep():
            raise AssertionError("calendar upkeep")

        with monkeypatch.context() as patch_calendar:
            patch_calendar.setattr(android_calendar, "state_path", lambda: state)
            patch_calendar.setattr(android_calendar, "read_state", fail_upkeep)
            assert android_patcher.new_day_today(pressed + 13 * hour)

    def test_route_closes_the_game(self):
        # The game keeps day markers in memory that only a fresh start clears.
        assert "/patcher/new-day" in android_runtime.CLOSES

    def test_page_shows_the_row_without_the_calendar(self):
        page = (ROOT / "overlays/python/web/templates/patcher.html").read_text()
        before_calendar = page.split("{% if calendar %}", 1)[0]
        assert "{% if not calendar %}" in before_calendar  # with the calendar on, Next day takes its place
        assert 'action="/patcher/new-day"' in before_calendar
        assert 't("pods.patcher.new_day")' in before_calendar  # "Start a new day"

    def test_calendar_row_has_next_day_before_jump_to(self):
        page = (ROOT / "overlays/python/web/templates/patcher.html").read_text()
        calendar = page.split("{% if calendar %}", 1)[1]
        week, day, jump = (
            calendar.index(s)
            for s in ('t("pods.calendar.next_week")', 'action="/patcher/calendar/next-day"', 'action="/patcher/calendar/jump"')
        )
        assert week < day
        assert day < jump
        assert 't("pods.calendar.next_day")' in calendar

    def test_next_day_route_closes_the_game(self):
        assert "/patcher/calendar/next-day" in android_runtime.CLOSES


class TestNextDay:
    """The calendar's Next day: the clock one whole day on, and a new day started (the daily reset)."""

    @pytest.fixture(autouse=True)
    def _next_day(self, monkeypatch):
        self.dir = tempfile.TemporaryDirectory()
        monkeypatch.setattr(config, "GAME_DB_PATH", Path(self.dir.name) / "game.db")
        self.state = {"loop": 1, "loopStart": android_calendar.start_of_day(1_700_000_000_000), "jumpMillis": 0, "speed": 1}
        self.written = []
        monkeypatch.setattr(android_calendar, "read_state", lambda: dict(self.state))
        monkeypatch.setattr(android_calendar, "write_state", self.written.append)
        monkeypatch.setattr(android_calendar, "now_ms", lambda: 1_700_000_000_000 + 3 * android_calendar.DAY)
        try:
            yield
        finally:
            self.dir.cleanup()

    def test_moves_the_calendar_one_day_and_starts_a_new_day(self):
        before = android_calendar.game_now(self.state, android_calendar.now_ms())
        response = android_calendar.calendar_next_day()
        assert len(self.written) == 1
        assert self.written[0]["jumpMillis"] == android_calendar.DAY
        assert android_calendar.game_now(self.written[0], android_calendar.now_ms()) == before + android_calendar.DAY
        saved = json.loads((Path(self.dir.name) / "day-start.json").read_text())
        assert saved == {"pressedRealMillis": android_calendar.now_ms()}
        assert android_calendar.client_days_file().exists()
        assert "message=" in response.headers["location"]

    def test_without_the_calendar(self, monkeypatch):
        with monkeypatch.context() as patch_calendar:
            patch_calendar.setattr(android_calendar, "read_state", lambda: None)
            response = android_calendar.calendar_next_day()
        assert "error=" in response.headers["location"]
        assert not (Path(self.dir.name) / "day-start.json").exists()

    def test_at_the_loop_end_nothing_changes(self, monkeypatch):
        def fail_jump(*args, **kwargs):
            raise ValueError("past the loop")

        with monkeypatch.context() as patch_calendar:
            patch_calendar.setattr(android_calendar, "jump", fail_jump)
            response = android_calendar.calendar_next_day()
        assert "error=" in response.headers["location"]
        assert self.written == []
        assert not (Path(self.dir.name) / "day-start.json").exists()
