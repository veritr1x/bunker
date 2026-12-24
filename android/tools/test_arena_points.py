"""Pod Programs › Players › Arena points (android_arena.py).

The save is backed up before the editing shim's "set_arena_points" (bunker_arena_points.go), out
of range points are refused before either, and the player page shows the
points the save holds. The shim and backups are stubbed. Needs the uv
environment.
"""

import json
import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import unquote_plus

import android_arena as arena
import bunker_text
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lunar_base.web import config
from lunar_base.web.services import backup_service
from lunar_base.web.services.userdata_service import UserDetail


def make_save(path, data=None):
    db = sqlite3.connect(path)
    db.execute("create table user_bunker_ext (user_id integer primary key, data text not null default '{}')")
    if data is not None:
        db.execute("insert into user_bunker_ext values (1, ?)", (json.dumps(data),))
    db.commit()
    db.close()


@pytest.fixture
def arena_env(tmp_path, monkeypatch):
    calls = []

    def shim(payload):
        calls.append(("shim", payload))
        return {"ok": True, "applied": 1, "data": {"point": payload["arena_points"], "season_id": 202037, "rank": 1}}

    def create_backup(reason="manual"):
        calls.append(("backup", reason))
        return SimpleNamespace(filename="backup_x_arena points.db")

    monkeypatch.setattr(config, "GAME_DB_PATH", tmp_path / "game.db")
    monkeypatch.setattr(config, "find_master_data_bin", lambda: tmp_path / "master.bin.e")
    monkeypatch.setattr(arena, "_shim", shim)
    monkeypatch.setattr(backup_service, "create_backup", create_backup)
    make_save(tmp_path / "game.db", {"pvp": {"point": 1234}})
    return SimpleNamespace(dir=tmp_path, calls=calls)


@pytest.fixture
def client(arena_env):
    app = FastAPI()
    app.include_router(arena.router)
    return TestClient(app)


class TestArenaPoints:
    def test_set_points_backs_up_then_calls_shim(self, arena_env):
        out = arena.set_points(1, 52000)
        assert arena_env.calls == [
            ("backup", "arena points"),
            (
                "shim",
                {
                    "action": "set_arena_points",
                    "db_path": str(config.GAME_DB_PATH),
                    "master_data_path": str(arena_env.dir / "master.bin.e"),
                    "user_id": 1,
                    "arena_points": 52000,
                },
            ),
        ]
        assert out == {"ok": True, "point": 52000, "rank": 1, "backup": "backup_x_arena points.db"}

    def test_out_of_range_refused_without_backup(self, client, arena_env):
        for points in (-1, 1000000):
            with pytest.raises(arena.ArenaError):
                arena.set_points(1, points)
        r = client.post("/users/1/arena-points", data={"points": "abc"}, follow_redirects=False)
        assert r.status_code == 303
        assert "error=" in r.headers["location"]
        assert arena_env.calls == []

    def test_current_points_reads_save(self, arena_env):
        assert arena.current_points(1) == 1234
        assert arena.current_points(2) == 0  # no row
        make_save(arena_env.dir / "empty.db", {})
        assert arena.current_points(1, db_path=arena_env.dir / "empty.db") == 0
        assert arena.current_points(1, db_path=arena_env.dir / "missing.db") == 0

    def test_points_above_the_ladder_accepted(self, arena_env):
        out = arena.set_points(1, 52136)  # one win past 52,049 on the iPad
        assert out["point"] == 52136

    def test_route_redirects_with_message(self, client):
        r = client.post("/users/1/arena-points", data={"points": "52000"}, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"].startswith("/users/1?message="), r.headers["location"]
        assert "52,000" in unquote_plus(r.headers["location"])

    def test_player_page_shows_points(self, arena_env, monkeypatch):
        bunker_text.install_everywhere()  # the page helpers the app installs at start-up (android_runtime.create_app)
        # Import after install_everywhere(): this module builds its Jinja2Templates at import.
        from lunar_base.web.routes import users  # noqa: PLC0415 - import after install_everywhere() builds templates

        detail = UserDetail(
            user_id=1,
            uuid="u",
            player_id=1,
            name="",
            message="",
            register_at=datetime(2026, 1, 1, tzinfo=UTC),
            last_login_at=None,
            total_login_count=1,
            level=100,
            exp=0,
            paid_gem=0,
            free_gem=0,
            inventory_counts=[],
            stackables=[],
        )
        app = FastAPI()
        app.include_router(users.router)
        monkeypatch.setattr(users.userdata_service, "get_user_detail", lambda user_id, **_: detail)
        r = TestClient(app).get("/users/1")
        assert r.status_code == 200, r.text[:500]
        assert "Arena points" in r.text
        assert 'action="/users/1/arena-points"' in r.text
        assert 'name="points" min="0" max="999999" step="1" value="1234"' in r.text
