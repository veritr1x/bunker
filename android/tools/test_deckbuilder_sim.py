"""Deck Builder: the status-aware Arena simulator (deckbuilder/sim)."""

import collections
import random
import statistics
from types import SimpleNamespace

import pytest
from deckbuilder import equip, experts, model, sim, stage
from deckbuilder_testlib import cli_invoke, needs_master, needs_stage, open_save, stage_dir, staged_save, tables, use_sim


def seeded(seed):
    """A deterministic random source for the simulator (not security-sensitive)."""
    return random.Random(seed)  # noqa: S311  # deterministic game simulation


def template(cid=1, elem="fire", gauge_full=False, hp=100000.0):
    # sim submodules require sim.use(tables()) binding before import.
    from deckbuilder.sim import units  # noqa: PLC0415 - requires sim.use(tables()) binding before import

    passives = [{"op": "advance", "which": "cs", "frac": 1.0, "scope": "self_01"}] if gauge_full else []
    return {
        "cid": cid,
        "name": f"unit {cid}",
        "elem": elem,
        "hp": hp,
        "atk": 1000.0,
        "df": 1000.0,
        "agi": 1000.0,
        "crit": 0.1,
        "critdmg": 1.5,
        "cs": {"name": "cs", "gauge": 1000, "timed": False, "ops": [], "hits": 1, "combo": True},
        "wskills": [],
        "comp": None,
        "passives": passives,
        "team": collections.Counter(),
        "mods": units.merge_mods([]),
        "na": (1.0, 1),
    }


def status(type_, ben, **kw):
    return {"op": "status", "scope": "self_01", "prob": 1, "st": dict(type=type_, ben=ben, life=("frames", 1800), **kw)}


@pytest.fixture(scope="class")
def mechanics():
    with use_sim(tables()):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle, rules  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        yield SimpleNamespace(battle=battle, rules=rules)


@needs_master
class TestMechanics:
    def fight(self, mechanics, att, dfn):
        return mechanics.battle.Battle(att, dfn, seeded(0))

    def test_base_damage_is_the_clients(self, mechanics):
        """CalculatorMath.GetBaseDamage (0x324A8D0), as real Arena fights recorded it: attack, defence and the client's own base."""
        base = mechanics.rules.base_damage
        for attack, defence, recorded in (
            (10221, 32515, 4821),
            (15266, 19836, 12811),
            (34438, 34036, 31761),
            (50490, 15124, 85251),
            (20361, 34036, 14642),
        ):
            assert base(attack, defence) == recorded
        assert base(50000, 50000) == 44275
        assert base(10**7, 1) == 300000  # the base tops out at 300,000
        assert base(50000, 1, True) == 79377  # a hit that ignores DEF
        assert mechanics.rules.P["DAMAGE"] == "game"

    def test_a_hit_is_capped_at_1_5_million(self, mechanics):
        """CalculateAttackSkillExec clamps a hit to 1,500,000 (0x34F6248)."""
        f = mechanics.rules.DAMAGE_FORMULAS["game"]
        assert f(50000, 1000.0, 1.0, 50000, mechanics.rules.P) == 1_500_000
        assert f(50000, 1.0, 1.0, 50000, mechanics.rules.P) == 44275

    def test_element_coefficients(self, mechanics):
        adv = mechanics.rules.ADV
        assert adv[("fire", "wind")] == 1.2
        assert adv[("wind", "fire")] == 0.8
        assert adv[("light", "dark")] == 1.2
        assert adv[("dark", "light")] == 1.2
        assert ("fire", "fire") not in adv

    def test_compromise_does_not_remove_active_dauntless(self, mechanics):
        b = self.fight(mechanics, {"L": template(1)}, {"L": template(2)})
        u = b.sides["D"][0]
        b.apply(u, status(44, True, dauntless=True), None)
        b.apply(u, status(43, False), None)
        assert b.has(u, "dauntless")  # still on
        u.st = [s for s in u.st if s["p"]["type"] != 44]
        b.apply(u, status(44, True, dauntless=True), None)
        assert not b.has(u, "dauntless")  # a new one is blocked

    def test_crush_is_cleansable(self, mechanics):
        b = self.fight(mechanics, {"L": template(1)}, {"L": template(2)})
        u = b.sides["D"][0]
        b.apply(u, status(30, False, attr=[(2, "taken", 1.3)]), None)
        b.apply(u, {"op": "cleanse", "scope": "self_01", "kinds": 2}, None)
        assert not [s for s in u.st if s["p"]["type"] == 30]

    @pytest.mark.parametrize(("manual", "first"), [(True, "A"), (False, "D")])
    def test_opening_order_right_left_middle(self, mechanics, manual, first):
        att = {s: template(i, gauge_full=True) for i, s in enumerate("LMR", 1)}
        dfn = {s: template(10 + i, gauge_full=True) for i, s in enumerate("LMR", 1)}
        b = mechanics.battle.Battle(att, dfn, seeded(0), attacker_manual=manual)
        seen = []
        orig = b.run_ops

        def spy(u, ops, hits, comp_atk=None, b=b, orig=orig):
            if ops is u.t["cs"]["ops"]:
                seen.append((round(b.t / mechanics.rules.P["FPS"], 2), u.side, u.slot))
            return orig(u, ops, hits, comp_atk)

        b.run_ops = spy
        b.run_opening()
        assert seen[0][0] == 3.0
        assert [x[1:] for x in seen[:3]] == [(first, "R"), (first, "L"), (first, "M")], manual
        assert mechanics.rules.P["ATTACKER_MANUAL"] is True

    def test_a_prepared_side_fights_the_same(self, mechanics):
        """A side prepared once (start passives, team stats, starting HP: prepare_side) and copied into each fight.

        It ends every fight exactly as one set up from its templates; both roles, and when the other side's start passives reach across (then the fight is set up as usual).
        """
        buff = {"op": "buff", "scope": "alive_all_self_party_01", "key": "Attack", "value": 0.2, "frames": 900, "prob": 1.0}
        reach = {"op": "buff", "scope": "alive_all_enemy_01", "key": "Attack", "value": -0.1, "frames": 900, "prob": 1.0}
        x = {
            s: dict(template(i, gauge_full=True), agi=1200.0 + 10 * i, passives=[buff] + template(i, gauge_full=True)["passives"])
            for i, s in enumerate("LMR", 1)
        }
        y = {s: dict(template(10 + i, gauge_full=True, hp=60000.0), agi=900.0 + 10 * i) for i, s in enumerate("LMR", 1)}
        y_reach = {s: dict(t, passives=[reach] + t["passives"]) for s, t in y.items()}
        for role in ("A", "D"):
            prepared = mechanics.battle.prepare_side(x, role)
            assert prepared is not None
            for other in (y, y_reach):
                att, dfn = (x, other) if role == "A" else (other, x)
                for manual in (True, False):
                    for seed in (0, 1):
                        plain = mechanics.battle.Battle(att, dfn, seeded(seed), manual)
                        plain.logging = False
                        fast = mechanics.battle.Battle(att, dfn, seeded(seed), manual, prepared=prepared)
                        fast.logging = False
                        assert fast.run() == plain.run(), (role, other is y_reach, manual, seed)
                        assert (fast.mirror_safe, fast.chance_draws) == (plain.mirror_safe, plain.chance_draws)
        assert mechanics.battle.prepare_side(y_reach, "D") is None  # its passives reach the other side

    @pytest.mark.parametrize("manual", [True, False])
    def test_a_mirror_safe_fight_ends_the_same_with_the_roles_swapped(self, mechanics, manual):
        """A fight independent of which side attacks and of random draws ends the same when its roles and openings are swapped.

        It covers no turn-order tie between the sides, no close time-out and no start passive reaching the other side; the result is mirrored, which the bake uses for its defense fights.
        """
        x = {s: dict(template(i, gauge_full=True), agi=1200.0 + 10 * i) for i, s in enumerate("LMR", 1)}
        y = {s: dict(template(10 + i, gauge_full=True, hp=60000.0), agi=900.0 + 10 * i) for i, s in enumerate("LMR", 1)}
        a = mechanics.battle.Battle(x, y, seeded(0), manual)
        a.logging = False
        ra = a.run()
        assert a.mirror_safe and a.chance_draws == 0
        d = mechanics.battle.Battle(y, x, seeded(0), not manual)
        d.logging = False
        assert d.run() == mechanics.battle.mirror(ra)

    def test_an_agility_tie_between_the_sides_is_not_mirror_safe(self, mechanics):
        x = {"L": dict(template(1), agi=1000.0)}
        y = {"L": dict(template(2), agi=1000.0)}
        b = mechanics.battle.Battle(x, y, seeded(0))
        b.logging = False
        b.run()
        assert not b.mirror_safe

    def test_a_one_turn_stun_skips_one_turn(self, mechanics):
        """A status measured in turns counts down at its holder's turns.

        Stunned for 1 turn, a unit loses its next turn and acts in the round after (it was 10 s of real time: several turns, which over-rated every stun).
        """

        def first_actions(stun):
            att = {"L": template(1, hp=10**9)}
            dfn = {"L": template(2, hp=10**9)}
            b = mechanics.battle.Battle(att, dfn, seeded(0))
            b.frames = 15 * mechanics.rules.P["FPS"]
            if stun:
                op = {
                    "op": "status",
                    "scope": "alive_all_enemy_01",
                    "prob": 1.0,
                    "st": {"type": 6, "ben": False, "stun": True, "life": ("turns", 1)},
                }
                b.apply(b.sides["A"][0], op, None)
            b.run()
            acts = [(float(line[:5]), line[7:9]) for line in b.log]
            return acts, b.sides["D"][0].st

        plain, _ = first_actions(False)
        stunned, left = first_actions(True)
        assert plain[0][1] == "DL"  # unstunned, the defender opens the round
        assert stunned[0][1] == "AL"  # stunned, it loses that turn
        assert stunned[1][1] == "DL"  # and acts in the next round
        assert stunned[1][0] < 6.0  # not after 10 s
        assert not any(s["p"].get("stun") for s in left)  # the stun is over

    def test_attack_debuffs_never_heal_the_target(self, mechanics):
        """Attack debuffs past -100% once made the attacker's Attack negative, so its hits healed the target.

        Seen in the bake as -50%, -50%, -15%. Stats floor at the client's minimums (power.K_MIN: Attack 1, crit rate 0, crit damage x1): damage is never negative.
        """
        att = {"L": template(1)}
        dfn = {"L": template(2, hp=100000.0)}
        b = mechanics.battle.Battle(att, dfn, seeded(0))
        u, tgt = b.sides["A"][0], b.sides["D"][0]
        u.bf = [
            {"key": "Attack", "v": -0.5, "left": 900, "src": 1},
            {"key": "Attack", "v": -0.5, "left": 900, "src": 2},
            {"key": "Attack", "v": -0.15, "left": 900, "src": 3},
            {"key": "CriticalRatio", "v": -0.5, "left": 900, "src": 4},
        ]
        tgt.hp = 50000.0
        b.hit(u, tgt, 1.0, 1)
        assert tgt.hp <= 50000.0
        assert tgt.hp > 49000.0  # Attack 1: a scratch, not a heal and not a full hit

    def test_score_runs_one_seed_when_no_draw_can_matter(self, mechanics, monkeypatch):
        """A fight whose random draws cannot change anything plays the same on every seed.

        That is, no chance below 1 and no shuffle that matters: score runs it once per opening and counts it for every seed, the same result.
        """
        att = {s: template(i, gauge_full=True) for i, s in enumerate("LMR", 1)}
        dfn = {s: template(10 + i, gauge_full=True, hp=50000.0) for i, s in enumerate("LMR", 1)}
        every = []
        for manual in mechanics.battle.OPENINGS:
            for seed in range(4):
                b = mechanics.battle.Battle(att, dfn, seeded(seed), manual)
                b.logging = False
                every.append(b.run())
        want = (round(sum(r["win"] == "A" for r in every) / 8, 4), round(sum(r["hpA"] - r["hpD"] for r in every) / 8, 4))
        ran = []
        real_run = mechanics.battle.Battle.run

        def counted(b):
            ran.append(1)
            return real_run(b)

        with monkeypatch.context() as patch:
            patch.setattr(mechanics.battle, "_side", lambda d, t: d)
            patch.setattr(mechanics.battle.Battle, "run", counted)
            assert mechanics.battle.score(att, dfn, tables(), runs=4) == want
        assert len(ran) == 2

    def test_a_fight_without_its_log_ends_the_same(self, mechanics):
        """The bake turns the log off (it formats a line per action); the fight itself must not change."""
        att = {s: template(i, gauge_full=True) for i, s in enumerate("LMR", 1)}
        dfn = {s: template(10 + i, gauge_full=True, hp=50000.0) for i, s in enumerate("LMR", 1)}
        on = mechanics.battle.Battle(att, dfn, seeded(0))
        off = mechanics.battle.Battle(att, dfn, seeded(0))
        off.logging = False
        a, b = on.run(), off.run()
        assert on.log
        assert off.log == []
        assert {k: v for k, v in a.items() if k != "log"} == {k: v for k, v in b.items() if k != "log"}

    @pytest.mark.parametrize(
        ("a_hp", "d_hp", "winner"),
        [(1, 1, "D"), (600, 1, "A"), (1, 60000, "D")],
    )
    def test_time_out_with_both_sides_nearly_out_is_the_defenders(self, mechanics, a_hp, d_hp, winner):
        """At the time limit a side wins on HP share only when clearly ahead.

        Two units held at 1 HP by Dauntless are a draw (the defender's), not a win for the side whose 1 HP is a larger share of a smaller maximum.
        """
        att = {"L": template(1, hp=1000.0)}
        dfn = {"L": template(2, hp=100000.0)}
        b = mechanics.battle.Battle(att, dfn, seeded(0))
        b.frames = 0
        b.sides["A"][0].hp, b.sides["D"][0].hp = a_hp, d_hp
        assert b.run()["win"] == winner, (a_hp, d_hp)

    def test_score_counts_both_openings(self, mechanics, monkeypatch):
        """A match is scored over both openings, manual and Auto.

        Who opens decides many fights, and the player may tap start skills by hand or leave them on Auto. Here the side that opens wins, so the score is half; the margin is the attacker's remaining HP share minus the defender's, averaged over every fight.
        """

        def run(b):
            return {
                "win": "A" if b.attacker_manual else "D",
                "hpA": 0.6 if b.attacker_manual else 0.0,
                "hpD": 0.0 if b.attacker_manual else 0.2,
            }

        with monkeypatch.context() as patch:
            patch.setattr(mechanics.battle.Battle, "run", run)
            patch.setattr(mechanics.battle, "_side", lambda d, t: {})
            assert mechanics.battle.score("a", "d", tables(), runs=3) == (0.5, 0.2)
            assert mechanics.battle.win_rate("a", "d", tables(), runs=3) == 0.5

    def test_damage_cuts_do_not_stack(self, mechanics):
        """Several Indomitable damage cuts on one unit: only the strongest applies.

        Multiplying them made the stall defense take ~22x less damage. Each still uses up one of its hits.
        """
        b = self.fight(mechanics, {"L": template(1)}, {"L": template(2, hp=1e9)})
        u, tgt = b.sides["A"][0], b.sides["D"][0]

        def dmg():
            hp0 = tgt.hp
            b.hit(u, tgt, 1.0, 1)
            return hp0 - tgt.hp

        tgt.st = []
        base = dmg()
        for v in (0.5, 0.3):
            b.apply(tgt, status(18, True, taken_mult=v) | {}, None)
        tgt.st = [dict(s, cnt=3) for s in tgt.st]
        assert dmg() / base == pytest.approx(0.3, abs=5e-7)
        assert sorted(s["cnt"] for s in tgt.st) == [2, 2]

    def test_combo_multiplier(self, mechanics):
        c = mechanics.rules.Combo()
        rows = dict(c.table)
        assert c.coef("A") == rows.get(0, 1.0)  # a skill's first hit
        for _ in range(4):  # recorded: the hits of a four-hit skill deal 100%, 103%, 106%, 109%, the next skill's first 125%
            c.hit("A")
        assert c.coef("A") == 1.25
        c.count["A"] = 19
        assert c.coef("A") == 2.0
        c.count["A"] = 40
        assert c.coef("A") == 2.0
        c.on_action("D", True, normal=True)  # a normal attack does not end the other side's combo
        assert c.count["A"] == 40
        c.on_action("D", True)  # a skill of the other side does
        assert c.count["A"] == 0

    def test_cooldown_and_buff_clocks(self, mechanics):
        b = self.fight(mechanics, {"L": template(1)}, {"L": template(2)})
        u = b.sides["A"][0]
        u.w = [600.0]
        u.bf = [{"key": "Attack", "v": 0.1, "left": 300, "src": 1}]
        b.tick(30)  # one second
        assert u.w == [540.0]  # weapon cooldown: 60 per second (60 fps logic)
        assert u.bf[0]["left"] == 240  # buffs: 60 per second too (recorded fights)


# The video openings (opening_check.py of the research): attacker deck (L, M, R),
# the observed attacker skill order and the first skill's delay after the battle start.
OBS = [
    ((33032, 32035, 35018), ["R", "M"], 2.0),
    ((32035, 34048, 35036), ["R"], 1.75),
    ((32022, 32028, 34048), ["R", "L", "M"], 4.5),
    ((32022, 32028, 34048), ["R", "L", "M"], None),
    ((32035, 35036, 34039), ["L", "M"], 1.0),
    ((32035, 34048, 35036), ["L", "M", "R"], 4.0),
    ((32035, 35036, 34039), ["L", "M"], 1.0),
    ((32035, 35036, 34039), ["L", "M"], 1.0),
    ((32035, 34048, 35036), ["R", "L", "M"], 0.5),
    ((32035, 34048, 35036), ["R", "L"], 3.0),
    ((53002, 31032, 31030), ["M"], 5.5),
    ((53002, 31032, 31030), ["M"], 3.0),
    ((53002, 31032, 31030), ["M"], 3.5),
    ((31031, 53002, 31032), ["R"], 5.5),
    ((53002, 33030, 31032), ["M", "R"], 6.0),
    ((31030, 31032, 53002), ["M"], 3.5),
    ((31030, 31032, 53002), ["M"], 3.0),
    ((31030, 31032, 53002), ["M"], 2.0),
    ((31030, 31032, 53002), ["M"], 3.0),
    ((31030, 31032, 53002), ["M"], 3.0),
    ((53002, 33032, 33030), ["R"], 3.0),
]
DEFENSE = (31032, 35036, 33029)


@pytest.fixture(scope="class")
def video_opening():
    t = tables()
    costumes = sorted({c for deck, _, _ in OBS for c in deck} | set(DEFENSE))
    with stage_dir() as (_, path), use_sim(t):
        stage.Stager(cli_invoke(path), t).build(costume_ids=costumes)
        save = open_save(path)
        try:
            yield SimpleNamespace(stage=save)
        finally:
            save.db.close()


@needs_stage
class TestVideoOpening:
    def deck(self, video_opening, costumes, number):
        specs = [
            model.CharacterSpec(
                model.PieceRef("costume", video_opening.stage.pick("costume", costume_id=c), "stage"), None, [], None, [], None
            )
            for c in costumes
        ]
        return model.compose(video_opening.stage, video_opening.stage, specs, 2, number, tables())

    def test_opening_matches_video(self, video_opening):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle, rules, units  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        params = rules.P
        dfn = dict(units.units_for(self.deck(video_opening, DEFENSE, 2), tables()))
        first_ok, terr = 0, []
        for costumes, seq, t0 in OBS:
            att = dict(units.units_for(self.deck(video_opening, costumes, 1), tables()))
            b = battle.Battle(att, dfn, seeded(params["SEED"]))
            events = []
            orig = b.run_ops

            def spy(u, ops, hits, comp_atk=None, b=b, orig=orig, events=events):
                if ops is u.t["cs"]["ops"]:
                    events.append((b.t / params["FPS"], u.side, u.slot))
                return orig(u, ops, hits, comp_atk)

            b.run_ops = spy
            b.run_opening()
            a = [(t, s) for t, side, s in events if side == "A"]
            first_ok += bool(a) and a[0][1] == seq[0]
            if t0 is not None and a:
                terr.append(abs(a[0][0] - t0))
        assert first_ok >= 19, f"first attacker skill right in {first_ok}/21"
        assert statistics.mean(terr) <= 1.2 + 0.05, f"mean first-skill timing error {statistics.mean(terr):.2f} s"


# Fights whose end the videos show: attacker (L, M, R), the defender, and the
# video's win time in seconds. DFMQmpJxA-A's Farplane attacks a stall team (the
# one the same video shows as its stall defense). Fo5jCU4TIxc's rank-1 deck
# (33032, 32035, 35018; won in 13 s) is left out: its opponent was unreadable,
# and the top defense is no stand-in for a rank-4 player's deck.
WIN_TIMES = [((32035, 34048, 35036), (32028, 34048, 31032), 32.0)]
# DFMQmpJxA-A 10:52.75: New Year's Belle Sarafa at 1% HP, Treason's Void Boon, a crit: 306,573.
VIDEO_HIT = 306573


@pytest.fixture(scope="class")
def win_time():
    t = tables()
    ex = experts.Experts.load(t)
    lineups = [lineup for a, d, _ in WIN_TIMES for lineup in (a, d)]
    plan = equip.stage_plan(lineups, t, ex)
    with staged_save(plan, t) as (_, _, save), use_sim(t):
        yield SimpleNamespace(stage=save, experts=ex)


@needs_stage
class TestWinTime:
    def deck(self, win_time, lineup, number):
        return equip.equip(lineup, equip.Mode("best"), win_time.stage, win_time.stage, tables(), win_time.experts, deck_number=number).deck

    def test_team_stat_passives_not_counted_twice(self, win_time):
        """The stats already hold every ability status, the party-wide ones included (power.character_stats).

        Battle start must not add them again.
        """
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle, units  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        side = dict(units.units_for(self.deck(win_time, WIN_TIMES[0][1], 2), tables()))
        b = battle.Battle(side, side, seeded(0))
        for u in b.sides["A"]:
            assert u.maxhp == u.t["hp"], u.t["name"]
            assert (u.team_atk, u.team_def) == (0.0, 0.0), u.t["name"]

    def test_hit_matches_video(self, win_time):
        """Sarafa's Void Boon crit at 1% HP on the stall team's Saryu.

        It lands within 10% of the 306,573 the video shows, with the client's damage formula (it fixed the old DEF_K guess).
        """
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle, units  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        att, dfn, _ = WIN_TIMES[0]
        b = battle.Battle(
            dict(units.units_for(self.deck(win_time, att, 1), tables())),
            dict(units.units_for(self.deck(win_time, dfn, 2), tables())),
            seeded(0),
        )
        sarafa = next(u for u in b.sides["A"] if u.cid == 35036)
        saryu = next(u for u in b.sides["D"] if u.cid == 34048)
        sarafa.hp, saryu.st, sarafa.t = sarafa.maxhp * 0.01, [], dict(sarafa.t, crit=1.0)
        # the video player's karma is not known: the deck here rolls "damage x1.6 at 60% HP or less", left out of this hit
        assert sarafa.c_always == [[1.6, 2, 0.6]]
        sarafa.c_always = []
        ws = sarafa.t["wskills"][0]
        hp0 = saryu.hp
        b.hit(sarafa, saryu, next(o for o in ws["ops"] if o["op"] == "dmg")["power"], ws["hits"])
        assert abs((hp0 - saryu.hp) / VIDEO_HIT - 1) < 0.10, f"hit {hp0 - saryu.hp:.0f}, video {VIDEO_HIT}"

    def test_video_win_times_in_range(self, win_time):
        """The video's attack wins somewhere in the range a fight can take.

        Seeds and both openings are tried, as the bake scores decks (sim.score), and its wins land within half to twice the video's time. The video player's own memoirs and opening are unknown; this matchup turns on who fires their start-of-battle skills first (a revive decides it).
        """
        for att, dfn, video in WIN_TIMES:
            a, d = self.deck(win_time, att, 1), self.deck(win_time, dfn, 2)
            fights = [sim.simulate(a, d, tables(), seed=s, attacker_manual=m) for s in range(8) for m in (True, False)]
            won = sorted(f["t"] for f in fights if f["win"] == "A")
            assert won, f"{att} never wins in {len(fights)} fights (video: a win in {video} s)"
            median = statistics.median(won)
            assert video / 2 <= median <= video * 2, f"{att}: median win {median:.1f} s, video {video} s"
