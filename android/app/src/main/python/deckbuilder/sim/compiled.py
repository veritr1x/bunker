"""Fights run by the server's compiled simulator (overlays/server/internal/fightsim).

That package is this simulator's Arena fight (battle.Battle, the default rules) and Subjugation wave
(subjugation_battle.SubjugationBattle on Auto) ported to Go statement by statement: the same numbers, 25 to 50 times as
fast. Python still builds the fighters; this module sends them with the rules' numbers and reads the results.

Nothing here decides a result. scores() and waves() answer None when no runner is set, the rules are not the ported
ones, or the server does not answer or does not know the request (an older build): the caller then runs the fights in Python, which gives
the same numbers.
"""

from __future__ import annotations

import sys
import threading
import time

# The rules the Go engine implements; with any other value the fights stay in Python.
PORTED = {
    "ENGINE": "queue",
    "ACTION_MODEL": "game",
    "DAMAGE": "game",
    "TARGET_RULE": "smart",
    "COMP_TARGET": "reliance",
    "TIE_ORDER": "defender_first",
    "TIMEOUT_RULE": "hp_ratio",
    "COMBO": "table",
    "COMBO_RESET": "other_side_acts",
    "COMBO_COUNT_NA": True,
    "AGI_BUILD": 0,
    "FOCUS_CID": 0,
    "OPEN_INTERLEAVE": False,
    "HOLD_VS_DAUNTLESS": False,
    "ATTACKER_MANUAL": True,
}

FIGHTS = '{"action": "fights"'  # how a fights request starts as text: a runner may send it another way than a save's edit
_runner = None  # payload dict -> reply dict ({"ok", "data" | "error"}), or None: no compiled simulator
_refused = -1e9  # when the runner last failed or did not know the request: not asked again for RETRY_S
RETRY_S = 60.0
_lock = threading.Lock()
_units: dict = {}  # a fighter's skills, by identity -> (those objects, its JSON form): made once (see _Request.unit)
_UNITS_KEPT = 20000


def set_runner(runner) -> None:
    """Send requests through runner(payload) -> reply, or through nothing (None): the fights then run in Python."""
    global _runner, _refused
    with _lock:
        _runner, _refused = runner, -1e9
        _units.clear()


def available() -> bool:
    """Whether a request would be sent now: a runner is set, it did not just fail, and the rules are the ported ones."""
    from deckbuilder.sim import rules  # noqa: PLC0415 - sim modules are reloaded by use(tables)

    return _runner is not None and time.monotonic() - _refused >= RETRY_S and all(rules.P.get(k) == v for k, v in PORTED.items())


def _plain(x):
    """X as JSON holds it. An op carries its identity ("_id"): a status or buff replaces the one from the same op."""
    if isinstance(x, dict):
        d = {str(k): _plain(v) for k, v in x.items()}
        if "op" in x:
            d["_id"] = id(x)
        return d
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


_LEFT_OUT = ("team", "lb", "atk_bases", "bonus")  # sent in its own form, or used before the fight (the quest's bonus)


def unit_json(unit, slot) -> dict:
    """One fighter (units.build_unit) as the Go engine reads it."""
    d = {k: _plain(v) for k, v in unit.items() if k not in _LEFT_OUT}
    d["team"] = [[stat, kind, cond, v] for (stat, kind, cond), v in unit["team"].items()]
    d["slot"] = slot
    return d


def rules_json() -> dict:
    """The rules' numbers and tables, as the request carries them."""
    from deckbuilder.sim import rules  # noqa: PLC0415 - sim modules are reloaded by use(tables)

    p: dict = {k: (list(v) if isinstance(v, tuple) else v) for k, v in rules.P.items()}
    p["GAUGE_NA"] = {str(k): v for k, v in dict(p["GAUGE_NA"]).items()}
    return {
        "P": p,
        "combo": rules._combo_table()[1],  # noqa: SLF001 - the table the Combo class reads
        "buff_curve": rules.buff_curve(),
        "adv": [[a, d, v] for (a, d), v in rules.ADV.items()],
        "elemn": {str(k): v for k, v in rules.ELEMN.items()},
        # sum() of floats is compensated from Python 3.12 on: the HP shares differ in their last digit
        "sum": "compensated" if sys.version_info >= (3, 12) else "plain",
    }


def subjugation_json(bosses, jobs) -> dict:
    """The Subjugation part of a request. bosses: [(unit template, [bighunt.Phase])]; jobs: wave dicts."""
    from deckbuilder.sim import subjugation_battle as sb  # noqa: PLC0415 - sim modules are reloaded by use(tables)

    return {
        "sub": sb.SUBJUGATION,
        "boss_cast": {str(k): v for k, v in sb.BOSS_CAST.items()},
        "boss_no_cooldown": list(sb.BOSS_NO_COOLDOWN),
        "boss_time": {str(k): v for k, v in sb.BOSS_TIME.items()},
        "boss_na_time": sb.BOSS_NA_TIME,
        "boss_chains": {str(k): [list(c) for c in v] for k, v in sb.BOSS_CHAINS.items()},
        "hit_cap_down": sb.HIT_CAP_DOWN,
        "gauge_skill_share": sb.GAUGE_SKILL_SHARE,
        "pve": [sb.PVE_ADV, sb.PVE_DISADV],
        "boss_resist": sb.BOSS_RESIST,
        "bosses": [
            {
                "unit": unit_json(unit, "M"),
                "phases": [
                    {
                        "order": p.order,
                        "frames": p.frames,
                        "thresholds": [[x.at, x.down, x.frames, x.ratio] for x in p.thresholds],
                        "gauge_rows": {str(k): [list(r) for r in v] for k, v in p.gauge_rows.items()},
                    }
                    for p in phases
                ],
            }
            for unit, phases in bosses
        ],
        "waves": jobs,
    }


class _Request:
    """The fighters and sides of one request.

    A fight only reads a fighter, and decks share fighters that differ in their stats alone (units.with_stats: a
    teammate's party-wide statuses). So a fighter's skills go once into "units", and each side names it with its stats.
    """

    def __init__(self):
        self.units, self.sides = [], []
        self._unit, self._side = {}, {}

    def unit(self, u) -> int:
        key = (id(u["cs"]), id(u["wskills"]), id(u["passives"]))  # what with_stats leaves alone
        i = self._unit.get(key)
        if i is None:
            kept = _units.get(key)
            if kept is None or kept[0][0] is not u["cs"] or kept[0][1] is not u["wskills"] or kept[0][2] is not u["passives"]:
                with _lock:
                    if len(_units) >= _UNITS_KEPT:
                        _units.clear()
                    kept = _units[key] = ((u["cs"], u["wskills"], u["passives"]), unit_json(u, ""))
            i = self._unit[key] = len(self.units)
            self.units.append(kept[1])
        return i

    def side(self, side) -> int:
        i = self._side.get(id(side))
        if i is None:
            i = self._side[id(side)] = len(self.sides)
            self.sides.append(
                [
                    {
                        "of": self.unit(u),
                        "slot": slot,
                        "hp": u["hp"],
                        "atk": u["atk"],
                        "df": u["df"],
                        "agi": u["agi"],
                        "crit": u["crit"],
                        "critdmg": u["critdmg"],
                        "comp_atk": u["comp"]["atk"] if u.get("comp") else None,
                    }
                    for slot, u in side.items()
                ]
            )
        return i

    def payload(self, **more) -> dict:
        return {"action": "fights", **more, "rules": rules_json(), "units": self.units, "sides": self.sides}  # the action first: FIGHTS


def _ask(payload, threads=0):
    """The reply's data, or None when there is no compiled simulator for this request."""
    global _refused  # noqa: PLW0603 - remembers that the server does not know the request
    if not available():
        return None
    try:
        reply = _runner({**payload, "threads": int(threads)})
    except Exception:
        reply = None
    if not isinstance(reply, dict) or not reply.get("ok"):
        _refused = time.monotonic() or 1e-9
        return None
    return reply.get("data") or {}


def scores(pairs, runs=None, threads=0):
    """battle.score_sides for every (attacker side, defender side): [(win share, margin)], or None (see the module's note)."""
    pairs = list(pairs)
    if not pairs:
        return []
    if not available():
        return None
    q = _Request()
    arena = [[q.side(a), q.side(d)] for a, d in pairs]
    data = _ask(q.payload(arena=arena, runs=int(runs or 0)), threads)
    if data is None or len(data.get("arena") or ()) != len(pairs):
        return None
    return [(w, m) for w, m in data["arena"]]


def fights(jobs, threads=0):
    """One fight for every (attacker side, defender side, attacker_manual, seed), or None (see the module's note).

    Each as (the attacker won, its HP share, the defender's, seconds, chance draws): what battle.Battle(...).run() gives
    as "win" == "A", "hpA", "hpD", "t" and Battle.chance_draws.
    """
    jobs = list(jobs)
    if not jobs:
        return []
    if not available():
        return None
    q = _Request()
    rows = [[q.side(a), q.side(d), 1 if manual else 0, int(seed)] for a, d, manual, seed in jobs]
    data = _ask(q.payload(fights=rows), threads)
    if data is None or len(data.get("fights") or ()) != len(jobs):
        return None
    return [(won == 1, hp_a, hp_d, t, int(chance)) for won, hp_a, hp_d, t, chance in data["fights"]]


def waves(jobs, threads=0):
    """subjugation_battle.wave for every job, without "per": [result dict], or None (see the module's note).

    jobs: (party side, boss unit template, [bighunt.Phase] of the fight, phase index, gauge, seed).
    """
    jobs = list(jobs)
    if not jobs:
        return []
    if not available():
        return None
    from deckbuilder.sim import subjugation_battle as sb  # noqa: PLC0415 - sim modules are reloaded by use(tables)

    if sb.SUBJUGATION["FLOW"] != "game" and sb.SUBJUGATION.get("CHARACTER_SKILLS"):
        return None
    q, bosses, boss_index, out = _Request(), [], {}, []
    entered = {}  # (party, boss) -> the party with the quest's bonus
    for party, unit, phases, phase, gauge, seed in jobs:
        k = (id(party), id(unit))
        if k not in entered:
            entered[k] = sb.with_bonus(party, unit)
        b = boss_index.get(id(unit))
        if b is None:
            b = boss_index[id(unit)] = len(bosses)
            bosses.append((unit, phases))
        out.append({"party": q.side(entered[k]), "boss": b, "phase": int(phase), "gauge": float(gauge), "seed": int(seed)})
    data = _ask(q.payload(subjugation=subjugation_json(bosses, out)), threads)
    if data is None or len(data.get("waves") or ()) != len(jobs):
        return None
    return [dict(w, boss_casts=[tuple(c) for c in w["boss_casts"]]) for w in data["waves"]]


def request(sides, **more) -> dict:
    """A request holding these sides in this order (the recorder of the Go engine's test file)."""
    q = _Request()
    for s in sides:
        q.side(s)
    return q.payload(**more)


def cli_runner(tool):
    """A runner that hands each request to the bunker-edit program at `tool` (the bake and the tests; the app asks its server)."""
    import json  # noqa: PLC0415 - only the bake and tests come here
    import subprocess  # noqa: PLC0415 - only the bake and tests come here

    def run(payload):
        out = subprocess.run([str(tool)], input=json.dumps(payload), capture_output=True, text=True, check=False, encoding="utf-8")  # noqa: S603 - the project's own tool
        lines = out.stdout.strip().splitlines()
        return json.loads(lines[-1]) if lines else {"ok": False, "error": out.stderr}

    return run


def serve_runner(tool):
    """A runner that keeps one `bunker-edit serve` process and sends it a request a line (the bake: a process per worker).

    The process starts with the first request and ends with this one (its input closes). After a failure it is
    dropped, and the next request starts a new one.
    """
    import contextlib  # noqa: PLC0415 - only the bake and tests come here
    import json  # noqa: PLC0415 - only the bake and tests come here
    import subprocess  # noqa: PLC0415 - only the bake and tests come here

    state = {"proc": None}
    lock = threading.Lock()

    def drop():
        proc, state["proc"] = state["proc"], None
        if proc is not None:
            with contextlib.suppress(OSError):
                proc.kill()

    def run(payload):
        line = json.dumps(payload).encode("utf-8") + b"\n"
        with lock:
            try:
                proc = state["proc"]
                if proc is None or proc.poll() is not None:
                    proc = state["proc"] = subprocess.Popen(  # noqa: S603 - the project's own tool
                        [str(tool), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
                    )
                proc.stdin.write(line)
                proc.stdin.flush()
                return json.loads(proc.stdout.readline())  # an empty line (the process ended) is no JSON
            except (OSError, ValueError) as e:
                drop()
                return {"ok": False, "error": str(e)}

    run.close = lambda: drop()  # noqa: PLW0108 - a name for the tests
    return run
