"""Pod Programs on a Lunar Tear server (android_lunar).

The save's pages are read only, this device's own settings and the Lunar Tear programs still work, and the
copy of the save is taken again after a change.
"""

import contextlib
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

import android_lunar
import android_players
import bunker_text
import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "overlays/python/web/templates"


@pytest.fixture
def lunar(monkeypatch):
    """The mode on a small app; calls records what was asked of the forwarder, answers what it says."""
    calls, answers = [], {"status": {"host": "play.example", "signedIn": True}}

    def call(path, query="", *, post=False, timeout=0):
        calls.append(("POST " if post else "GET ") + path + ("?" + query if query else ""))
        return answers.get(path, {"ok": True})

    monkeypatch.setattr(android_lunar, "call", call)
    app = FastAPI()
    for path in ("/display", "/users/1/items", "/lunar/api/x", "/bunker/state", "/decks/prepare", "/decks/write"):
        app.post(path)(lambda: PlainTextResponse("changed"))
    app.get("/users")(lambda: PlainTextResponse("players"))
    android_lunar.install(app, "http://127.0.0.1:1/")
    yield TestClient(app, follow_redirects=False), calls, answers, app
    android_lunar.leave()


class TestReadOnly:
    def test_the_mode_is_on_only_between_install_and_leave(self, lunar):
        assert android_lunar.active() and android_players.LONE_PLAYER
        assert lunar[3].state.lunar_tear == "play.example"
        android_lunar.leave()
        assert not android_lunar.active() and not android_players.LONE_PLAYER

    def test_a_change_to_the_save_is_refused(self, lunar):
        client = lunar[0]
        answer = client.post("/users/1/items", headers={"accept": "application/json"})
        assert answer.status_code == 409 and answer.json()["ok"] is False
        assert "Lunar Tear" in answer.json()["error"]

    def test_a_form_goes_back_to_its_page(self, lunar):
        answer = lunar[0].post(
            "/users/1/items", headers={"accept": "text/html", "referer": "http://testserver/users/1/edit/items?tab=gems"}
        )
        assert (answer.status_code, answer.headers["location"]) == (303, "/users/1/edit/items")
        # never to another site
        answer = lunar[0].post("/users/1/items", headers={"accept": "text/html", "referer": "http://elsewhere.example//evil"})
        assert answer.headers["location"] == "/"

    def test_this_devices_settings_and_the_lunar_programs_still_change(self, lunar):
        for path in ("/display", "/bunker/state", "/decks/prepare"):
            assert lunar[0].post(path).text == "changed"
        assert lunar[0].post("/decks/write").status_code == 409

    def test_reading_is_never_refused(self, lunar):
        assert lunar[0].get("/users").text == "players"

    def test_the_programs_with_a_lunar_one_in_their_place_lead_there(self, lunar):
        assert lunar[0].get("/story").headers["location"] == "/lunar/story"
        assert lunar[0].get("/backups").headers["location"] == "/lunar/copy"
        assert lunar[0].get("/lunar/nothing").headers["location"] == "/"


class TestForwarder:
    def test_a_question_is_passed_on(self, lunar):
        client, calls, answers, _ = lunar
        answers["story/preview"] = {"ok": True, "count": 26}
        assert client.get("/lunar/api/story/preview?quest=11&route=0").json() == {"ok": True, "count": 26}
        assert calls[-1] == "GET story/preview?quest=11&route=0"

    def test_the_copy_is_taken_again_after_a_change(self, lunar):
        client, calls, answers, _ = lunar
        answers["gems"] = {"ok": True, "bought": 2}
        assert client.post("/lunar/api/gems?target=5000").json()["bought"] == 2
        assert calls[-2:] == ["POST gems?target=5000", "POST mirror"]

    def test_rewind_refreshes_the_copy_only_after_confirmation(self, lunar):
        client, calls, answers, _ = lunar
        answers["story/review"] = {"ok": True, "reset": 64, "ticket": "preview"}
        query = "?quest=401&route=3"
        assert client.post("/lunar/api/story/review" + query).json()["reset"] == 64
        assert calls[-1] == "POST story/review" + query
        confirm = "story/rewind" + query + "&ticket=preview"
        answers["story/rewind"] = {"ok": False, "error": "stale"}
        assert not client.post("/lunar/api/" + confirm).json()["ok"]
        assert calls[-1] == "POST " + confirm
        answers["story/rewind"] = {"ok": True}
        assert client.post("/lunar/api/" + confirm).json()["ok"]
        assert calls[-2:] == ["POST " + confirm, "POST mirror"]

    def test_not_after_one_that_failed_or_changed_nothing_on_the_server(self, lunar):
        client, calls, answers, _ = lunar
        answers["gems"] = {"ok": False, "error": "the server refused"}
        assert client.post("/lunar/api/gems?target=5000").json()["error"] == "the server refused"
        assert calls[-1] == "POST gems?target=5000"
        client.post("/lunar/api/adopt")
        assert calls[-1] == "POST adopt"

    def test_a_forwarder_that_is_away_is_an_answer_too(self, monkeypatch):
        monkeypatch.setattr(android_lunar, "_OPS", "http://127.0.0.1:1")
        answer = android_lunar.call("status", timeout=1)
        assert answer["ok"] is False and answer["error"]

    def test_only_a_programs_name_is_asked_for(self, monkeypatch):
        monkeypatch.setattr(android_lunar, "_OPS", "http://127.0.0.1:1")
        monkeypatch.setattr(android_lunar.urllib.request, "urlopen", lambda *a, **k: pytest.fail("asked"))
        for path in ("../server", "story/../../x", "a/b/c", "", "Status", "x?y"):
            assert android_lunar.call(path)["ok"] is False

    def test_the_scripts_words_keep_their_fields(self):
        words = android_lunar._words()
        assert "{level}" in words["mirror_done"] and "{left}" in words["claim_left"]
        assert "{reset}" in words["rewind_counts"] and "{carried}" in words["rewind_counts"]
        assert all(not text.startswith("pods.lunar.") for text in words.values())


class TestPlayer:
    def schema(self):
        return (ROOT / "server/migrations/20260416182710_initial_schema.sql").read_text().split("-- +goose Down")[0]

    def test_the_copys_only_player_is_the_one_shown(self, tmp_path, monkeypatch):
        with contextlib.closing(sqlite3.connect(tmp_path / "game.db")) as db, db:
            db.executescript(self.schema())
            db.execute("INSERT INTO users (user_id, uuid, player_id) VALUES (7, 'phone', 7)")
            assert android_players.device_selection(db) == (False, None)  # a save of this device: no sign-in yet
            monkeypatch.setattr(android_players, "LONE_PLAYER", True)
            assert android_players.device_selection(db) == (True, 7)


class TestPages:
    def test_story_rewind_reviews_the_start_and_discards_old_confirmation(self, lunar, page_factory):
        client, calls, answers, _ = lunar
        answers["status"]["ready"] = True
        answers["story/targets"] = {
            "ok": True,
            "targets": [
                {"quest": 305, "start": 301, "route": 2, "label": "Hina"},
                {"quest": 405, "start": 401, "route": 3, "label": "Yuzuki"},
            ],
        }
        answers["story/review"] = {"ok": True, "ticket": "test", "reset": 64, "carried": 0}
        page = page_factory(viewport={"width": 390, "height": 760})
        page.set_default_timeout(5000)

        def respond(route):
            url = urlsplit(route.request.url)
            if url.path.startswith("/lunar/"):
                result = client.request(route.request.method, url.path + "?" + url.query)
                route.fulfill(body=result.content, content_type=result.headers["content-type"])
            elif url.path.startswith("/static/") and (TEMPLATES.parent / url.path[1:]).is_file():
                route.fulfill(path=str(TEMPLATES.parent / url.path[1:]))
            else:
                route.fulfill(json={})

        page.route("**/*", respond)
        page.goto("http://bunker.test/lunar/story")
        page.locator("#target").select_option(label="Hina")
        page.locator("#reviewRewind").click()
        page.locator("#confirmRewind").wait_for()
        assert "Hina" in page.locator("#out").inner_text()
        page.locator("#target").select_option(label="Yuzuki")
        assert not page.locator("#confirmRewind").is_visible()
        page.locator("#reviewRewind").click()
        page.locator("#confirmRewind").wait_for()
        assert "Yuzuki" in page.locator("#out").inner_text()
        assert "64" in page.locator("#out").inner_text()
        page.locator("#confirmRewind").click()
        page.get_by_text("Story rewound.", exact=False).wait_for()
        assert calls[-3:] == [
            "POST story/review?quest=401&route=3",
            "POST story/rewind?quest=401&route=3&ticket=test",
            "POST mirror",
        ]

    def test_the_list_puts_the_lunar_programs_first_and_turns_the_rest_off(self):
        page = (TEMPLATES / "index.html").read_text(encoding="utf-8")
        for view in android_lunar.VIEWS:
            assert f'href="/lunar/{view}"' in page
        for program in ("patcher", "backups", "language", "textures", "gacha", "mods", "gift"):
            assert re.search(r'bunker_only\("/' + program + '"', page), program
        for program in ("display", "controller", "users", "items", "costumes", "weapons", "decks"):
            assert re.search(r'\{\{ program\("/' + program + '"', page), program

    def test_what_would_change_the_save_is_off_on_its_pages(self):
        page = (TEMPLATES / "base.html").read_text(encoding="utf-8")
        script = page[page.index("data-lunar-copy") : page.index("{% if message %}")]
        # the classic forms, the new design's action buttons, and only the write in Deck Builder
        for control in (
            'form[method="post" i]',
            ".p-main",
            ".grant-form",
            ".me-acts button",
            ".ms-mark input",
            ".v-gear-bulk button",
            '"#w-go,#w-yes"',
        ):
            assert control in script, control
        assert 'attributeFilter: ["disabled"]' in script  # a page's own script cannot turn one on again
        assert "queueMicrotask(off)" in script  # at once, also while the page is not being drawn
        assert "{% endif %}" in script[script.index("</script>") :]  # only where the note is: not Display or Controller

    def test_every_program_has_its_part_of_the_page_and_its_words(self):
        page = (TEMPLATES / "lunar.html").read_text(encoding="utf-8")
        for button in ("mirror", "adopt", "gems", "packs", "levelup", "preview", "jump", "reviewRewind", "confirmRewind", "claim"):
            assert f'id="{button}"' in page
        for key in set(re.findall(r'"(pods\.lunar\.[a-z_]+)"', page + (TEMPLATES / "index.html").read_text(encoding="utf-8"))):
            assert bunker_text.t(key) != key, key
        for view in android_lunar.VIEWS:
            if view != "story":
                assert bunker_text.t(f"pods.lunar.{view}") != f"pods.lunar.{view}"
                assert bunker_text.t(f"pods.lunar.{view}_text") != f"pods.lunar.{view}_text"
