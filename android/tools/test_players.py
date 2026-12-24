"""Choosing which player the game signs in as: Pod Programs → Users → Use this player.

Runs on a fresh save made from the server's own schema; needs fastapi (the
uv environment) in the host Python.
"""

import contextlib
import sqlite3
from pathlib import Path

import android_players
import pytest

ROOT = Path(__file__).resolve().parents[2]


def schema():
    text = (ROOT / "server/migrations/20260416182710_initial_schema.sql").read_text()
    return text.split("-- +goose Down")[0]


class TestUsePlayer:
    @pytest.fixture(autouse=True)
    def _save(self, tmp_path):
        self.save = tmp_path / "game.db"
        with contextlib.closing(sqlite3.connect(self.save)) as db, db:
            db.executescript(schema())
            for user, uuid in ((1, "phone"), (2, "old-phone")):
                db.execute("INSERT INTO users (user_id, uuid, player_id) VALUES (?, ?, ?)", (user, uuid, user))
            db.execute("INSERT INTO sessions VALUES ('s1', 1, 'phone', '2026-10-04T12:00:00Z')")
        self.backups = []

    def owners(self):
        with contextlib.closing(sqlite3.connect(self.save)) as db:
            users = dict(db.execute("SELECT uuid, user_id FROM users"))
            sessions = dict(db.execute("SELECT uuid, user_id FROM sessions"))
            return users, sessions

    def test_switch_swaps_ids_and_keeps_both_players(self):
        assert android_players.use_player(2, self.save, self.backups.append)
        users, sessions = self.owners()
        assert users == {"phone": 2, "old-phone": 1}
        # The game's existing sign-in now belongs to the chosen player.
        assert sessions == {"phone": 2}
        assert self.backups == ["player-switch"]

    def test_switch_back(self):
        android_players.use_player(2, self.save)
        android_players.use_player(1, self.save)
        assert self.owners()[0] == {"phone": 1, "old-phone": 2}

    def test_already_in_use_changes_nothing(self):
        assert not android_players.use_player(1, self.save, self.backups.append)
        assert self.backups == []
        assert self.owners()[0] == {"phone": 1, "old-phone": 2}

    def test_needs_a_sign_in_and_a_real_player(self):
        with pytest.raises(ValueError, match="not found"):
            android_players.use_player(9, self.save)
        with contextlib.closing(sqlite3.connect(self.save)) as db, db:
            db.execute("DELETE FROM sessions")
        with pytest.raises(ValueError, match="sign in"):
            android_players.use_player(2, self.save)

    def test_newest_sign_in_is_this_device(self):
        with contextlib.closing(sqlite3.connect(self.save)) as db, db:
            db.execute("INSERT INTO sessions VALUES ('s2', 2, 'old-phone', '2026-10-01T12:00:00Z')")
        # The newest sign-in was by 'old-phone', so player 2 is the one in use.
        assert not android_players.use_player(2, self.save)

    def test_new_player_frees_the_device_and_keeps_the_old_player(self):
        assert android_players.new_player(self.save, self.backups.append) == 1
        users, sessions = self.owners()
        assert "phone" not in users  # the next sign-in starts a new player
        assert sorted(users.values()) == [1, 2]  # nobody is deleted
        assert sessions == {"phone": 1}  # the device's ID is still known
        assert self.backups == ["player-switch"]
        assert android_players.new_player(self.save) is None  # already free
        # The old player can be chosen again.
        assert android_players.use_player(1, self.save)
        assert self.owners()[0]["phone"] == 1

    def test_delete_removes_the_player_and_everything_it_holds(self):
        with contextlib.closing(sqlite3.connect(self.save)) as db, db:
            for user in (1, 2):
                db.execute("INSERT INTO user_gem (user_id, paid_gem, free_gem) VALUES (?, 1, 2)", (user,))
            db.execute(
                "INSERT INTO sessions (rowid, session_key, user_id, uuid, expire_at) "
                "VALUES (0, 's0', 2, 'old-phone', '2026-09-01T12:00:00Z')"
            )  # an older sign-in of player 2
        android_players.delete_player(2, self.save, self.backups.append)
        assert self.backups == ["player-delete"]
        with contextlib.closing(sqlite3.connect(self.save)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                if any(col[1] == "user_id" for col in db.execute(f'PRAGMA table_info("{table}")')):
                    assert db.execute(f'SELECT count(*) FROM "{table}" WHERE user_id = 2').fetchone()[0] == 0, table  # noqa: S608 - table names come from sqlite_master
            assert db.execute("SELECT count(*) FROM user_gem WHERE user_id = 1").fetchone()[0] == 1  # the other player is untouched
        assert self.owners() == ({"phone": 1}, {"phone": 1})

    def test_delete_removes_friend_links_in_both_directions(self):
        with contextlib.closing(sqlite3.connect(self.save)) as db, db:
            db.executescript("""
                CREATE TABLE test_links(from_user_id INTEGER, to_user_id INTEGER);
                INSERT INTO test_links VALUES (1,2),(2,1),(1,3);
            """)
        android_players.delete_player(2, self.save)
        with contextlib.closing(sqlite3.connect(self.save)) as db:
            assert db.execute("SELECT * FROM test_links").fetchall() == [(1, 3)]

    def test_delete_rechecks_selection_after_backup(self):
        with pytest.raises(ValueError, match="signs in as"):
            android_players.delete_player(2, self.save, lambda reason: android_players.use_player(2, self.save))
        assert sorted(self.owners()[0].values()) == [1, 2]

    def test_the_player_in_use_and_unknown_players_are_not_deleted(self):
        with pytest.raises(ValueError, match="signs in as"):
            android_players.delete_player(1, self.save, self.backups.append)
        with pytest.raises(ValueError, match="not found"):
            android_players.delete_player(9, self.save, self.backups.append)
        assert self.backups == []
        assert sorted(self.owners()[0].values()) == [1, 2]
