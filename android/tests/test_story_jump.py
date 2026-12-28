"""Pod Programs › Story Jump: the Original calendar opening the chapter a save was jumped to (android_calendar.py) and the page (android_story.py), with the editing shim, backups and game data builds stubbed.

Needs the uv environment.
"""

import json
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import android_calendar as cal
import android_gift
import android_players
import android_runtime
import android_story as story
import bunker_text
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jinja2 import Environment, FileSystemLoader
from lunar_base.web import config

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "overlays/python/web"

# Chapter 15 is quest 301; chapter 16 is quests 305-306 (scenes 611, 612...).
TABLES = {
    "MainQuestSequence": [
        {"QuestId": 301, "MainQuestSequenceId": 15},
        {"QuestId": 305, "MainQuestSequenceId": 16},
        {"QuestId": 306, "MainQuestSequenceId": 16},
    ],
    "MainQuestSequenceGroup": [
        {"MainQuestSequenceId": 15, "MainQuestSequenceGroupId": 15},
        {"MainQuestSequenceId": 16, "MainQuestSequenceGroupId": 16},
    ],
    "MainQuestChapter": [
        {"MainQuestSequenceGroupId": 15, "MainQuestChapterId": 15},
        {"MainQuestSequenceGroupId": 16, "MainQuestChapterId": 16},
    ],
    "QuestScene": [{"QuestSceneId": 600, "QuestId": 301}, {"QuestSceneId": 611, "QuestId": 305}, {"QuestSceneId": 620, "QuestId": 306}],
}


def make_save(path, cleared, head):
    db = sqlite3.connect(path)
    db.executescript("""
        create table user_quests (user_id integer, quest_id integer, clear_count integer);
        create table user_main_quest (user_id integer, head_quest_scene_id integer);
    """)
    db.executemany("insert into user_quests values (1, ?, 1)", [(q,) for q in cleared])
    db.execute("insert into user_main_quest values (1, ?)", (head,))
    db.commit()
    db.close()


class TestCalendarReach:
    @pytest.fixture(autouse=True)
    def calendar_reach(self, monkeypatch):
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
            monkeypatch.setattr(cal, "table", lambda name: TABLES.get(name, []))
            yield
        finally:
            self._tmp.cleanup()

    def test_story_position_counts_as_reached(self):
        make_save(config.GAME_DB_PATH, [301], 611)
        assert cal.reached_chapters() == {15, 16}

    def test_no_save(self):
        assert cal.reached_chapters() == set()


class TestReopen:
    def run_with(self, monkeypatch, state):
        calls = []
        monkeypatch.setattr(cal, "read_state", lambda: state)
        monkeypatch.setattr(cal, "activate_loop", lambda s: calls.append("loop"))
        monkeypatch.setattr(cal, "build_view", lambda s: calls.append("view"))
        return cal.reopen_reached_chapters(), calls

    def test_calendar_off(self, monkeypatch):
        assert self.run_with(monkeypatch, None) == (False, [])

    def test_first_loop(self, monkeypatch):
        assert self.run_with(monkeypatch, {"loopStart": 1, "loop": 1}) == (True, ["loop"])

    def test_first_loop_with_original_dates(self, monkeypatch):
        assert self.run_with(monkeypatch, {"loopStart": 1, "loop": 1, "originalDates": True}) == (True, ["loop", "view"])

    def test_later_loop(self, monkeypatch):
        assert self.run_with(monkeypatch, {"loopStart": 1, "loop": 2}) == (False, [])


# A story for the page: route 1 (chapter 1: q1 q2), season 2 route 2
# (chapter 15: q301, chapter 16: q305 q306) or route 3 (chapter 23: q401),
# season 3 route 4 (chapter 31: q500).
PAGE_TABLES = {
    "MainQuestRoute": [
        {"MainQuestRouteId": 1, "MainQuestSeasonId": 1, "SortOrder": 1},
        {"MainQuestRouteId": 2, "MainQuestSeasonId": 2, "SortOrder": 1},
        {"MainQuestRouteId": 3, "MainQuestSeasonId": 2, "SortOrder": 2},
        {"MainQuestRouteId": 4, "MainQuestSeasonId": 3, "SortOrder": 1},
    ],
    "MainQuestChapter": [
        {"MainQuestChapterId": c, "MainQuestRouteId": r, "SortOrder": o, "MainQuestSequenceGroupId": c}
        for c, r, o in ((1, 1, 1), (15, 2, 1), (16, 2, 2), (23, 3, 1), (31, 4, 1))
    ],
    "MainQuestSequenceGroup": [{"MainQuestSequenceGroupId": c, "DifficultyType": 1, "MainQuestSequenceId": c} for c in (1, 15, 16, 23, 31)]
    + [{"MainQuestSequenceGroupId": 16, "DifficultyType": 2, "MainQuestSequenceId": 1016}],
    "MainQuestSequence": [
        {"MainQuestSequenceId": s, "SortOrder": o, "QuestId": q}
        for s, o, q in ((1, 1, 1), (1, 2, 2), (15, 1, 301), (16, 1, 305), (16, 2, 306), (23, 1, 401), (31, 1, 500), (1016, 1, 10305))
    ],
    "QuestScene": [{"QuestSceneId": q * 2, "QuestId": q, "SortOrder": q * 2} for q in (1, 2, 301, 305, 306, 401, 500)],
}


class TestPage:
    @pytest.fixture(autouse=True)
    def page_env(self, monkeypatch):
        self.story = story
        self._tmp = tempfile.TemporaryDirectory()
        try:
            self.dir = Path(self._tmp.name)
            # _position reads the scene index directly from the installed catalog.
            (self.dir / "EntityMQuestSceneTable.json").write_text(json.dumps(PAGE_TABLES["QuestScene"]))
            self.calls = []
            self.shim_reply = {
                "ok": True,
                "applied": 2,
                "data": {
                    "cleared": [305, 306],
                    "grants": [{"possession_type": 3, "possession_id": 4, "count": 1}],
                    "gems": 300,
                    "dry_run": False,
                },
            }

            def shim(payload):
                self.calls.append(("shim", payload["action"], payload["story"]))
                if isinstance(self.shim_reply, Exception):
                    raise self.shim_reply
                return self.shim_reply

            def backup(reason="story jump"):
                self.calls.append(("backup", reason))
                return f"backup_x_{reason}.db"

            def reopen():
                self.calls.append(("reopen",))
                if isinstance(self.reopen, Exception):
                    raise self.reopen
                return self.reopen

            self.reopen = True
            masterdata = self.dir / "masterdata"
            masterdata.mkdir()
            (masterdata / "EntityMQuestSceneTable.json").write_text(json.dumps(PAGE_TABLES["QuestScene"]), encoding="utf-8")
            monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
            monkeypatch.setattr(config, "MASTERDATA_DIR", masterdata)
            monkeypatch.setattr(cal, "table", lambda name: PAGE_TABLES.get(name, []))
            monkeypatch.setattr(story, "_shim", shim)
            monkeypatch.setattr(story, "_backup", backup)
            monkeypatch.setattr(story, "_name", lambda t, i: f"name {t}/{i}")
            monkeypatch.setattr(cal, "reopen_reached_chapters", reopen)
            make_save(config.GAME_DB_PATH, [1, 2, 301], 305 * 2)
            yield
        finally:
            self._tmp.cleanup()

    def test_jump_backs_up_first(self):
        out = self.story.jump(1, 500, 2)
        # A trial run first (it refuses before anything is written), then the backup, then the jump.
        assert [c[0] for c in self.calls] == ["shim", "backup", "shim", "reopen"]
        assert self.calls[0][1:] == ("story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": True})
        assert self.calls[2][1:] == ("story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": False})
        assert out["ok"]
        assert out["calendar"] == "rebuilt"
        assert out["backup"] == "backup_x_story jump.db"

    def test_preview_writes_nothing(self):
        self.shim_reply["data"]["dry_run"] = True
        out = self.story.preview(1, 500, 2)
        assert self.calls == [("shim", "story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": True})]
        assert out["cleared_count"] == 2
        assert out["chapters"] == "16"
        assert out["gems"] == 300
        assert out["grants"] == [{"kind": "Companion", "name": "name 3/4", "count": 1}]

    def test_refusal_surfaces(self):
        self.shim_reply = self.story.StoryError("the save is already at or past that point")
        with pytest.raises(self.story.StoryError, match="already at or past"):
            self.story.jump(1, 2, 2)
        assert ("reopen",) not in self.calls
        assert ("backup",) not in self.calls  # a refused jump leaves no backup behind

    def test_calendar_failure_keeps_jump(self):
        self.reopen = RuntimeError("disk full")
        out = self.story.jump(1, 500, 2)
        assert out["ok"]
        assert out["calendar"].startswith("failed"), out["calendar"]

    def test_calendar_not_needed(self):
        self.reopen = False
        assert self.story.jump(1, 500, 2)["calendar"] == "not needed"

    def test_chapters_states(self):
        view = self.story.chapters(1)
        assert view["route"] == 2
        rows = {c["id"]: c for s in view["seasons"] for c in s["chapters"]}
        assert rows[1]["state"] == "cleared"
        assert rows[15]["state"] == "cleared"
        assert rows[16]["state"] == "here"
        assert [(q["id"], q["state"]) for q in rows[16]["quests"]] == [(305, "here"), (306, "ahead")]
        assert rows[31]["state"] == "ahead"
        assert 23 not in rows  # route 3 isn't shown while route 2 is picked
        route3 = {c["id"]: c for s in self.story.chapters(1, 3)["seasons"] for c in s["chapters"]}
        assert route3[23]["state"] == "ahead"  # still in season 2: this save can switch
        assert route3[31]["state"] == "ahead"
        assert not view["settled"]

    def states(self, cleared, head, route=None):
        config.GAME_DB_PATH.unlink()
        make_save(config.GAME_DB_PATH, cleared, head * 2)
        view = self.story.chapters(1, route)
        return view, {q["id"]: q["state"] for s in view["seasons"] for c in s["chapters"] for q in c["quests"]}

    def test_season_1_is_behind_a_save_on_the_other_route(self):
        view, quests = self.states([1, 301], 305, 3)  # quest 2 was never cleared
        assert (quests[2], quests[401], quests[500]) == ("passed", "ahead", "ahead")
        assert view["taken"] == 2

    def test_past_season_2_the_route_is_settled(self):
        # Route 2 was begun, route 3 finished: route 3 is the one the save took.
        view, quests = self.states([1, 2, 301, 401], 500)
        assert (view["taken"], view["route"], view["settled"]) == (3, 3, True)
        assert quests[500] == "here"
        _, quests = self.states([1, 2, 301, 401], 500, 2)
        assert (quests[301], quests[305], quests[500]) == ("cleared", "passed", "here")

    def test_rewind_to_other_route(self):
        view, _ = self.states([1, 2, 301, 305, 306], 500, 3)
        targets = {q["id"] for s in view["seasons"] for c in s["chapters"] for q in c["quests"] if q["rewind"]}
        assert targets == {1, 2, 401}
        self.shim_reply["data"] = {"rewind": True, "reset_count": 3, "carried_count": 0}
        app = FastAPI()
        app.include_router(self.story.router)
        stops = []
        android_runtime.install_game_guard(
            app, lambda: True, lambda: "", pause=lambda: stops.append("pause") or "", resume=lambda title=True: stops.append("resume") or ""
        )
        client = TestClient(app)
        payload = {"quest_id": 401, "season2_route": 3, "rewind": True, "from_quest_id": 500}
        preview = client.post("/story/preview", json=payload)
        assert preview.json() == {"ok": True, **self.shim_reply["data"]}
        assert self.calls == [("shim", "story_jump", dict(payload, dry_run=True))]
        assert stops == []
        r = client.post("/users/1/story/rewind", json=payload)
        assert r.json()["backup"] == "backup_x_story rewind.db"
        assert self.calls[1:] == [
            ("shim", "story_jump", dict(payload, dry_run=True)),
            ("backup", "story rewind"),
            ("shim", "story_jump", dict(payload, dry_run=False)),
            ("reopen",),
        ]
        assert stops == ["pause", "resume"]

    def test_rewind_requires_current_head_and_matching_server(self):
        app = FastAPI()
        app.include_router(self.story.router)
        client = TestClient(app)
        payload = {"quest_id": 301, "season2_route": 2}
        assert client.post("/users/1/story/rewind", json=payload).status_code == 400
        assert not self.calls
        # An older server may return a forward preview for an unknown option.
        assert client.post("/users/1/story/rewind", json=dict(payload, from_quest_id=305)).status_code == 400
        assert len(self.calls) == 1 and self.calls[0][2]["dry_run"]

    def test_page_renders(self):
        app = FastAPI()
        app.include_router(self.story.router)
        r = TestClient(app).get("/users/1/story")
        assert r.status_code == 200, r.text[:500]
        assert "Story Jump" in r.text
        assert "Jump to start" in r.text
        # counts take the forms the language uses (Intl.PluralRules), not a one/other pair
        assert "new Intl.PluralRules(" in r.text
        assert 'gems: {"one": "{n} gem", "other": "{n} gems"}' in r.text

    def test_story_opens_the_player_in_use(self, monkeypatch):
        app = FastAPI()
        app.include_router(self.story.router)
        monkeypatch.setattr(android_players, "device_player", lambda: 2)
        r = TestClient(app).get("/story", follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/users/2/story"

    def test_preview_leaves_the_game_running(self):
        app = FastAPI()
        app.include_router(self.story.router)
        self.shim_reply["data"]["dry_run"] = True
        r = TestClient(app).post("/users/1/story/preview", json={"quest_id": 500, "season2_route": 2})
        assert r.status_code == 200
        assert not android_runtime.changed_game(r), "a preview sent the game back to its title screen"

    def test_a_preview_does_not_stop_the_game(self):
        """The page previews at /story/preview, which the guard lets through beside the game; a jump stops its server."""
        app = FastAPI()
        app.include_router(self.story.router)
        stops = []
        android_runtime.install_game_guard(
            app, lambda: True, lambda: "", pause=lambda: stops.append("pause") or "", resume=lambda title=True: stops.append("resume") or ""
        )
        self.shim_reply["data"]["dry_run"] = True
        client = TestClient(app)
        r = client.post("/story/preview", json={"user": 1, "quest_id": 500, "season2_route": 2})
        assert r.status_code == 200
        assert r.json()["cleared_count"] == 2
        assert self.calls == [("shim", "story_jump", {"quest_id": 500, "season2_route": 2, "dry_run": True})]
        assert stops == []
        assert '"/story/preview"' in (WEB / "templates" / "story_jump.html").read_text(encoding="utf-8")
        assert client.post("/users/1/story/jump", json={"quest_id": 500, "season2_route": 2}).status_code == 200
        assert stops == ["pause", "resume"]

    def test_reward_names_are_read_once(self, monkeypatch):
        """A preview names every reward: the names file is read once, and again when it changes."""
        names = self.dir / "names"
        names.mkdir()
        record = {"id": 7, "name": "Blade", "name_found": True}
        (names / "weapons.json").write_text(json.dumps({"records": [record]}), encoding="utf-8")
        monkeypatch.setattr(config, "NAMES_DIR", names)
        reads = []
        read_json = android_runtime.read_json
        monkeypatch.setattr(android_runtime, "read_json", lambda *a, **k: reads.append(a[0]) or read_json(*a, **k))
        assert [android_gift._name(android_gift.WEAPON, 7) for _ in range(3)] == ["Blade"] * 3
        assert android_gift._name(android_gift.WEAPON, 8) == "#8"
        assert len(reads) == 1
        (names / "weapons.json").write_text(json.dumps({"records": [dict(record, name="Longer blade")]}), encoding="utf-8")
        assert android_gift._name(android_gift.WEAPON, 7) == "Longer blade"
        assert android_gift._name(android_gift.MATERIAL, 1) == "#1"  # no such file

    def test_routes_report_refusal(self):
        app = FastAPI()
        app.include_router(self.story.router)
        self.shim_reply = self.story.StoryError("the save is already at or past that point")
        r = TestClient(app).post("/users/1/story/jump", json={"quest_id": 2, "season2_route": 2})
        assert r.status_code == 400
        assert r.json() == {"ok": False, "error": "the save is already at or past that point"}


def _story_view(route, taken, settled=False):
    """The page's data for a save on chapter 16: season 2 has two routes, seasons 1 and 3 one."""

    def chapter(cid, title, state):
        quests = [{"id": cid * 100 + i, "name": f"Quest {i}", "state": state} for i in range(1, 11)]
        return {"id": cid, "title": title, "state": state, "quests": quests, "start": quests[0]["id"] if state == "ahead" else 0}

    routes = [{"id": 2, "first": 15, "last": 22, "character": "Hina"}, {"id": 3, "first": 23, "last": 30, "character": "Yuzuki"}]
    first = 15 if route == 2 else 23
    return {
        "route": route,
        "taken": taken,
        "settled": settled,
        "head": 0,
        "seasons": [
            {"season": 1, "title": "The Girl and the Monster", "routes": [], "chapters": [chapter(1, "The Dream", "cleared")]},
            {
                "season": 2,
                "title": "The Sun and the Moon",
                "routes": routes,
                "chapters": [chapter(first + i, f"Chapter {first + i}", "ahead") for i in range(8)],
            },
            {
                "season": 3,
                "title": "The People and the World",
                "routes": [],
                "chapters": [chapter(31 + i, f"Chapter {31 + i}", "ahead") for i in range(8)],
            },
        ],
    }


SIZES = pytest.mark.parametrize("size", [(1280, 720), (844, 390), (390, 844), (340, 700)], ids=lambda size: f"{size[0]}x{size[1]}")


class TestRouteChoice:
    """The visual page in a browser: where the season-2 route is chosen, and what a jump says about it."""

    @pytest.fixture(autouse=True)
    def _page(self, page_factory):
        self.new_page, self.errors = page_factory, []
        yield
        assert not self.errors

    def open(self, view, width=1280, height=720, fragment="", *, visual=True):
        env = Environment(loader=FileSystemLoader(str(WEB / "templates")))  # noqa: S701
        bunker_text.install(env)
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace()), state=SimpleNamespace(visual=visual), cookies={"lunar_theme": "light"}
        )
        html = env.get_template("story_jump.html").render(request=request, active="story", user_id=1, view=view)
        page = self.new_page(viewport={"width": width, "height": height})
        page.on("pageerror", lambda error: self.errors.append(str(error)))

        def respond(route):
            path = urlparse(route.request.url).path
            if path == "/users/1/story":
                route.fulfill(body=html, content_type="text/html")
            elif path.endswith("/story/preview") and route.request.post_data_json.get("rewind"):
                route.fulfill(json={"ok": True, "rewind": True, "reset_count": 62, "carried_count": 0})
            elif path.endswith("/story/rewind"):
                route.fulfill(json={"ok": True, "rewind": True, "backup": "before.db", "calendar": "not needed"})
            elif path.endswith("/story/preview"):
                route.fulfill(json={"ok": True, "cleared_count": 3, "chapters": "16", "grants": [], "refs": [], "gems": 300})
            elif path.startswith("/static/") and (WEB / path[1:]).is_file():
                route.fulfill(path=str(WEB / path[1:]))
            elif path.startswith("/program-catalog/"):
                route.fulfill(json={"rows": {}, "collections": {}})
            elif route.request.resource_type == "image":
                route.fulfill(content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
            else:
                route.fulfill(json={})

        page.set_default_timeout(6000)
        page.route("**/*", respond)
        page.goto("http://bunker.test/users/1/story" + fragment)
        page.locator(".st-work .p-tab" if visual else ".sj-ch").first.wait_for()
        return page

    @SIZES
    def test_route_shows_only_with_season_2(self, size):
        page = self.open(_story_view(2, 2), *size)
        picker, tabs = page.locator(".st-route"), page.locator(".st-work .p-tab")
        for i, shown in ((1, True), (2, False), (1, True), (0, False)):
            tabs.nth(i).click()
            assert picker.is_visible() == shown, f"season {i + 1}"

    @SIZES
    def test_route_stands_clear_of_the_line_and_beside_its_help(self, size):
        page = self.open(_story_view(2, 2), *size)
        heights = []
        for tab in (1, 2):
            page.locator(".st-work .p-tab").nth(tab).click()
            box = page.evaluate("""() => {
                const r=s=>{const b=document.querySelector(s).getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,
                  m:(b.top+b.bottom)/2}};
                return {head:r('.v-head'),bar:r('.st-work .p-context'),pick:r('.st-route'),
                  info:r('.st-work .p-context details.info summary'),
                        wide:document.documentElement.scrollWidth-innerWidth};
            }""")
            heights.append(box["bar"]["b"] - box["bar"]["t"])
            if tab == 1:
                assert box["bar"]["b"] - box["pick"]["b"] >= 5, "the choice touches the line below"
                assert box["pick"]["t"] - box["head"]["b"] <= 16, "too much room above the choice"
                assert box["pick"]["m"] == pytest.approx(box["info"]["m"], abs=1.5)
                assert box["info"]["l"] - box["pick"]["r"] >= 6
            assert box["wide"] <= 0
        assert heights[0] == pytest.approx(heights[1], abs=1), "the page moves when the choice goes"

    def review(self, view, fragment):
        page = self.open(view, fragment=fragment)
        page.locator(".st-review:enabled").click()
        return page.locator("dialog[open]").inner_text()

    def test_review_says_what_happens_to_the_route(self):
        assert "moves the story to the displayed route" in self.review(_story_view(3, 2), "#season-3")
        assert "Yuzuki" in self.review(_story_view(3, 0), "#season-3")
        assert "moves the story" not in self.review(_story_view(2, 2), "#season-2")
        assert "Yuzuki" not in self.review(_story_view(3, 2, settled=True), "#season-3")

    def rewind_view(self):
        view = _story_view(3, 2, settled=True)
        view["head"] = 500
        ch = view["seasons"][1]["chapters"][0]
        ch.update(state="passed", start=0)
        for q in ch["quests"]:
            q.update(state="passed", rewind=True)
        return view

    def test_classic_rewind(self):
        page = self.open(self.rewind_view(), visual=False)
        page.get_by_role("button", name="Rewind to start").click()
        page.get_by_text("Quest clears to reset: 62").wait_for()
        page.locator("#sj-cancel").click()
        assert not page.locator("#sj-sheet").is_visible()
        page.locator('[data-chapter="23"] summary .t').click()
        page.locator('button[data-rewind][data-quest="2302"]').click()
        with page.expect_request("**/story/rewind") as request:
            page.get_by_role("button", name="Confirm rewind").click()
        assert request.value.post_data_json["quest_id"] == 2302
        assert request.value.post_data_json["from_quest_id"] == 500
        page.get_by_text("Backup: before.db").wait_for()

    @SIZES
    def test_rewind_review_and_confirm(self, size):
        view = self.rewind_view()
        ch = view["seasons"][1]["chapters"][0]
        page = self.open(view, *size, fragment="#season-2")
        page.locator(".st-entry .st-row").first.click()
        page.locator(".st-steps button").first.click()
        page.get_by_role("button", name="Review rewind").click()
        review = page.locator("dialog[open]")
        assert "Yuzuki" in review.inner_text() and "62" in review.inner_text() and "inventory" in review.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_request("**/story/rewind") as request:
            review.get_by_role("button", name="Confirm rewind").click()
        assert request.value.post_data_json == {
            "user": 1,
            "quest_id": ch["quests"][0]["id"],
            "season2_route": 3,
            "from_quest_id": 500,
            "rewind": True,
        }
        page.get_by_text("Backup: before.db").wait_for()
