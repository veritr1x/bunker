"""Pod Programs › Deck Builder's real Session (android_deckbuilder.Session) on a real save file.

bunker-edit stands in for the Android bridge: threads, opponents outside the stage, stage rebuilds and missing pieces.
"""

import json
import sqlite3
import subprocess
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import android_deckbuilder as db
import pytest
from deckbuilder import equip, generate, model, power, sim
from deckbuilder_testlib import (
    BUILD,
    FIX,
    MASTER,
    MASTER_BIN,
    NAMES,
    _edit_tool,
    cli_invoke,
    needs_master,
    needs_stage,
    tables,
)
from lunar_base.web import config

IPAD = "129f58f58f43"  # 20 costumes, quest deck 1/1 (34010, 34012, 34011)
UNSTAGED = 10100  # Sickly Exile Rion: in no pool or expert lineup
RION = 33029  # Oathbound Exile Rion: not this player's, but Rion is (rank 1), through three other costumes


def save_file(path: Path):
    out = sqlite3.connect(path)
    for name, t in json.loads((FIX / "saves" / f"{IPAD}.json").read_text()).items():
        out.execute(t["sql"])
        if t["rows"]:
            cols = list(t["rows"][0])
            out.executemany(
                f"insert into {name} ({','.join(cols)}) values ({','.join('?' * len(cols))})",  # noqa: S608 - table names come from the test fixture
                [tuple(r[c] for c in cols) for r in t["rows"]],
            )
    out.commit()
    out.close()


@needs_master
class TestMatching:
    def test_live_levels_instead_of_staging_every_opponent_at_max(self, monkeypatch):
        s = db.Session.__new__(db.Session)
        s.user_id, s.tables, s.lock = 4, tables(), threading.RLock()
        s._matches, s._against = {}, {}
        sim.use(s.tables)
        base = model.Save(model.rows_to_db(json.loads((FIX / "saves/70bd0bc8cd2e.json").read_text())), s.user_id)
        try:
            starter = model.Deck(base, 2, 1)
            costumes, weapons = [34021, 10113, 34002], [340391, 340011, 340341]
            margins = []
            for level in (1, 70):
                # Same opponent ID, different gear levels on the next visit.
                rows = [
                    {"costume": {"costumeId": c, "level": level, "activeSkillLevel": 1}, "mainWeapon": {"weaponId": w, "level": level}}
                    for c, w in zip(costumes, weapons, strict=True)
                ]
                match = {"id": 42, "costumes": costumes, "weapons": weapons, "deck": rows}
                calls = []

                def shim(payload, calls=calls, match=match):
                    calls.append(payload)
                    return {"data": [match]}

                with monkeypatch.context() as patch_shim:
                    patch_shim.setattr(db, "_shim", shim)
                    assert "deck" not in s.opponents()[0]
                    deck = s.against("42")
                    assert s.against(42) is deck
                assert len(calls) == 1
                assert [c.main_weapon.id for c in deck.characters()] == weapons
                margins.append(sim.score(starter, deck, s.tables, runs=4)[1])
            assert margins[0] > margins[1]  # the same opponent is harder at its higher levels
            assert s.against("general") is None
        finally:
            base.db.close()


@needs_stage
class TestSession:
    @pytest.fixture(autouse=True)
    def _session_env(self, monkeypatch):
        self.dir = tempfile.TemporaryDirectory(dir=BUILD)
        try:
            root = Path(self.dir.name)
            self.save = root / "game.db"
            save_file(self.save)
            stage_path = root / "deckbuilder" / "stage.db"
            stage_invoke = cli_invoke(stage_path)
            self.opponent = {
                "id": 9000000123,
                "name": "Pod 042",
                "points": 4812,
                "costumes": [UNSTAGED, 35036, 33029],
                "weapons": [0, 0, 0],
            }

            def shim(payload):
                if payload.get("target") == "deckbuilder_stage":
                    return stage_invoke(payload)
                if payload["action"] == "arena_matching":
                    return {"ok": True, "data": [self.opponent]}
                raise AssertionError(payload["action"])

            small_pool = lambda tables, experts, **kw: [35036, 33029, 31032, 32035, 34048, 32028, 34010, 34012]
            with monkeypatch.context() as patch:
                patch.setattr(config, "GAME_DB_PATH", self.save, raising=False)
                patch.setattr(config, "MASTERDATA_DIR", MASTER, raising=False)
                patch.setattr(config, "NAMES_DIR", NAMES, raising=False)
                patch.setattr(config, "find_master_data_bin", lambda: MASTER_BIN, raising=False)
                patch.setattr(db, "_shim", shim)
                patch.setattr(generate, "default_pool", small_pool)
                patch.setattr(db, "ARENA_TABLE_SIZE", 6)
                patch.setattr(db, "_sessions", {})
                yield
        finally:
            self.dir.cleanup()

    def in_thread(self, fn):
        out = {}

        def run():
            try:
                out["value"] = fn()
            except BaseException as exc:
                out["error"] = exc

        t = threading.Thread(target=run)
        t.start()
        t.join()
        if "error" in out:
            raise out["error"]
        return out.get("value")

    def test_reading_never_builds_the_stage(self):
        """Building it loads master data the running server reads.

        Only POST /decks/prepare does (the game guard pauses the server for it).
        """
        with pytest.raises(db.StageNotReady):
            db.session(1)
        db.prepare(1)
        assert db.session(1).page(db.criteria_from(db.session(1), {}), 0, 1).items

    def test_a_session_works_from_any_thread(self):
        db.prepare(1)
        s = self.in_thread(lambda: db.session(1))
        page = s.page(db.criteria_from(s, {}), 0, 3)  # on this thread
        assert page.items
        self.in_thread(lambda: s.page(db.criteria_from(s, {}), 3, 3))

    def test_tiles_and_detail_name_each_costume(self):
        db.prepare(1)
        s = db.session(1)
        r = s.page(db.criteria_from(s, {}), 0, 1).items[0]
        assert [t["id"] for t in s.tiles(r)] == list(r.lineup)
        assert [c["costume_id"] for c in s.detail(r)["characters"]] == list(r.lineup)

    def test_refresh_writes_the_arena_files(self):
        db.prepare(1)
        db.session(1)
        self.in_thread(lambda: db._refresh_arena_now(1))
        decks, players = db._arena_files()
        assert json.loads(decks.read_text())["decks"]
        assert "1" in json.loads(players.read_text())

    def test_against_an_opponent_outside_the_stage(self, monkeypatch):
        """An opponent whose costumes the stage lacks is staged when asked for.

        With the baked data shipped the stage holds every playable costume, so this is the case without it.
        """
        monkeypatch.setattr(db, "_baked", lambda: None)
        db.prepare(1)
        s = db.session(1)
        with pytest.raises(db.StageNotReady) as caught:
            s.against(str(self.opponent["id"]))
        assert UNSTAGED in caught.value.extra
        db.prepare(1, against=str(self.opponent["id"]))
        s = db.session(1)
        deck = s.against(str(self.opponent["id"]))
        assert deck is not None
        assert UNSTAGED in [c.costume.id for c in deck.characters() if c]
        page = s.page(db.criteria_from(s, {"against": str(self.opponent["id"])}), 0, 3)
        assert page.items

    def test_the_baked_results_are_used_when_the_fighters_match(self):
        """The baked results are used when the shipped data matches the stage.

        Prepared with the shipped baked data: the stage holds every baked piece, its fighters match the bake's
        fingerprint, and All maxed against the general meta answers from the baked lists.
        """
        if db._baked() is None:
            pytest.skip("no baked data shipped")
        db.prepare(1)
        marker = json.loads((Path(config.GAME_DB_PATH).parent / "deckbuilder" / "stage.json").read_text())
        assert marker["baked_ok"], marker.get("baked_here")
        s = db.session(1)
        c = db.criteria_from(s, {"mode": "best"})
        assert s.gen.baked_applies(c)
        page = s.page(c, 0, 3)
        assert [r.lineup for r in page.items] == [r.lineup for r in db._baked().records("attack")[:3]]

    def test_stage_rebuilt_when_the_shipped_data_changes(self):
        db.prepare(1)
        marker = Path(config.GAME_DB_PATH).parent / "deckbuilder" / "stage.json"
        m = json.loads(marker.read_text())
        assert "data" in m
        built = (marker.parent / "stage.db").stat().st_mtime_ns
        m["data"] = "an older experts.json"
        marker.write_text(json.dumps(m))
        db._sessions.clear()
        with pytest.raises(db.StageNotReady):
            db.session(1)
        db.prepare(1)
        assert (marker.parent / "stage.db").stat().st_mtime_ns != built

    def test_a_deck_with_a_missing_costume(self):
        con = sqlite3.connect(self.save)
        con.execute("delete from user_costumes where costume_id=34012")
        con.commit()
        con.close()
        db.prepare(1)
        s = db.session(1)
        r = power.deck_power(model.Deck(s.base, 1, 1), s.tables)
        assert len(r.characters) == 3
        assert [c.total for c in r.characters].count(0) == 1
        quest = model.Deck(s.base, 1, 1)
        assert "missing" in model.deck_summary(quest, s.tables)

    def full_save(self):
        """The fixture's rows in a save with the server's whole schema (bunker-edit new-stage), so deck_write can load it."""
        self.save.unlink()
        subprocess.run(  # noqa: S603 - fixed test command
            [str(_edit_tool()), "new-stage", str(self.save)], check=True, capture_output=True
        )
        con = sqlite3.connect(self.save)
        for name, t in json.loads((FIX / "saves" / f"{IPAD}.json").read_text()).items():
            cols = {r[1] for r in con.execute(f"pragma table_info({name})")}
            if not cols:
                continue
            con.execute(f"delete from {name} where user_id=1")  # noqa: S608 - table names come from the test fixture
            for raw_row in t["rows"]:
                row = {k: v for k, v in raw_row.items() if k in cols}
                con.execute(
                    f"insert or replace into {name} ({','.join(row)}) values ({','.join('?' * len(row))})",  # noqa: S608 - table names from the fixture
                    tuple(row.values()),
                )
        con.commit()
        con.close()

    def write_with_bunker_edit(self, payload):
        """deck_write on the save, as the Android bridge runs it (the stage beside it)."""
        if payload.get("action") != "deck_write":
            return self.shim(payload)
        body = dict(
            payload,
            db_path=str(self.save),
            stage_path=str(Path(self.save).parent / "deckbuilder" / "stage.db"),
            master_data_path=str(MASTER_BIN),
        )
        out = subprocess.run(  # noqa: S603 - fixed test command
            [str(_edit_tool())], input=json.dumps(body), capture_output=True, text=True, check=False
        )
        result = json.loads(out.stdout.strip().splitlines()[-1])
        if not result.get("ok"):
            raise db.DeckBuilderError(result.get("error"))
        return result

    def test_all_maxed_writes_the_deck_it_ranks(self, monkeypatch):
        """All maxed writes the deck it ranks.

        All maxed ranks a deck with the player's characters raised. This player has Rion (rank 1, no Mythic Slab)
        through other costumes but not Oathbound Exile Rion: her deck's raise list offers Rion's rank and slab (ticked
        under All maxed), and with everything ticked the write summary's Force and win rate are the card's. Writing it
        makes that deck in the save. Before, the write kept Rion as she was and the summary read below the card.
        """
        self.full_save()
        db.prepare(1)
        s = db.session(1)
        r = s.page(db.criteria_from(s, {"mode": "best", "include": str(RION)}), 0, 1).items[0]
        card = db.card(s, r)
        raises = s.detail(r)["raises"]
        rion = {x["field"]: (x["current"], x["target"]) for x in raises if x["costume_id"] == RION}
        assert rion.get("rank") == (1, 10), raises
        assert "mythic_slab" in rion
        assert next(x["name"] for x in raises if x["costume_id"] == RION) == "Rion"
        ticked = sorted({x["costume_id"] for x in raises})
        assert s.rescore(r, ticked) == {"force": card["force"], "win_pct": card["win_pct"]}
        assert s.rescore(r, [])["force"] < card["force"]  # as they are
        # the write applies what the summary previewed
        self.shim = db._shim
        with monkeypatch.context() as patch:
            patch.setattr(db, "_shim", self.write_with_bunker_edit)
            patch.setattr(db, "_backup", lambda: None)
            patch.setattr(db, "refresh_arena", lambda user_id: None)
            out = db.write({"user": 1, "key": db.result_key(r), "slots": [{"deck_type": 2, "number": 5}], "raise": ticked})
        assert isinstance(out, dict), getattr(out, "body", out)
        save = model.Save(model.snapshot(self.save), 1)
        assert power.deck_power(model.Deck(save, 2, 5), s.tables).total == card["force"]
        rion = s.tables.idx("Costume", "CostumeId")[RION]["CharacterId"]
        assert save.one("select level from user_characters where user_id=? and character_id=?", rion)["level"] == 10

    def test_a_subjugation_loadout_raises_the_characters_it_ranks(self):
        """A Subjugation loadout raises the characters it ranks.

        A Subjugation loadout's decks are ranked as All maxed builds them (deckbuilder.subjugation: equip, Force of
        each deck): Rion's character is offered to raise, and with everything ticked each deck's Force as written is
        the ranked one.
        """
        db.prepare(1)
        s = db.session(1)
        decks = []
        for phase, lineup in enumerate(((RION,), (35036,), (34010,)), 1):
            eq = equip.equip(lineup, equip.Mode("best"), s.base, s.stage, s.tables, s.experts, deck_type=5, deck_number=100 + phase)
            decks.append(SimpleNamespace(lineup=lineup, phase=phase, equipped=eq, force=power.deck_power(eq.deck, s.tables).total))
        lo = SimpleNamespace(decks=decks)
        ticked = sorted(s.loadout_raisable(lo))
        assert RION in ticked
        assert s.loadout_force(lo, ticked) == [d.force for d in decks]
        assert s.loadout_force(lo, [])[0] < decks[0].force

    def test_what_i_own_summary_is_the_card(self):
        """What I own ranks the decks as the player has them: nothing ticked, the write summary is the card."""
        db.prepare(1)
        s = db.session(1)
        for r in s.page(db.criteria_from(s, {"mode": "owned"}), 0, 2).items:
            card = db.card(s, r)
            assert s.rescore(r, []) == {"force": card["force"], "win_pct": card["win_pct"]}
