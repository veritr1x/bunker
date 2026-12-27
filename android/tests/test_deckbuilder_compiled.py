"""Deck Builder: fights run by the server's compiled simulator give Python's numbers (deckbuilder/sim/compiled.py).

The Go engine's own tests replay recorded fights (overlays/server/internal/fightsim). These check the way there and
back: the request Python builds, the fall back to Python, and, with bunker-edit built, the same scores and waves.
"""

from __future__ import annotations

import json

import pytest
from deckbuilder import bighunt, model
from deckbuilder_testlib import FIX, _edit_tool, needs_master, tables, use_sim


@pytest.fixture
def env():
    with use_sim(tables()):
        # sim submodules require sim.use(tables()) binding before import.
        from deckbuilder.sim import battle, compiled  # noqa: PLC0415 - requires sim.use(tables()) binding before import
        from deckbuilder.sim import subjugation_battle as sb  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        sides = []
        for f in sorted((FIX / "saves").glob("*.json")):
            base = model.Save(model.rows_to_db(json.loads(f.read_text())), 1)
            for row in base.q("select deck_type, user_deck_number from user_decks where user_id=?"):
                side = battle._side(model.Deck(base, row["deck_type"], row["user_deck_number"]), tables())
                if side:
                    sides.append(side)
        try:
            yield battle, compiled, sb, sides
        finally:
            compiled.set_runner(None)


@needs_master
class TestRequest:
    def test_without_a_runner_the_fights_stay_in_python(self, env):
        _battle, compiled, _sb, sides = env
        assert not compiled.available()
        assert compiled.scores([(sides[0], sides[1])]) is None
        assert compiled.scores([]) == []

    def test_each_side_is_sent_once_and_ops_keep_their_identity(self, env):
        _battle, compiled, _sb, sides = env
        sent = []
        compiled.set_runner(lambda payload: sent.append(payload) or {"ok": True, "data": {"arena": [[1.0, 0.5], [0.0, -0.5], [0.5, 0.0]]}})
        pairs = [(sides[0], sides[1]), (sides[1], sides[0]), (sides[0], sides[2])]
        assert compiled.scores(pairs, runs=3) == [(1.0, 0.5), (0.0, -0.5), (0.5, 0.0)]
        (q,) = sent
        assert q["action"] == "fights" and q["runs"] == 3
        assert len(q["sides"]) == 3 and q["arena"] == [[0, 1], [1, 0], [0, 2]]
        assert q["rules"]["sum"] in ("compensated", "plain") and q["rules"]["P"]["ENGINE"] == "queue"
        fighter = q["sides"][0][0]
        assert fighter["slot"] in q["rules"]["P"]["SLOT_ORDER"] and fighter["hp"] > 0
        unit = q["units"][fighter["of"]]
        assert isinstance(unit["team"], list)
        ops = [o for u in q["units"] for o in u["cs"]["ops"]]
        assert ops and all(isinstance(o["_id"], int) for o in ops)
        json.dumps(q)  # nothing in it that JSON cannot hold

    def test_fighters_that_differ_in_stats_alone_share_their_skills(self, env):
        _battle, compiled, _sb, sides = env
        from deckbuilder.sim import units  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        stronger = {
            slot: units.with_stats(u, {"hp": u["hp"] * 2, "atk": u["atk"], "df": u["df"], "agi": 1000, "crit": 100, "critdmg": 1500})
            for slot, u in sides[0].items()
        }
        q = compiled.request([sides[0], stronger])
        assert len(q["units"]) == len(sides[0])
        assert [f["of"] for f in q["sides"][0]] == [f["of"] for f in q["sides"][1]]
        assert q["sides"][1][0]["hp"] == q["sides"][0][0]["hp"] * 2

    def test_a_server_that_does_not_know_fights_is_not_asked_again(self, env):
        _battle, compiled, _sb, sides = env
        asked = []
        compiled.set_runner(lambda payload: asked.append(1) or {"ok": False, "error": "unknown action"})
        assert compiled.scores([(sides[0], sides[1])]) is None
        assert compiled.scores([(sides[0], sides[1])]) is None
        assert asked == [1] and not compiled.available()

    def test_a_runner_that_fails_means_python(self, env):
        _battle, compiled, _sb, sides = env

        def broken(payload):
            raise OSError("no server")

        compiled.set_runner(broken)
        assert compiled.scores([(sides[0], sides[1])]) is None

    def test_other_rules_than_the_ported_ones_stay_in_python(self, env):
        battle, compiled, _sb, sides = env
        compiled.set_runner(lambda payload: pytest.fail("asked the compiled simulator"))
        battle.P["TARGET_RULE"] = "slot"
        try:
            assert not compiled.available()
            assert compiled.scores([(sides[0], sides[1])]) is None
        finally:
            battle.P["TARGET_RULE"] = "smart"


@needs_master
class TestSameNumbers:
    @pytest.fixture
    def tool(self, env):
        tool = _edit_tool()
        if tool is None:
            pytest.skip("bunker-edit is not built")
        _battle, compiled, _sb, _sides = env
        compiled.set_runner(compiled.cli_runner(tool))
        if compiled.scores([(_sides[0], _sides[1])]) is None:
            pytest.skip("this bunker-edit does not know fights (built before the compiled simulator)")
        return tool

    def test_scores_equal_pythons(self, env, tool):
        battle, compiled, _sb, sides = env
        pairs = [(a, d) for a in sides for d in sides if a is not d]
        for runs in (None, 3):
            assert compiled.scores(pairs, runs) == [battle.score_sides(a, d, runs) for a, d in pairs]

    def test_one_kept_process_answers_request_after_request(self, env, tool):
        battle, compiled, _sb, sides = env
        run = compiled.serve_runner(tool)
        compiled.set_runner(run)
        try:
            if compiled.scores([(sides[0], sides[1])]) is None:
                pytest.skip("this bunker-edit has no serve mode")
            pairs = [(a, d) for a in sides[:4] for d in sides[4:8]]
            want = [battle.score_sides(a, d, None) for a, d in pairs]
            for _ in range(3):
                assert compiled.scores(pairs) == want
            assert run({"action": "list"})["ok"] is False  # a save's edit is not answered here
            assert compiled.scores(pairs) == want  # and the process goes on
            run.close()
            assert compiled.scores(pairs) == want  # a new process after the old one ended
        finally:
            run.close()

    def test_single_fights_equal_pythons(self, env, tool):
        import random  # noqa: PLC0415

        battle, compiled, _sb, sides = env
        jobs = [(a, d, manual, seed) for a in sides[:3] for d in sides[3:6] for manual in (True, False) for seed in (0, 5)]
        want = []
        for a, d, manual, seed in jobs:
            b = battle.Battle(a, d, random.Random(seed), manual)  # noqa: S311 - simulation RNG
            b.logging = False
            r = b.run()
            want.append((r["win"] == "A", r["hpA"], r["hpD"], r["t"], b.chance_draws))
        assert compiled.fights(jobs, threads=1) == want

    def test_a_deck_from_cached_fighters_scores_as_python(self, env, tool):
        battle, compiled, _sb, sides = env
        from deckbuilder.sim import units  # noqa: PLC0415 - requires sim.use(tables()) binding before import

        other = {
            slot: units.with_stats(
                u,
                {
                    "hp": u["hp"] * 0.8,
                    "atk": u["atk"] * 1.3,
                    "df": u["df"],
                    "agi": u["agi"],
                    "crit": 200,
                    "critdmg": 1700,
                    "comp_atk": 1234,
                },
            )
            for slot, u in sides[0].items()
        }
        pairs = [(other, sides[1]), (sides[1], other), (sides[0], sides[1])]
        assert compiled.scores(pairs) == [battle.score_sides(a, d) for a, d in pairs]

    def test_waves_equal_pythons(self, env, tool):
        battle, compiled, sb, _sides = env
        fight = json.loads((FIX / "fights" / "fire_d5.json").read_text())
        decks = [
            model.Deck.from_inputs({"tables": fight["tables"], "user_id": 1, "deck_type": 5, "deck_number": w["deck_number"]})
            for w in fight["waves"]
        ]
        parties = [battle._side(d, tables()) for d in decks]
        f = bighunt.boss(tables(), fight["boss_id"]).fights[fight["difficulty"]]
        unit = bighunt.boss_unit(f, decks[0].save, tables())
        jobs = [
            (party, unit, f.phases, i, gauge, seed)
            for party in parties
            for i in range(len(f.phases))
            for gauge in (0.0, 1500.0)
            for seed in (0, 4)
        ]
        got = compiled.waves(jobs)
        assert got is not None
        for (party, unit, phases, i, gauge, seed), g in zip(jobs, got, strict=True):
            want = sb.wave(party, unit, phases[i], gauge=gauge, seed=seed)
            want.pop("per")
            assert g == want


class TestKeptConnection:
    """On a computer the fights go to the server's control address: on one kept connection (desktop_runtime)."""

    @pytest.fixture
    def control(self, monkeypatch):
        import http.server  # noqa: PLC0415
        import threading  # noqa: PLC0415

        import desktop_runtime  # noqa: PLC0415

        seen = {"connections": 0, "requests": [], "drop": False}

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                seen["connections"] += 1
                super().setup()

            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                seen["requests"].append((self.path, self.headers["X-Bunker-Token"], body.decode()))
                answer = b'{"ok": true, "data": {}}'
                self.send_response(200)
                self.send_header("content-length", str(len(answer)))
                if seen["drop"]:
                    self.send_header("connection", "close")
                    self.close_connection = True
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(desktop_runtime, "_control", f"http://127.0.0.1:{server.server_address[1]}")
        monkeypatch.setattr(desktop_runtime, "_token", "secret")
        monkeypatch.setattr(desktop_runtime, "_fights", None)
        try:
            yield desktop_runtime, seen
        finally:
            server.shutdown()
            server.server_close()

    def test_fights_share_a_connection_and_an_edit_does_not(self, control):
        runtime, seen = control
        fights = json.dumps({"action": "fights", "arena": []})
        for _ in range(3):
            assert json.loads(runtime._edit(None, None, fights))["ok"]
        assert seen["connections"] == 1
        assert json.loads(runtime._edit(None, None, json.dumps({"action": "list"})))["ok"]
        assert seen["connections"] == 2
        assert {(path, token) for path, token, _ in seen["requests"]} == {("/edit", "secret")}

    def test_a_closed_connection_is_opened_again(self, control):
        runtime, seen = control
        fights = json.dumps({"action": "fights", "arena": []})
        seen["drop"] = True  # the server closes after each answer
        for _ in range(3):
            assert json.loads(runtime._edit(None, None, fights))["ok"]
        assert len(seen["requests"]) == 3

    def test_no_server_is_an_error_answer(self, control, monkeypatch):
        runtime, _seen = control
        monkeypatch.setattr(runtime, "_control", "http://127.0.0.1:9")
        assert json.loads(runtime._edit(None, None, json.dumps({"action": "fights"})))["ok"] is False

    @needs_master
    def test_a_request_names_its_action_first(self, env):
        _battle, compiled, _sb, sides = env
        text = json.dumps(dict(compiled.request(sides[:2], arena=[[0, 1]]), threads=0, backup_dir="x"))
        assert text.startswith(compiled.FIGHTS)
