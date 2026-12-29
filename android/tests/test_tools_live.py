"""Pod Programs opens while the game keeps running.

Pages that only show things, and settings the server or game read later, work as they are; a change to the save, the master data or the calendar stops the server for the change and starts it again after, sending the game back to its title screen; a change the game reads only as it launches first closes the game. Needs fastapi.
"""

import asyncio
import contextlib
import json
import re
from decimal import Decimal
from pathlib import Path

import android_gacha
import android_runtime
import bunker_text
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader
from lunar_base.web.services import backup_service

ROOT = Path(__file__).resolve().parents[2]


class Response:
    def __init__(self, status_code, body):
        self.status_code, self.body = status_code, body

    def json(self):
        return json.loads(self.body)


class Client:
    """Requests straight through the ASGI app, without an HTTP library."""

    def __init__(self, app):
        self.app = app

    def request(self, method, path):
        sent, out = [False], {"status": 0, "body": b""}

        async def receive():
            if sent[0]:
                return {"type": "http.disconnect"}
            sent[0] = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                out["status"] = message["status"]
            elif message["type"] == "http.response.body":
                out["body"] += message.get("body", b"")

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("127.0.0.1", 1),
            "server": ("127.0.0.1", 80),
        }
        asyncio.run(self.app(scope, receive, send))
        return Response(out["status"], out["body"])

    def get(self, path):
        return self.request("GET", path)

    def post(self, path):
        return self.request("POST", path)


class Game:
    def __init__(self, live=True, error="", pause_error="", resume_error=""):
        self.live, self.error, self.closed = live, error, 0
        self.pause_error, self.resume_error, self.events, self.titles = pause_error, resume_error, [], []

    def close(self):
        if self.error:
            return self.error
        self.closed += 1
        self.live = False
        return ""

    def pause(self):
        self.events.append("pause")
        return self.pause_error

    def resume(self, title=True):
        self.events.append("resume")
        self.titles.append(title)
        return self.resume_error


CHANGES = (
    "/users/1/edit/items/grant",
    "/users/1/use",
    "/backups/restore",
    "/patcher/apply",
    "/patcher/campaigns",
    "/patcher/welcome",
    "/patcher/calendar/on",
    "/something/new",
)


@pytest.fixture
def client():
    def make_client(game):
        app = FastAPI()
        calls = []

        def route(p):
            def handle():
                game.events.append(p)
                calls.append(p)
                if p == "/fails":
                    raise RuntimeError("the change failed")
                if p == "/refused":
                    return JSONResponse({"ok": False, "error": "Nothing to do"}, status_code=400)
                if p == "/back-with-error":
                    return RedirectResponse("/users/1?error=Not+valid", status_code=303)
                if p == "/back-with-message":
                    return RedirectResponse("/users/1?message=Saved", status_code=303)
                if p == "/unchanged":
                    return JSONResponse({"ok": True}, headers={"X-Bunker-Unchanged": "1"})
                if p == "/keep-playing":
                    return JSONResponse({"ok": True}, headers={"X-Bunker-Keep-Playing": "1"})
                return {"ok": True}

            return handle

        for path in (
            "/users/1/edit/items/grant",
            "/users/1/use",
            "/backups/restore",
            "/backups/create",
            "/patcher/apply",
            "/patcher/campaigns",
            "/patcher/welcome",
            "/patcher/calendar/on",
            "/patcher/calendar/view",
            "/patcher/calendar/off",
            "/patcher/calendar/timeline",
            "/gacha",
            "/gacha/roulette",
            "/gacha/preset",
            "/display",
            "/something/new",
            "/fails",
            "/refused",
            "/back-with-error",
            "/back-with-message",
            "/unchanged",
            "/keep-playing",
        ):
            app.post(path)(route(path))
        app.get("/users/1/edit/items")(lambda: {"page": True})
        android_runtime.install_game_guard(app, lambda: game.live, game.close, game.pause, game.resume)
        return Client(app), calls

    return make_client


class TestGameGuard:
    def test_pages_and_later_settings_leave_the_game_running(self, client):
        game = Game()
        c, calls = client(game)
        assert c.get("/users/1/edit/items").status_code == 200
        for path in ("/gacha", "/gacha/roulette", "/gacha/preset", "/display", "/patcher/calendar/timeline", "/backups/create"):
            assert c.post(path).status_code == 200, path
        assert len(calls) == 6
        assert "pause" not in game.events
        assert game.live
        assert game.closed == 0

    def test_changes_restart_the_server_around_them_and_the_game_plays_on(self, client):
        game = Game()
        c, calls = client(game)
        # Saves, players, restores, master data, the calendar, and anything not known to be safe.
        for path in CHANGES:
            assert c.post(path).status_code == 200, path
        assert calls == list(CHANGES)
        assert game.events == [e for path in CHANGES for e in ("pause", path, "resume")]
        assert game.live
        assert game.closed == 0

    def test_the_server_starts_again_when_a_change_fails(self, client):
        game = Game()
        c, _ = client(game)
        with contextlib.suppress(RuntimeError):
            c.post("/fails")
        assert game.events == ["pause", "/fails", "resume"]

    def test_only_a_change_that_went_through_sends_the_game_to_its_title_screen(self, client):
        game = Game()
        c, _ = client(game)
        for path in ("/users/1/edit/items/grant", "/back-with-message"):
            c.post(path)
        with contextlib.suppress(RuntimeError):
            c.post("/fails")  # failed part-way: the game loads the save again
        assert game.titles == [True, True, True]
        # Refused, sent back with an error, or marked unchanged: the server restarts, the game keeps its place.
        for path in ("/refused", "/back-with-error", "/unchanged"):
            c.post(path)
        assert game.titles == [True, True, True, False, False, False]
        assert game.events.count("pause") == game.events.count("resume")

    def test_a_gift_restarts_the_server_but_keeps_the_game_playing(self, client):
        # Pod Programs › Gift: the save changes (the server stops for it and
        # starts again), but the game reads gifts from the server on its next
        # call, so it stays where it is.
        game = Game()
        c, _ = client(game)
        assert c.post("/keep-playing").status_code == 200
        assert game.events == ["pause", "/keep-playing", "resume"]
        assert game.titles == [False]

    def test_a_failed_stop_refuses_the_change_and_says_why(self, client):
        game = Game(pause_error="The save could not be backed up")
        c, calls = client(game)
        r = c.post("/users/1/edit/items/grant")
        assert (r.status_code, r.json()) == (500, {"ok": False, "error": "The save could not be backed up"})
        assert calls == []
        assert game.events == ["pause"]

    def test_launch_only_changes_close_the_game_without_asking(self, client):
        game = Game()
        c, calls = client(game)
        assert c.get("/bunker/state").json() == {"live": True, "safe": sorted(android_runtime.LIVE_SAFE)}
        assert c.post("/patcher/calendar/off").status_code == 200
        assert calls == ["/patcher/calendar/off"]
        assert game.closed == 1
        assert "pause" not in game.events  # closed, not restarted around it
        assert not c.get("/bunker/state").json()["live"]
        assert c.post("/patcher/calendar/view").status_code == 200
        assert game.closed == 1

    def test_a_failed_close_says_why_and_the_change_waits(self, client):
        game = Game(error="The game could not be closed")
        c, calls = client(game)
        r = c.post("/patcher/calendar/view")
        assert (r.status_code, r.json()) == (500, {"ok": False, "error": "The game could not be closed"})
        assert calls == []

    def test_served_to_other_devices_launch_only_changes_ask_for_a_restart_on_each(self, client):
        # desktop_runtime.py --listen: the game runs on other devices, which cannot be closed from here.
        game = Game()
        c, _ = client(game)
        c.app.state.served = True
        c.app.post("/patcher/new-day")(lambda: {"next": android_runtime.next_step()})
        r = c.post("/patcher/new-day")
        assert r.json()["next"] == android_runtime.t("pods.runtime.restart_devices")
        assert (game.closed, game.events, game.titles) == (0, ["pause", "resume"], [True])
        assert android_runtime.next_step() != android_runtime.t("pods.runtime.restart_devices")

    def test_without_a_running_game_nothing_changes(self, client):
        game = Game(live=False)
        c, _ = client(game)
        assert c.post("/users/1/edit/items/grant").status_code == 200
        assert c.post("/patcher/calendar/view").status_code == 200
        assert "pause" not in game.events
        assert game.closed == 0

    def test_the_message_after_a_change_says_how_it_reaches_the_game(self):
        live = android_runtime.game_live
        try:
            android_runtime.game_live = lambda: True
            assert "title screen" in android_runtime.next_step()
            android_runtime.game_live = lambda: False
            assert "tap Deploy" in android_runtime.next_step()
        finally:
            android_runtime.game_live = live

    def test_restore_is_offered_while_the_game_runs(self):
        # Lunar Base disables Restore while it finds the game server listening;
        # here the restore itself asks to close the game first.
        backup_service.detect_lunar_tear_running = lambda: "lunar-tear gRPC server is listening on port 8003."
        android_runtime.adapt_services()
        assert not backup_service.detect_lunar_tear_running()

    def test_every_page_says_whether_the_game_runs(self):
        page = (ROOT / "overlays/python/web/templates/base.html").read_text(encoding="utf-8")
        assert "/bunker/state" in page
        assert "/bunker/close-game" not in page  # nothing to confirm
        # Summon Rates names its buttons "action", which hides a form's action property.
        assert "form.action" not in page


class TestSummonRatesForm:
    """The page's own defaults must pass the browser's checks, or Save does nothing."""

    def test_default_values_fit_their_fields(self):
        env = Environment(loader=FileSystemLoader(str(ROOT / "overlays/python/web/templates")), autoescape=True)
        bunker_text.install(env)
        s = dict(android_gacha.DEFAULTS)
        page = env.get_template("gacha.html").render(
            request=None,
            active="gacha",
            settings=s,
            presets=android_gacha.PRESETS,
            two_star=round(100 - s["fourStarPercent"] - s["threeStarPercent"], 3),
            message="",
            error="",
            roulette=list(zip(android_gacha.ROULETTE_GEMS, android_gacha.ROULETTE_DEFAULTS, strict=False)),
        )
        fields = re.findall(r'<input type="number"[^>]*>', page)
        assert fields
        for field in fields:
            step = re.search(r'step="([^"]+)"', field).group(1)
            value = re.search(r'value="([^"]*)"', field).group(1)
            if step == "any" or not value:
                continue
            assert Decimal(value) % Decimal(step) == 0, field
