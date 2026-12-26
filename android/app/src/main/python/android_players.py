"""Choose which player the game signs in as on this device.

The game signs in with an ID it created on this device, and Lunar Tear plays
the player that holds that ID. Using another player swaps the two players'
IDs, so the one that was in use is kept, not lost.
"""

from __future__ import annotations

import contextlib
import importlib
import secrets
import sqlite3
from urllib.parse import urlencode

import android_runtime as runtime
import bunker_text
from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from lunar_base.web import config
from pod_database import database_uri

router = APIRouter()
REASON = "player-switch"
DELETE_REASON = "player-delete"


def _device_id(db):
    """Return this device's ID: the one behind the newest sign-in, or None before the first."""
    row = db.execute("SELECT uuid FROM sessions ORDER BY rowid DESC LIMIT 1").fetchone()
    return row[0] if row else None


# A copy of a save from a Lunar Tear server (android_lunar) holds one player and no sign-in: that player is
# the one the game plays as.
LONE_PLAYER = False


def device_selection(db):
    """Return whether a sign-in exists and which saved player currently holds it."""
    try:
        row = db.execute(
            "SELECT u.user_id FROM (SELECT uuid FROM sessions ORDER BY rowid DESC LIMIT 1) AS last "
            "LEFT JOIN users AS u ON u.uuid = last.uuid"
        ).fetchone()
        if row is None and LONE_PLAYER:
            row = db.execute("SELECT user_id FROM users ORDER BY user_id LIMIT 1").fetchone()
    except sqlite3.Error:
        return False, None
    return row is not None, row[0] if row else None


def device_player():
    """The user_id the game signs in as on this device, or None."""
    if not config.GAME_DB_PATH.is_file():
        return None
    try:
        with contextlib.closing(sqlite3.connect(database_uri(config.GAME_DB_PATH, "mode=ro"), uri=True)) as db:
            return device_selection(db)[1]
    except sqlite3.Error:
        return None


def use_player(user_id: int, path=None, backup=None) -> bool:
    """Makes the game sign in as user_id on this device. False if it already does."""
    path = path or config.GAME_DB_PATH
    with contextlib.closing(sqlite3.connect(path)) as db:
        device = _device_id(db)
        if device is None:
            raise ValueError(bunker_text.t("pods.users.sign_in_first"))
        row = db.execute("SELECT uuid FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            raise ValueError(bunker_text.t("pods.users.player_not_found", id=user_id))
        chosen = row[0]
        if chosen == device:
            return False
        current = db.execute("SELECT user_id FROM users WHERE uuid = ?", (device,)).fetchone()
    if backup:
        backup(REASON)
    with contextlib.closing(sqlite3.connect(path)) as db, db:  # one transaction
        # IDs are unique, so the swap goes through a spare one.
        spare = "switch-" + secrets.token_hex(8)
        if current:
            db.execute("UPDATE users SET uuid = ? WHERE user_id = ?", (spare, current[0]))
        db.execute("UPDATE users SET uuid = ? WHERE user_id = ?", (device, user_id))
        if current:
            db.execute("UPDATE users SET uuid = ? WHERE user_id = ?", (chosen, current[0]))
        # Sign-ins follow their IDs, so the game's next request is already the chosen player.
        db.execute("UPDATE sessions SET user_id = ? WHERE uuid = ?", (user_id, device))
        if current:
            db.execute("UPDATE sessions SET user_id = ? WHERE uuid = ?", (current[0], chosen))
    return True


def new_player(path=None, backup=None) -> int | None:
    """Frees this device's ID so the game starts a new player on its next sign-in.

    The player that had the ID keeps everything under a spare ID, so it can be
    chosen again with Use this player. Returns that player's user_id.
    """
    path = path or config.GAME_DB_PATH
    with contextlib.closing(sqlite3.connect(path)) as db:
        device = _device_id(db)
        if device is None:
            raise ValueError(bunker_text.t("pods.users.sign_in_first"))
        row = db.execute("SELECT user_id FROM users WHERE uuid = ?", (device,)).fetchone()
    if row is None:
        return None  # Already free: the next sign-in starts a new player.
    if backup:
        backup(REASON)
    with contextlib.closing(sqlite3.connect(path)) as db, db:
        # The sign-in records stay: they are how Pod Programs knows this device's ID.
        db.execute("UPDATE users SET uuid = ? WHERE user_id = ?", ("spare-" + secrets.token_hex(8), row[0]))
    return row[0]


def delete_player(user_id: int, path=None, backup=None) -> None:
    """Deletes a saved player and everything it holds.

    Not the player this device signs in as: its sign-in is how Pod Programs knows this device's ID
    (start a new player or use another one first).
    """
    path = path or config.GAME_DB_PATH

    def check_player(db):
        if db.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone() is None:
            raise ValueError(bunker_text.t("pods.users.player_not_found", id=user_id))
        if device_selection(db)[1] == user_id:
            raise ValueError(bunker_text.t("pods.users.delete_in_use"))

    with contextlib.closing(sqlite3.connect(path)) as db:
        check_player(db)
        if backup:
            backup(DELETE_REASON)
        with db:
            db.execute("BEGIN IMMEDIATE")
            check_player(db)  # A switch during backup must never delete the active player.
            tables = db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name != 'users'").fetchall()
            for (name,) in tables:
                table = name.replace('"', '""')
                # Friend and Arena records can reference a player on either side.
                columns = [
                    col[1]
                    for col in db.execute(f'PRAGMA table_info("{table}")')
                    if col[1]
                    in {
                        "user_id",
                        "friend_user_id",
                        "from_user_id",
                        "to_user_id",
                        "attacker_user_id",
                        "defender_user_id",
                        "opponent_user_id",
                    }
                ]
                if columns:
                    where = " OR ".join(f'"{key}" = ?' for key in columns)
                    db.execute(f'DELETE FROM "{table}" WHERE {where}', [user_id] * len(columns))  # noqa: S608 - table name comes from the catalogue, values parameterised
            db.execute("DELETE FROM users WHERE user_id = ?", (user_id,))


def _back(user_id, **kwargs):
    return RedirectResponse(f"/users/{user_id}?" + urlencode(kwargs), status_code=303)


def _stop_if_running(message: str) -> None:
    from lunar_base.web.services import backup_service  # noqa: PLC0415 - defer Lunar Base web service import until running check

    if backup_service.detect_lunar_tear_running():
        raise ValueError(message)


@router.post("/users/{user_id}/use")
def use(user_id: int):
    """Switch the device's sign-in to the requested saved player."""
    from lunar_base.web.services import backup_service  # noqa: PLC0415 - defer Lunar Base web service import until switch request

    try:
        _stop_if_running(bunker_text.t("pods.users.stop_to_switch"))
        changed = use_player(user_id, backup=backup_service.create_backup)
    except Exception as exc:
        return _back(user_id, error=str(exc))
    if not changed:
        response = _back(user_id, message=bunker_text.t("pods.users.already_used"))
        response.headers["X-Bunker-Unchanged"] = "1"
        return response
    return _back(user_id, message=bunker_text.t("pods.users.switched") + " " + runtime.next_step())


@router.post("/users/{user_id}/delete")
def delete(user_id: int):
    """Delete a saved player and return to the player list."""
    from lunar_base.web.services import backup_service  # noqa: PLC0415 - defer Lunar Base web service import until delete request

    try:
        _stop_if_running(bunker_text.t("pods.users.stop_to_delete"))
        delete_player(user_id, backup=backup_service.create_backup)
    except Exception as exc:
        return _back(user_id, error=str(exc))
    return RedirectResponse("/users?" + urlencode({"message": bunker_text.t("pods.users.deleted", id=user_id)}), status_code=303)


@router.post("/users/new")
def new():
    """Free the device's ID so the game starts a new player on its next sign-in."""
    from lunar_base.web.services import backup_service  # noqa: PLC0415 - defer Lunar Base web service import until new-player request

    try:
        _stop_if_running(bunker_text.t("pods.users.stop_to_start"))
        kept = new_player(backup=backup_service.create_backup)
    except Exception as exc:
        return RedirectResponse("/users?" + urlencode({"error": str(exc)}), status_code=303)
    message = bunker_text.t("pods.users.new_started") + " " + runtime.next_step()
    if kept:
        message += " " + bunker_text.t("pods.users.kept", id=kept)
    return RedirectResponse("/users?" + urlencode({"message": message}), status_code=303)


def install(app):
    """Adds the route, and lets the player pages ask which player is in use."""
    app.include_router(router)
    for name in ("users",):
        env = importlib.import_module("lunar_base.web.routes." + name).templates.env
        env.globals["device_player"] = device_player
        env.globals["device_selection"] = device_selection
