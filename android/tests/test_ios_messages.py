"""On iPhone and iPad there is no Deploy after a change the game reads as it launches.

ios_runtime turns "Close Pod Programs and tap Deploy." into "Close Pod Programs, then restart the game." on every page that says it, Mods and Start a new day included. Needs fastapi.
"""

import ctypes
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import android_calendar
import android_display
import android_mods
import android_patcher
import android_runtime
import bunker_text
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]

IOS = "Close Pod Programs, then restart the game."


class _FakeProcess:
    """Just enough of ctypes.CDLL for ios_runtime to bind its symbols at import time."""

    def __init__(self):
        self._members = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._members.setdefault(name, SimpleNamespace())


def message(response):
    return parse_qs(urlparse(response.headers["location"]).query).get("message", [""])[0]


class TestIosMessages:
    @pytest.fixture(autouse=True)
    def _ios_runtime(self, monkeypatch):
        # ios_runtime looks up the launcher's C functions as it loads; load it with a fake CDLL.
        with monkeypatch.context() as patch_cdll:
            patch_cdll.setattr(ctypes, "CDLL", lambda name: _FakeProcess())
            # Imported after patching CDLL: the module binds the launcher's C symbols at import time.
            import ios_runtime  # noqa: PLC0415 - must import after patching ctypes.CDLL
        self.ios_runtime = ios_runtime
        for module in (android_patcher, android_display, android_calendar, android_mods):
            monkeypatch.setattr(module, "redirect", module.redirect)
        monkeypatch.setattr(android_display, "PLATFORM", android_display.PLATFORM)
        ios_runtime._adapt_patcher()

    def test_pod_log_includes_refusals_and_totals_only(self, monkeypatch):
        app = FastAPI()

        @app.get("/gift/room")
        def room():
            return {"room": 0}

        @app.post("/gift/send")
        def send():
            return JSONResponse({"error": "private details"}, status_code=400)

        @app.post("/users/{user_id}/edit/weapons/grant_all_missing")
        def grant():
            return {"applied": 5, "inventory_count": 99, "results": [{"weapon_id": 12345}]}

        logged = []
        with monkeypatch.context() as patch_log:
            patch_log.setattr(self.ios_runtime._process, "LunarLog", logged.append)
            client = TestClient(self.ios_runtime._log_edits(app))
            assert client.get("/gift/room?user=42").json() == {"room": 0}
            assert client.post("/gift/send").json() == {"error": "private details"}
            assert client.post("/users/42/edit/weapons/grant_all_missing").json()["applied"] == 5
            client.get("/unrelated")
        assert logged == [
            b"[Pods] gift/room HTTP 200 room=0",
            b"[Pods] gift/send HTTP 400",
            b"[Pods] grant_all_missing HTTP 200 applied=5 inventory_count=99",
        ]

    def test_display_offers_ios_choices(self):
        # MetalFX in place of Android's upscalers, and keeping the game's shape in a window or on a TV.
        offered = android_display._offered()
        assert [key for key, _ in offered["upscale"]] == ["off", "metalfx"]
        assert [key for key, _ in offered["window"]] == ["stretch", "fit"]
        assert offered == android_display.options("ios")  # as a computer's server offers them

    def test_mods_messages(self, monkeypatch):
        with monkeypatch.context() as patch_live:
            patch_live.setattr(android_runtime, "game_live", lambda: False)
            text = android_mods.saved_message("Saved.", True, {**android_mods.OFF})
        assert "tap Deploy" in text
        assert message(android_mods.redirect(message=text)) == text.replace("Close Pod Programs and tap Deploy.", IOS)

    def test_in_another_language(self):
        bunker_text.use({"pods.runtime.deploy": "Feche e toque em Deploy.", "pods.runtime.restart_ios": "Feche e reinicie o jogo."})
        try:
            assert message(android_mods.redirect(message="Salvo. Feche e toque em Deploy.")) == "Salvo. Feche e reinicie o jogo."
        finally:
            bunker_text.use(None)

    def test_new_day_message(self, monkeypatch):
        with monkeypatch.context() as patch_new_day:
            patch_new_day.setattr(android_patcher, "start_new_day", lambda: None)
            text = message(android_patcher.new_day())
        assert text.startswith("A new day has started"), text
        assert text.endswith(IOS), text

    def test_next_day_message(self, monkeypatch):
        state = {"loop": 1, "loopStart": android_calendar.start_of_day(1_700_000_000_000), "jumpMillis": 0, "speed": 1}
        with monkeypatch.context() as patch_calendar:
            patch_calendar.setattr(android_calendar, "read_state", lambda: dict(state))
            patch_calendar.setattr(android_calendar, "write_state", lambda s: None)
            patch_calendar.setattr(android_calendar, "now_ms", lambda: 1_700_000_000_000 + 3 * android_calendar.DAY)
            patch_calendar.setattr(android_patcher, "start_new_day", lambda: None)
            text = message(android_calendar.calendar_next_day())
        assert text.startswith("It is now "), text
        assert text.endswith(IOS), text
