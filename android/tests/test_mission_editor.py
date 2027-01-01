"""Pod Programs › Mission Editor (android_missions.py): the list read from the game data and the save, and what a change sends to the editing shim, with the shim and backups stubbed.

Needs the uv environment. The page's own tests need a browser; they skip without one.
"""

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import android_missions as missions
import bunker_text
import pytest
from jinja2 import Environment, FileSystemLoader
from lunar_base.web import config

WEB = Path(__file__).resolve().parents[2] / "overlays/python/web"
NOW = 1_700_000_000_000
TABLES = {
    "Mission": [  # out of order: the list follows the group's label order, then the mission's own
        {"MissionId": 12, "MissionGroupId": 1, "SortOrderInMissionGroup": 20, "ClearConditionValue": 5, "MissionTermId": 1},
        {"MissionId": 11, "MissionGroupId": 1, "SortOrderInMissionGroup": 10, "ClearConditionValue": 1, "MissionTermId": 1},
        {"MissionId": 13, "MissionGroupId": 1, "SortOrderInMissionGroup": 30, "ClearConditionValue": 3, "MissionTermId": 2},
        {"MissionId": 21, "MissionGroupId": 2, "SortOrderInMissionGroup": 10, "ClearConditionValue": 100, "MissionTermId": 1},
        {"MissionId": 99, "MissionGroupId": 9, "SortOrderInMissionGroup": 10, "ClearConditionValue": 1, "MissionTermId": 1},
    ],
    "MissionGroup": [
        {"MissionGroupId": 1, "MissionCategoryType": 1, "SortOrderInLabel": 1},
        {"MissionGroupId": 2, "MissionCategoryType": 2, "SortOrderInLabel": 1},
        {"MissionGroupId": 9, "MissionCategoryType": 8, "SortOrderInLabel": 1},
    ],  # a category the game never shows
    "MissionTerm": [
        {"MissionTermId": 1, "StartDatetime": 0, "EndDatetime": NOW + 1},
        {"MissionTermId": 2, "StartDatetime": NOW + 1, "EndDatetime": NOW + 2},
    ],
}
NAMES = {
    "records": [
        {"id": 11, "name": "Log in", "name_found": True},
        {"id": 12, "name": "Clear a quest 5 times", "name_found": True},
        {"id": 13, "name": "Mission 13", "name_found": False},
    ]
}


class TestMissionEditor:
    @pytest.fixture(autouse=True)
    def _mission_editor(self, tmp_path, monkeypatch):
        self.m = missions
        self.dir = tmp_path
        master, names = self.dir / "masterdata", self.dir / "names"
        master.mkdir()
        names.mkdir()
        for name, rows in TABLES.items():
            (master / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        (names / "missions.json").write_text(json.dumps(NAMES))
        db = sqlite3.connect(self.dir / "game.db")
        db.execute(
            "create table user_missions (user_id integer, mission_id integer, progress_value integer, mission_progress_status_type integer)"
        )
        db.executemany("insert into user_missions values (1, ?, ?, ?)", [(11, 1, 9), (12, 2, 1), (21, 100, 2)])
        db.commit()
        db.close()
        self.sent, self.backups = [], []

        def shim(payload):
            self.sent.append(payload)
            return {"ok": True, "applied": len(payload["mission_edit"]["missions"])}

        monkeypatch.setattr(config, "GAME_DB_PATH", self.dir / "game.db")
        monkeypatch.setattr(config, "MASTERDATA_DIR", master)
        monkeypatch.setattr(config, "NAMES_DIR", names)
        monkeypatch.setattr(missions, "_now", lambda: NOW)
        monkeypatch.setattr(missions, "_shim", shim)
        monkeypatch.setattr(missions, "_backup", lambda: self.backups.append(1) or "backup.db")

    def test_list(self):
        view = self.m.view(1, 1)
        assert view["rows"] == [
            [11, "Log in", 1, True, 9, 1],
            [12, "Clear a quest 5 times", 5, True, 1, 2],
            [13, "Mission 13", 3, False, 0, 0],
        ]
        assert view["counts"][1] == {"total": 3, "done": 1, "open": 2, "open_done": 1}
        assert view["counts"][2] == {"total": 1, "done": 1, "open": 1, "open_done": 1}
        assert 8 not in view["counts"]

    def test_complete_leaves_cleared_missions_alone(self):
        out = self.m.set_missions(1, "clear", [11, 12, 13, 99])
        assert self.sent[0]["action"] == "set_missions"
        assert self.sent[0]["mission_edit"] == {"status": 2, "missions": [{"id": 12, "target": 5}, {"id": 13, "target": 3}]}
        assert (out["changed"], out["backup"], len(self.backups)) == (2, "backup.db", 1)
        assert "2 missions completed" in out["message"]

    def test_complete_as_claimed(self):
        self.m.set_missions(1, "received", [12])
        assert self.sent[0]["mission_edit"] == {"status": 9, "missions": [{"id": 12, "target": 5}]}

    def test_reset_only_what_the_save_has(self):
        self.m.set_missions(1, "reset", [11, 12, 13])
        assert [m["id"] for m in self.sent[0]["mission_edit"]["missions"]] == [11, 12]
        assert self.sent[0]["mission_edit"]["status"] == 1

    def test_every_mission_open_now(self):
        self.m.set_missions(1, "clear", None, open_only=True)
        assert [m["id"] for m in self.sent[0]["mission_edit"]["missions"]] == [12]
        self.m.set_missions(1, "clear", None)
        assert [m["id"] for m in self.sent[1]["mission_edit"]["missions"]] == [12, 13]

    def test_nothing_to_change_writes_nothing(self):
        out = self.m.set_missions(1, "clear", [11, 21])
        assert (out["changed"], self.sent, self.backups) == (0, [], [])

    @pytest.mark.parametrize(
        ("status", "ids"),
        [
            pytest.param("done", [12], id="done"),
            pytest.param("clear", "12", id="clear-string"),
            pytest.param("clear", [True], id="clear-bool"),
            pytest.param("clear", ["12"], id="clear-string-list"),
        ],
    )
    def test_refusals(self, status, ids):
        with pytest.raises(self.m.MissionError):
            self.m.set_missions(1, status, ids)
        assert (self.sent, self.backups) == ([], [])

    def open_pass(self, points=None, missions=(), start=0):
        """Add last month's pass (1) and the one open from start (2), whose missions are 31 and 32, and what the save has of them."""
        tables = {name: [dict(row) for row in rows] for name, rows in TABLES.items()}
        for mission, group in ((31, 3), (32, 3), (41, 4)):
            tables["Mission"].append(
                {
                    "MissionId": mission,
                    "MissionGroupId": group,
                    "SortOrderInMissionGroup": mission,
                    "ClearConditionValue": 3,
                    "MissionTermId": 1,
                }
            )
        tables["MissionGroup"] += [
            {"MissionGroupId": 3, "MissionCategoryType": 10, "SortOrderInLabel": 1},
            {"MissionGroupId": 4, "MissionCategoryType": 10, "SortOrderInLabel": 2},
        ]
        tables["MissionPass"] = [
            {"MissionPassId": 1, "StartDatetime": 0, "EndDatetime": NOW},
            {"MissionPassId": 2, "StartDatetime": start, "EndDatetime": NOW + 1},
        ]
        tables["MissionPassMissionGroup"] = [{"MissionPassId": 1, "MissionGroupId": 4}, {"MissionPassId": 2, "MissionGroupId": 3}]
        for name, rows in tables.items():
            (self.dir / "masterdata" / f"EntityM{name}Table.json").write_text(json.dumps(rows))
        db = sqlite3.connect(self.dir / "game.db")
        db.execute("create table user_bunker_ext (user_id integer primary key, data text)")
        passes = {"1": {"missionPassId": 1, "point": 900}} | ({"2": {"missionPassId": 2, "point": points}} if points is not None else {})
        db.execute("insert into user_bunker_ext values (1, ?)", (json.dumps({"missionPass": passes}),))
        db.executemany("insert into user_missions values (1, ?, ?, ?)", missions)
        db.commit()
        db.close()

    def test_reset_pass_takes_the_open_pass_and_its_missions(self):
        self.open_pass(points=1500, missions=[(31, 3, 9), (32, 0, 1), (41, 3, 9)])
        assert self.m.view(1)["pass"] == {"points": 1500, "missions": 1}
        out = self.m.reset_pass(1)
        assert self.sent[0]["action"] == "set_missions"
        assert self.sent[0]["mission_edit"] == {"status": 1, "pass": 2, "missions": [{"id": 31, "target": 3}]}
        assert (out["ok"], out["message"], len(self.backups)) == (True, "Mission pass reset. Backup: backup.db", 1)

    def test_reset_pass_with_points_alone(self):
        self.open_pass(points=100)
        self.m.reset_pass(1)
        assert self.sent[0]["mission_edit"] == {"status": 1, "pass": 2, "missions": []}

    def test_reset_pass_with_nothing_done_writes_nothing(self):
        self.open_pass()
        assert self.m.view(1)["pass"] == {"points": 0, "missions": 0}
        out = self.m.reset_pass(1)
        assert (out["changed"], self.sent, self.backups) == (0, [], [])

    def test_no_pass_open(self):
        # The Original calendar's first months, and game data without the tables.
        assert self.m.view(1)["pass"] is None
        self.open_pass(points=1500, missions=[(31, 3, 9)], start=NOW + 1)
        assert self.m.view(1)["pass"] is None
        assert (self.m.reset_pass(1)["changed"], self.sent, self.backups) == (0, [], [])

    def test_set_route_resets_the_pass(self):
        self.open_pass(points=1500)
        assert self.m.set_route(1, {"pass": True}).status_code == 200
        assert self.sent[0]["mission_edit"]["pass"] == 2


@pytest.fixture
def mission_page(page_factory):
    """Open the page with stand-in answers: a Normal tab and the pass's two, in the chosen design."""
    env = Environment(loader=FileSystemLoader(str(WEB / "templates")), autoescape=True)
    bunker_text.install(env)
    state = SimpleNamespace(posts=[], errors=[], current={"points": 1500, "missions": 14})
    tabs = [
        {"id": c, "name": name, "total": 1, "done": 1, "open": 1, "open_done": 1}
        for c, name in ((2, "Normal"), (9, "Daily"), (10, "Special"))
    ]

    def open_page(*, visual, width=1280, height=720):
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace()), state=SimpleNamespace(visual=visual), cookies={"lunar_theme": "light"}
        )
        html = env.get_template("mission_editor.html").render(request=request, active="missions", user_id=1, tabs=tabs)
        page = page_factory(viewport={"width": width, "height": height})
        page.on("pageerror", lambda error: state.errors.append(str(error)))

        def respond(route):
            path = urlparse(route.request.url).path
            if route.request.method == "POST":
                state.posts.append((path, route.request.post_data_json))
                state.current = {"points": 0, "missions": 0}
                route.fulfill(json={"ok": True, "changed": 15, "message": "Mission pass reset."})
            elif path == "/users/1/missions":
                route.fulfill(body=html, content_type="text/html")
            elif path == "/users/1/missions/list":
                counts = {t["id"]: {k: t[k] for k in ("total", "done", "open", "open_done")} for t in tabs}
                row = [2002401, "Log in on 3 different days", 3, True, 9, 3]
                route.fulfill(json={"counts": counts, "rows": [row], "overview": {}, "pass": state.current})
            elif path.startswith("/static/") and (WEB / path[1:]).is_file():
                route.fulfill(path=str(WEB / path[1:]))
            else:
                route.fulfill(json={})

        page.set_default_timeout(4000)
        page.route("**/*", respond)
        page.goto("http://bunker.test/users/1/missions")
        page.locator("text=Log in on 3 different days").first.wait_for()
        return page

    state.open = open_page
    yield state
    assert not state.errors


class TestResetPassButton:
    def tab(self, page, category):
        page.locator(f'button[data-category="{category}"]').click()

    def test_shown_on_the_pass_tabs_only(self, mission_page):
        for visual in (False, True):
            page = mission_page.open(visual=visual)
            button = page.locator("[data-pass]")
            assert not button.is_visible()
            for category in (9, 10):
                self.tab(page, category)
                assert button.is_visible()
            self.tab(page, 2)
            assert not button.is_visible()

    def test_hidden_without_an_open_pass(self, mission_page):
        mission_page.current = None
        page = mission_page.open(visual=True)
        self.tab(page, 9)
        page.wait_for_load_state("networkidle")
        assert not page.locator("[data-pass]").is_visible()

    def test_classic_asks_first(self, mission_page):
        page, asked = mission_page.open(visual=False), []
        self.tab(page, 10)
        page.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
        page.locator("[data-pass]").click()
        assert "unclaimed rewards are lost" in asked[0]
        assert mission_page.posts == []
        page.once("dialog", lambda d: d.accept())
        page.locator("[data-pass]").click()
        page.locator("text=Mission pass reset.").first.wait_for()
        assert mission_page.posts == [("/users/1/missions/set", {"pass": True})]

    def test_review_shows_what_goes(self, mission_page):
        page = mission_page.open(visual=True)
        self.tab(page, 9)
        page.locator("[data-pass]").click()
        dialog = page.locator("dialog[open]")
        text = dialog.inner_text()
        assert "1,500 → 0" in text
        assert "unclaimed rewards are lost" in text
        assert mission_page.posts == []
        dialog.locator(".p-main").click()
        page.locator("text=Mission pass reset.").first.wait_for()
        assert mission_page.posts == [("/users/1/missions/set", {"pass": True})]
        # Nothing is left to reset: the button says so and sends nothing.
        page.locator("[data-pass]").click()
        page.locator("text=Nothing to change.").first.wait_for()
        assert len(mission_page.posts) == 1

    @pytest.mark.parametrize(("width", "height"), [(1280, 720), (1024, 600), (844, 390), (390, 844)])
    def test_the_bottom_row_fits(self, mission_page, width, height):
        page = mission_page.open(visual=True, width=width, height=height)
        self.tab(page, 9)
        boxes = [b.bounding_box() for b in page.locator(".ms-footer .me-acts button").all()]
        assert len(boxes) == 3
        assert len({round(b["y"]) for b in boxes}) == 1, "the three buttons share a row"
        assert all(b["x"] >= 0 and b["x"] + b["width"] <= width for b in boxes)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
