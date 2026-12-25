"""Deck Builder: decks put together from the player's save and the staging save (deckbuilder/model.py).

They are put together the way the save writer will put them in.
"""

import json
import sqlite3
from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, model, power, stage
from deckbuilder_testlib import FIX, cli_invoke, needs_master, needs_stage, open_save, save_decks, stage_dir, tables, use_sim

SNAP = "2d981f327817"  # the late-game snapshot (decks 215842, 197235, ...)
SARAFA, RION, SARYU = 35036, 33029, 34048
IPAD = "129f58f58f43"  # the iPad snapshot: costumes far below max
LOW = 34012  # owned there at level 61, in its quest deck 1/1
STEPHANOS = 440001


def snapshot_con(snap=SNAP):
    return model.rows_to_db(json.loads((FIX / "saves" / f"{snap}.json").read_text()))


def deck_specs(base: model.Save, deck_type, number):
    """The CharacterSpecs of a deck already in a save, every piece from that save."""
    return model.Deck(base, deck_type, number).specs()


@needs_master
class TestComposeFromSave:
    def test_recomposed_decks_keep_the_games_force(self):
        for name, d, inputs in save_decks():
            if not name.startswith("save_") or SNAP not in name:
                continue
            base = model.Save(model.rows_to_db(inputs["tables"]), inputs["user_id"])
            specs = deck_specs(base, inputs["deck_type"], inputs["deck_number"])
            deck = model.compose(base, None, specs, 2, 9, tables())
            assert power.deck_power(deck, tables()).total == d["stored_deck"], name

    def test_characters_view(self):
        base = model.Save(snapshot_con(), 1)
        chars = model.Deck(base, 1, 1).characters()
        assert len(chars) == 3
        assert chars[0].costume.id == 31029
        for c in chars:
            assert len(c.subs) == 2
            assert c.main_weapon.id and c.companion.id
            assert len(c.memoirs) == 3

    def test_key_ignores_slot_uuids_but_not_gear(self):
        base = model.Save(snapshot_con(), 1)
        specs = deck_specs(base, 1, 1)
        a = model.compose(base, None, specs, 2, 9, tables())
        b = model.compose(base, None, specs, 2, 8, tables())
        assert a.key() == b.key()
        swapped = [specs[0]._replace(main_weapon=specs[1].main_weapon), *specs[1:]]
        assert model.compose(base, None, swapped, 2, 9, tables()).key() != a.key()

    def test_every_deck_starts_from_one_copy_of_the_players_rows(self):
        """A search composes hundreds of decks from one save: its rows are read once, and again after a write to it."""
        base = model.Save(snapshot_con(), 1)
        specs = deck_specs(base, 1, 1)
        first = model.compose(base, None, specs, 2, 9, tables())
        kept = model._own_rows(base, None)
        again = model.compose(base, None, specs, 2, 9, tables())
        assert model._own_rows(base, None) is kept
        assert again.save.db is not first.save.db, "two decks share a save"
        dump = lambda deck: list(deck.save.db.iterdump())
        assert dump(again) == dump(first)
        # what a deck adds stays in that deck
        assert not list(kept.execute("select 1 from user_decks where deck_type=2 and user_deck_number=9"))
        level = base.one("select level from user_costumes where user_id=? and costume_id=31029")["level"]
        base.db.execute("update user_costumes set level=? where costume_id=31029", (level - 1,))
        changed = model.compose(base, None, specs, 2, 9, tables())
        assert changed.save.one("select level from user_costumes where user_id=? and costume_id=31029")["level"] == level - 1
        del base._own_rows
        assert dump(model.compose(base, None, specs, 2, 9, tables())) == dump(changed)

    def test_a_composed_deck_builds_its_fighters_once(self):
        """Every fight of a deck reads the same fighters; a deck over a save that may change builds them each time."""
        base = model.Save(snapshot_con(), 1)
        with use_sim():
            from deckbuilder.sim import battle  # noqa: PLC0415 - bound to the master data by use_sim

            deck = model.compose(base, None, deck_specs(base, 1, 1), 2, 9, tables())
            side = battle._side(deck, tables())
            assert battle._side(deck, tables()) is side
            assert battle._side(deck, tables(), actual_levels=True) is not side
            assert deck.sides[False][0] is tables(), "fighters are kept for the master data they were built from"
            live = model.Deck(base, 1, 1)
            assert battle._side(live, tables()) is not battle._side(live, tables())
            assert battle._side(live, tables()) == side

    def test_slots_labels(self):
        con = snapshot_con()
        con.execute("create table user_bunker_ext (user_id integer, data text)")
        con.execute("insert into user_bunker_ext values (1, ?)", (json.dumps({"pvp": {"defenseDeckNumber": 1}}),))
        slots = model.slots(model.Save(con, 1), tables())
        # the 15 Arena decks, then the 15 Loadout (quest) decks
        assert [(s.deck_type, s.number) for s in slots] == [(2, n) for n in range(1, 16)] + [(1, n) for n in range(1, 16)]
        first = slots[0]
        assert (first.deck_type, first.label) == (2, "Arena deck 1 (defense)")
        assert "Lars" in first.summary
        assert slots[5].summary is None
        assert slots[15].label == "Loadout deck 1"


@pytest.fixture(scope="class")
def stage_deck():
    with stage_dir() as (_, path):
        stage.Stager(cli_invoke(path), tables()).build(
            costume_ids=[SARAFA, RION, SARYU, LOW], weapon_ids=[STEPHANOS, 430001, 410001], companion_ids=[1, 2, 3]
        )
        save = open_save(path)
        try:
            yield SimpleNamespace(stage=save)
        finally:
            save.db.close()


@needs_stage
class TestStageDeck:
    def theoretical_specs(self, stage_deck):
        st = stage_deck.stage

        def first(kind, **where):
            return model.PieceRef(kind, st.pick(kind, **where), "stage")

        out = []
        for costume, weapon, comp in ((SARAFA, 440031, 1), (RION, 430031, 2), (SARYU, 410031, 3)):
            out.append(
                model.CharacterSpec(
                    costume=first("costume", costume_id=costume),
                    main_weapon=first("weapon", weapon_id=weapon),
                    subs=[],
                    companion=first("companion", companion_id=comp),
                    memoirs=[],
                    debris=None,
                )
            )
        return out

    def test_theoretical_deck_force_is_exact_and_stable(self, stage_deck):
        stage = stage_deck.stage
        deck = model.compose(stage, stage, self.theoretical_specs(stage_deck), 2, 1, tables())
        a = power.deck_power(deck, tables())
        b = power.deck_power(model.compose(stage, stage, self.theoretical_specs(stage_deck), 2, 1, tables()), tables())
        assert a.total == b.total
        assert all(c.total > 20000 for c in a.characters), [c.total for c in a.characters]

    def test_a_spec_can_carry_its_own_karma(self, stage_deck):
        """The Force list's karma (chosen for Force) rides on the spec.

        The composed deck's costume has it, and the stage keeps its own.
        """
        stage = stage_deck.stage
        specs = self.theoretical_specs(stage_deck)
        t = tables()
        le = {x["SlotNumber"]: x["CostumeLotteryEffectOddsGroupId"] for x in t.T("CostumeLotteryEffect") if x["CostumeId"] == SARAFA}
        odds = t.grp("CostumeLotteryEffectOddsGroup", "CostumeLotteryEffectOddsGroupId")
        want = {s: max(o["OddsNumber"] for o in odds[g]) for s, g in le.items()}
        deck = model.compose(stage, stage, [specs[0]._replace(karma=want), *specs[1:]], 2, 1, t)
        got = dict(
            deck.save.db.execute(
                "select slot_number, odds_number from user_costume_lottery_effects where user_costume_uuid=?", (specs[0].costume.uuid,)
            ).fetchall()
        )
        assert got == want
        staged = dict(
            stage.db.execute(
                "select slot_number, odds_number from user_costume_lottery_effects where user_costume_uuid=?", (specs[0].costume.uuid,)
            ).fetchall()
        )
        assert staged != want
        plain = model.compose(stage, stage, specs, 2, 1, t)
        assert power.deck_power(deck, t).total != power.deck_power(plain, t).total

    def test_missing_and_raises(self, stage_deck):
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        inv = model.Inventory(base, tables())
        new_weapon = model.PieceRef("weapon", stage.pick("weapon", weapon_id=440031), "stage")
        spec = model.CharacterSpec(
            costume=model.PieceRef("costume", base.pick("costume", costume_id=LOW), "save"),
            main_weapon=new_weapon,
            subs=[],
            companion=None,
            memoirs=[],
            debris=None,
        )
        assert model.missing_pieces([spec]) == [new_weapon]
        raises = model.raises_needed([spec], base, stage, inv)
        assert [(r.costume_id, r.field, r.current, r.target) for r in raises if r.field == "level"] == [(LOW, "level", 61, 100)]
        assert (1, 1) in [u for r in raises for u in r.used_in]
        assert (1, 1) in inv.decks_using(LOW)

    def test_staged_costume_the_player_owns_uses_theirs(self, stage_deck):
        """Like the write (deck_write): a staged costume the player owns is not added.

        The deck uses the player's own, as it is unless ticked.
        """
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        spec = model.CharacterSpec(
            costume=model.PieceRef("costume", stage.pick("costume", costume_id=LOW), "stage"),
            main_weapon=None,
            subs=[],
            companion=None,
            memoirs=[],
            debris=None,
        )
        deck = model.compose(base, stage, [spec], 2, 9, tables())
        c = deck.characters()[0].costume
        assert c.uuid == base.pick("costume", costume_id=LOW)
        assert deck.save.one("select count(*) n from user_costumes where user_id=? and costume_id=?", LOW)["n"] == 1
        assert deck.save.one("select level from user_costumes where user_id=? and costume_id=?", LOW)["level"] == 61

    def test_raise_ticked_costume_changes_only_that_costume(self, stage_deck):
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        spec = model.CharacterSpec(
            costume=model.PieceRef("costume", base.pick("costume", costume_id=LOW), "save"),
            main_weapon=model.PieceRef("weapon", stage.pick("weapon", weapon_id=440031), "stage"),
            subs=[],
            companion=None,
            memoirs=[],
            debris=None,
        )
        plain = model.compose(base, stage, [spec], 2, 9, tables())
        raised = model.compose(base, stage, [spec], 2, 9, tables(), raises=[LOW])
        lv = lambda d: d.save.one("select level from user_costumes where user_id=? and costume_id=?", LOW)["level"]
        assert (lv(plain), lv(raised)) == (61, 100)
        uuid = base.pick("costume", costume_id=LOW)
        assert (
            raised.save.one("select user_costume_uuid from user_costumes where user_id=? and costume_id=?", LOW)["user_costume_uuid"]
            == uuid
        )
        other = lambda d: d.save.one("select level from user_costumes where user_id=? and costume_id=?", 34010)["level"]
        assert other(plain) == other(raised)

    def low_spec(self, base):
        return model.CharacterSpec(
            costume=model.PieceRef("costume", base.pick("costume", costume_id=LOW), "save"),
            main_weapon=None,
            subs=[],
            companion=None,
            memoirs=[],
            debris=None,
        )

    def slab(self, save, cid):
        return save.one("select coalesce(sum(level), 0) n from user_character_board_abilities where user_id=? and character_id=?", cid)["n"]

    def test_raises_list_the_mythic_slab(self, stage_deck):
        """Raising a costume also gives its character the staged Mythic Slab: the list says so."""
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        cid = tables().idx("Costume", "CostumeId")[LOW]["CharacterId"]
        raises = model.raises_needed([self.low_spec(base)], base, stage, model.Inventory(base, tables()))
        slab = [(r.current, r.target) for r in raises if r.field == "mythic_slab"]
        assert slab == [(self.slab(base, cid), self.slab(stage, cid))]
        assert slab[0][0] < slab[0][1]

    def test_a_staged_costume_the_player_owns_can_be_raised(self, stage_deck):
        """All maxed builds from staged costumes; one the player owns is written as theirs, so it is theirs to raise."""
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        staged = model.CharacterSpec(
            costume=model.PieceRef("costume", stage.pick("costume", costume_id=LOW), "stage"),
            main_weapon=None,
            subs=[],
            companion=None,
            memoirs=[],
            debris=None,
        )
        raises = model.raises_needed([staged], base, stage, model.Inventory(base, tables()))
        assert (LOW, "level", 61, 100) in [(r.costume_id, r.field, r.current, r.target) for r in raises]

    def test_raise_gives_the_slab_and_the_rank_never_lower(self, stage_deck):
        """Raising a costume gives its character the staged Mythic Slab and rank (as All maxed ranks it).

        A rank above the stage's stays the player's (as the write does).
        """
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        cid = tables().idx("Costume", "CostumeId")[LOW]["CharacterId"]
        rank = lambda s: s.one("select level from user_characters where user_id=? and character_id=?", cid)["level"]
        base.db.execute("update user_characters set level=4 where character_id=?", (cid,))  # below the stage's
        raised = model.compose(base, stage, [self.low_spec(base)], 2, 9, tables(), raises=[LOW])
        assert rank(raised.save) == rank(stage)
        assert self.slab(raised.save, cid) == self.slab(stage, cid)
        base.db.execute("update user_characters set level=? where character_id=?", (rank(stage) + 1, cid))
        raised = model.compose(base, stage, [self.low_spec(base)], 2, 9, tables(), raises=[LOW])
        assert rank(raised.save) == rank(stage) + 1

    def test_raise_all_raises_every_owned_costume_of_the_deck(self, stage_deck):
        """All maxed: the player's own costumes and characters count fully raised (and are raised on write)."""
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        spec = self.low_spec(base)
        a = model.compose(base, stage, [spec], 2, 9, tables(), raise_all=True)
        b = model.compose(base, stage, [spec], 2, 9, tables(), raises=[LOW])
        assert power.deck_power(a, tables()).total == power.deck_power(b, tables()).total
        assert model.owned_costumes([spec], base) == [LOW]

    def test_all_maxed_counts_the_players_costumes_raised(self, stage_deck):
        stage = stage_deck.stage
        base = model.Save(snapshot_con(IPAD), 1)
        lv = lambda d: d.save.one("select level from user_costumes where user_id=? and costume_id=?", LOW)["level"]
        best = equip.equip((LOW,), equip.Mode("best"), base, stage, tables(), experts.Experts.load(tables()))
        owned = equip.equip((LOW,), equip.Mode("owned", 2), base, stage, tables(), experts.Experts.load(tables()))
        assert (lv(best.deck), lv(owned.deck)) == (100, 61)  # What I own: as it is unless ticked


class TestSnapshot:
    """The game's server writes the save in the same process: Deck Builder keeps an in-memory copy, no open file."""

    def test_snapshot_is_a_copy_in_memory(self, tmp_path):
        path = str(tmp_path / "game.db")
        con = sqlite3.connect(path)
        con.execute("pragma journal_mode=wal")
        con.execute("create table t(x)")
        con.execute("insert into t values (1)")
        con.commit()
        snap = model.snapshot(path)
        con.execute("insert into t values (2)")
        con.commit()
        assert snap.execute("select count(*) from t").fetchone()[0] == 1
        assert snap.execute("pragma database_list").fetchone()[2] == ""
