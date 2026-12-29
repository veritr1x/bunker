"""Content campaigns on small MasterMemory tables, without a save or game assets."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import android_calendar as calendar
import android_campaigns as campaigns
import android_challenges as challenges
import android_content as content
import android_gift as gift
import android_patcher as patcher
import android_welcome as welcome
import msgpack
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lunar_base.web import config
from patcher import patch_masterdata as pm

START = 1_620_000_000_000
END = 1_640_000_000_000
NOW = 1_800_000_000_000
FUTURE = 2_200_000_000_000


def _master(path, *, patched):
    end = pm.TARGET_END_MS if patched else END
    tables = {
        "m_quest_campaign_target_group": [[1, 1, 1, 0], [2, 1, 3, 3], [3, 1, 3, 3], [3, 2, 3, 4]],
        "m_quest_campaign_effect_group": [[1, 3, 500, 0], [2, 1, 500, 0], [3, 1, 1500, 0], [4, 5, 1000, 7], [5, 1, 1000, 0]],
        "m_quest_campaign": [
            [1, 1, 1, START, end, 1],
            [2, 2, 2, START, end, 1],
            [3, 2, 3, START, END, 1],
            [4, 2, 5, FUTURE, END, 1],  # never offered
            [5, 1, 1, START, end, 3],  # beginner
            [6, 2, 3, START, end, 2],  # comeback
            [7, 3, 2, START, end, 1],  # multi-target
            [8, 2, 4, START, end, 1],  # bonus items
            [9, 2, 99, START, end, 1],  # missing effect
        ],
        "m_enhance_campaign_target_group": [[1, 1, 3, 0], [2, 1, 1, 0], [3, 1, 2, 0]],
        "m_enhance_campaign": [
            [1, 1, 2, 300, FUTURE, end, 1],  # Global's first memoir run has a future start
            [2, 1, 2, 300, START, END, 1],
            [3, 2, 1, 400, START, end, 1],  # JP's base replacement
            [4, 2, 2, 200, START, end, 1],
            [5, 3, 2, 200, START, end, 1],
            [6, 1, 2, 800, START, end, 2],
        ],
        "m_mom_banner": [[123, 42]],
    }
    _write(path, tables)
    return tables


def _write(path, tables):
    packed = {}
    for key, rows in tables.items():
        blob = msgpack.packb(rows)
        if key.endswith("_campaign"):
            # Like the game, store dates as signed 64-bit cells.
            cols = (3, 4) if key == "m_quest_campaign" else (4, 5)
            blob = pm.set_dates(blob, cols, {row[0]: (row[cols[0]], row[cols[1]]) for row in rows})
        packed[key] = pm.build_lz4_ext_blob(blob)
    calendar.write_master(dict.fromkeys(tables, (0, 0)), b"", packed, path)


@pytest.fixture
def game(tmp_path, monkeypatch):
    origin, master = tmp_path / "origin.bin.e", tmp_path / "master.bin.e"
    _master(origin, patched=False)
    original = _master(master, patched=True)
    monkeypatch.setattr(patcher, "folder", lambda: tmp_path)
    monkeypatch.setattr(patcher, "get_config", dict)
    monkeypatch.setattr(patcher, "validate_master", lambda _: None)
    monkeypatch.setattr(config, "GAME_DB_PATH", tmp_path / "game.db", raising=False)
    monkeypatch.setattr(config, "find_master_data_bin", lambda: master, raising=False)
    monkeypatch.setattr(patcher.runtime, "prepare_data", lambda: None)
    monkeypatch.setattr(calendar, "now_ms", lambda: NOW)
    monkeypatch.setattr(calendar, "read_state", lambda: None)
    monkeypatch.setattr(challenges, "on_activate", lambda _: None)
    monkeypatch.setattr(challenges, "after_activate", lambda: None)
    monkeypatch.setattr(challenges, "unchallenged", lambda path: path)
    patcher._remember_active(master, patcher.CUSTOM, content.story_only())
    app = FastAPI()
    app.include_router(patcher.router)
    with TestClient(app, follow_redirects=False) as client:
        yield SimpleNamespace(origin=origin, master=master, original=original, client=client)


def _post(game, rates):
    result = game.client.post("/patcher/campaigns", data={"rates": rates})
    assert result.status_code == 303
    return result.headers["location"]


def _rows(game):
    return campaigns.settings(game.origin, game.master, NOW)


def test_regional_options_and_dates(game):
    rows = _rows(game)
    assert [r["default"] for r in rows] == [500, 0, 200, 200, 500]
    assert rows[-1]["rates"] == [0, 500, 1500]
    assert rows[1]["rates"] == [0, 300]
    told = game.master.parent / "content.json"
    before = told.read_bytes()
    rates = ["stamina=0", "memoir=300", "costume=0", "weapon=200", "dungeon=1500"]
    assert "message=" in _post(game, rates)
    assert [r["current"] for r in _rows(game)] == [0, 300, 0, 200, 1500]
    assert told.read_bytes() == before
    active = patcher.active_label()
    assert active["choices"] == content.story_only()
    assert active["campaigns"] == {"stamina": 0, "memoir": 300, "costume": 0, "dungeon": 1500}
    toc, blob = calendar.read_master(game.master)
    assert pm._load_decoded_table(toc, blob, "m_quest_campaign")[4:] == game.original["m_quest_campaign"][4:]
    assert pm._load_decoded_table(toc, blob, "m_enhance_campaign")[4:] == game.original["m_enhance_campaign"][4:]
    assert pm._load_decoded_table(toc, blob, "m_mom_banner") == game.original["m_mom_banner"]
    assert "message=" in _post(game, [f"{r['key']}={r['default']}" for r in rows])
    assert "campaigns" not in patcher.active_label()
    toc, blob = calendar.read_master(game.master)
    for key, expected in game.original.items():
        assert pm._load_decoded_table(toc, blob, key) == expected


def test_rebuild_preserves_rates_and_restore_recovers_snapshot(game, monkeypatch):
    defaults = game.master.read_bytes()
    assert "message=" in _post(game, [f"{r['key']}=0" for r in _rows(game)])
    assert not any(r["current"] for r in _rows(game))

    def build(_module, args):
        args[args.index("--output") + 1].write_bytes(defaults)
        return ""

    monkeypatch.setattr(patcher.runtime, "cli", build)
    monkeypatch.setattr(calendar, "expand_open_runs", lambda _: None)
    patcher._build([], "Clear")
    assert not any(r["current"] for r in _rows(game))
    assert not (game.master.parent / "content.json").exists()
    assert "message=" in _post(game, [f"{r['key']}={r['default']}" for r in _rows(game)])
    snapshot = patcher.master_history()[0]
    assert "message=" in patcher.restore(snapshot.name).headers["location"]
    assert not any(r["current"] for r in _rows(game))
    assert patcher.active_label()["campaigns"]["stamina"] == 0


def test_bad_rates_and_calendar_never_activate(game, monkeypatch):
    before = game.master.read_bytes()
    fields = [f"{r['key']}=0" for r in _rows(game)]
    for bad in [fields[:-1], fields + fields[:1], [*fields[:-1], "dungeon=1000"], [*fields[:-1], "unknown=0"]]:
        assert "error=" in _post(game, bad)
    monkeypatch.setattr(calendar, "read_state", lambda: {"loop": 1})
    assert "error=" in _post(game, fields)
    assert game.master.read_bytes() == before
    assert not patcher.master_history()
    assert "campaigns" not in patcher.active_label()


def test_campaigns_preserve_an_unknown_import_and_its_summons(game):
    old = game.master.parent / "active.json"
    old.unlink()
    server_choices = game.master.parent / "content.json"
    before = server_choices.read_bytes()
    assert "message=" in _post(game, [f"{r['key']}=0" for r in _rows(game)])
    assert "choices" not in patcher.active_label()
    assert server_choices.read_bytes() == before


def test_snapshot_metadata_follows_the_unchallenged_copy(game, monkeypatch):
    assert "message=" in _post(game, [f"{r['key']}=0" for r in _rows(game)])
    source = game.master.with_suffix(".original")
    source.write_bytes(game.master.read_bytes())
    game.master.write_bytes(b"layered")
    patcher._remember_active(game.master, patcher.CUSTOM, None)
    monkeypatch.setattr(challenges, "unchallenged", lambda _: source)
    candidate = game.master.with_suffix(".candidate")
    candidate.write_bytes(game.origin.read_bytes())
    patcher.activate(candidate, "Clear")
    backup = patcher.master_history()[0]
    metadata = patcher.runtime.read_json(backup.with_suffix(".preview.json"))
    assert metadata["campaigns"]["stamina"] == 0
    assert metadata["sha256"] == patcher.runtime.fingerprint(backup)


def test_failed_apply_rolls_back_the_master_and_preferences(game, monkeypatch):
    before = game.master.read_bytes()
    active = patcher.active_label()
    attempts = []

    def fail_first():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("catalog failure")

    monkeypatch.setattr(patcher.runtime, "prepare_data", fail_first)
    monkeypatch.setattr(challenges, "finish", lambda _: None)
    monkeypatch.setattr(config, "DATA_DIR", game.master.parent, raising=False)
    assert "error=" in _post(game, [f"{r['key']}=0" for r in _rows(game)])
    assert len(attempts) == 2
    assert game.master.read_bytes() == before
    assert patcher.active_label() == active


def test_specific_quest_and_enhancement_runs(game, monkeypatch):
    monkeypatch.setattr(config, "NAMES_DIR", game.master.parent, raising=False)
    for path in (game.master, game.origin):
        tables = _master(path, patched=path == game.master)
        tables["m_quest_campaign_target_group"].extend([[4, 1, 7, 110001], [5, 1, 7, 110002], [6, 1, 2, 1]])
        tables["m_quest_campaign_effect_group"].extend([[6, 1, 9000, 0], [7, 2, 200, 0]])
        tables["m_quest_campaign_target_item_group"] = [[7, 1, 5, 112233, 1]]
        quests = tables["m_quest_campaign"]
        quests[0][0] = 12  # free the ID for the real Main Quest count bonus
        quests.extend(
            [
                [1, 6, 7, FUTURE, FUTURE + 1, 1],
                [739, 2, 1, START, END, 1],
                [664, 2, 6, START, END, 1],
                [770, 4, 6, START, END, 1],
                [744, 4, 4, START, END, 1],
                [745, 5, 4, START, END, 1],
                [497, 4, 4, START, END, 1],
            ]
        )
        tables["m_enhance_campaign_target_group"].extend([[4, 1, 11, 1004], [4, 2, 11, 1006], [5, 1, 22, 1]])
        tables["m_enhance_campaign"].extend([[131, 4, 2, 400, START, END, 1], [13, 5, 2, 800, START, END, 1]])
        _write(path, tables)
    rates = {r["key"]: r["rates"][-1] for r in _rows(game)}
    assert rates["count_main"] == 200
    assert rates["dark"] == rates["dungeon"] == 9000
    assert rates["enhance_11_4"] == 400 and rates["enhance_22_5"] == 800
    assert rates["stamina_3"] == 500
    assert "error=" in _post(game, [f"{k}={v}" for k, v in rates.items()])
    rates["stamina"] = 0
    assert "message=" in _post(game, [f"{k}={v}" for k, v in rates.items()])
    assert {r["key"]: r["current"] for r in _rows(game)} == rates
    toc, blob = calendar.read_master(game.master)
    live = {r[0] for r in pm._load_decoded_table(toc, blob, "m_quest_campaign") if r[3] <= NOW < r[4]}
    assert {1, 739, 664, 770, 744, 745} <= live
    assert not {497, 12, 2} & live


def _dream_tables(game, *, ticket=6064, quests=7):
    for path in (game.master, game.origin):
        tables = _master(path, patched=path == game.master)
        tables["m_quest_campaign_target_group"].extend([497, i, 7, 330000 + i] for i in range(1, quests + 1))
        tables["m_quest_campaign_effect_group"].append([497, 5, 1000, 497])
        tables["m_quest_campaign_target_item_group"] = [[497, 1, 6, ticket, 1]]
        tables["m_quest_campaign"].append([497, 497, 497, START, END, 1, 0])
        _write(path, tables)


def test_dream_ticket_toggle_and_calendar(game, monkeypatch):
    _dream_tables(game)
    rows = _rows(game)
    dream = next(r for r in rows if r["key"] == "dream")
    assert dream["kind"] == dream["group"] == "items"
    assert dream["art"] == [["consumable", 6064]]
    assert dream["current"] == dream["default"] == 0
    assert dream["rates"] == [0, 1000]
    assert dream["labels"] == ["Off", "On"]
    defaults = [f"{r['key']}={r['default']}" for r in rows]
    enabled = ["dream=1000" if value == "dream=0" else value for value in defaults]
    before = pm._load_decoded_table(*calendar.read_master(game.master), "m_quest_campaign")
    assert "message=" in _post(game, enabled)
    assert patcher.active_label()["campaigns"] == {"dream": 1000}
    after = pm._load_decoded_table(*calendar.read_master(game.master), "m_quest_campaign")
    assert after[:-1] == before[:-1]
    assert after[-1] == [497, 497, 497, pm.PAST_START_MS, pm.TARGET_END_MS, 1, 0]
    assert "message=" in _post(game, defaults)
    assert pm._load_decoded_table(*calendar.read_master(game.master), "m_quest_campaign") == before

    monkeypatch.setattr(calendar, "read_state", lambda: {"loop": 1})
    for now, expected in ((START - 1, 0), (START, 1000), (END - 1, 1000), (END, 0)):
        scheduled = campaigns.settings(game.origin, game.master, now)
        assert next(r["current"] for r in scheduled if r["key"] == "dream") == expected
    assert "error=" in _post(game, enabled)
    assert pm._load_decoded_table(*calendar.read_master(game.master), "m_quest_campaign") == before


@pytest.mark.parametrize(("ticket", "quests"), [(6069, 7), (6072, 7), (6064, 6)])
def test_dream_requires_the_matching_ticket_and_karma_quests(game, ticket, quests):
    _dream_tables(game, ticket=ticket, quests=quests)
    assert all(r["key"] != "dream" for r in _rows(game))


def test_welcome_edits_only_the_displayed_player_and_tier(game, monkeypatch):
    monkeypatch.setattr(config, "NAMES_DIR", game.master.parent, raising=False)
    calls = []
    monkeypatch.setattr(gift, "apply_welcome", lambda *args: calls.append(args))
    with closing(sqlite3.connect(config.GAME_DB_PATH)) as db, db:
        db.executescript("""
            CREATE TABLE sessions(uuid);
            INSERT INTO sessions VALUES ('phone');
            CREATE TABLE users(user_id, uuid);
            INSERT INTO users VALUES (1, 'phone'), (2, 'other');
            CREATE TABLE user_profile(user_id, name);
            INSERT INTO user_profile VALUES (1, 'Test');
            CREATE TABLE user_bunker_ext(user_id, data);
            CREATE TABLE user_comeback_campaign(user_id, comeback_campaign_id, comeback_datetime);
        """)
        db.execute(
            "INSERT INTO user_bunker_ext VALUES (1, ?)",
            (
                json.dumps(
                    {"welcomeClaims": {"3": 90}, "eventLoginBonuses": {"24": {"CurrentStampNumber": 3}, "97": {"CurrentStampNumber": 1}}}
                ),
            ),
        )
    view = welcome.view(NOW)
    assert view["user"] == "1" and view["stamps"] == 3
    assert [len(p["tiers"]) for p in view["packages"]] == [5, 1, 1, 1, 1, 6]
    assert [p["claimed"] for p in view["packages"]] == [True, False, False, False, True, False]

    def post(choice, user=1, since=0):
        response = game.client.post("/patcher/welcome", data={"choice": choice, "user": user, "since": since, "count": 999})
        assert response.status_code == 303
        return "message=" in response.headers["location"]

    for choice in ("3-360", "7-280", "8-181", "stop"):
        assert not post(choice)
    assert not post("start", user=2)
    assert not post("start", since=NOW - 1)
    assert not calls
    assert post("start") and post("8-180")
    assert calls[0] == (1, {"action": "start", "since": 0}, [])
    assert [r["count"] for r in calls[1][2]] == [9405, 15210, 49275, 414000]
    with closing(sqlite3.connect(config.GAME_DB_PATH)) as db, db:
        db.execute("UPDATE sessions SET uuid='other'")
    assert not post("8-30")
    assert welcome.view(NOW)["claims"] == {}
    monkeypatch.setattr(calendar, "read_state", lambda: {"loop": 1})
    assert not post("start", user=2)
    assert len(calls) == 2
