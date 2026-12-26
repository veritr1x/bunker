"""Record the fights the Go simulator's tests replay (overlays/server/internal/fightsim/testdata/golden.json).

The Python simulator is the reference: this runs the fixture decks against each other and the fixture Subjugation
fight's parties against its boss, and writes the request the Go engine gets beside every result Python found. Run it
again after a change to the simulator's rules or to how fighters are built:

    python android/tools/record_fightsim_golden.py
    python android/tools/record_fightsim_golden.py --out overlays/server/internal/fightsim/testdata/golden_weapon_skills.json \
        --sub '{"CHARACTER_SKILLS": false, "COMPANION_SKILLS": false}'

The second holds the boss fights with weapon skills only, so both ways are compared (the tests replay every
testdata/golden*.json). A larger recording, to check the engine on decks that are not in the repository (BUNKER_TEST_FIGHTS names it to the
Go tests): every deck of some saves, and every playable costume as the screening fields it.

    python android/tools/record_fightsim_golden.py --out big.json --save game.db --costumes

It needs the master data dump (DECKBUILDER_MASTER, or .build/deckbuilder/master), as the Deck Builder tests do. The
file notes how this Python adds floats (see compiled.rules_json): record with the Python the app ships (3.12 or later).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "android/app/src/main/python"))

from deckbuilder import bighunt, model, screen, sim  # noqa: E402
from deckbuilder.tables import Tables  # noqa: E402

FIX = ROOT / "android/tools/fixtures/deckbuilder"
BUILD = ROOT / ".build/deckbuilder"
MASTER = Path(os.environ.get("DECKBUILDER_MASTER") or BUILD / "master")
NAMES = Path(os.environ.get("DECKBUILDER_NAMES") or BUILD / "names")
OUT = ROOT / "overlays/server/internal/fightsim/testdata/golden.json"
RUNS = 4
SEEDS = 3


def _renumber(x, seen):
    """Op identities are memory addresses (compiled._plain): number them in order, so a new recording is the same file."""
    if isinstance(x, dict):
        if "_id" in x:
            x["_id"] = seen.setdefault(x["_id"], len(seen) + 1)
        for v in x.values():
            _renumber(v, seen)
    elif isinstance(x, list):
        for v in x:
            _renumber(v, seen)


def main() -> None:
    """Record the fights and write the file."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--save", type=Path, action="append", default=[], help="a game.db whose decks to add")
    ap.add_argument("--sub", type=json.loads, default={}, help="Subjugation rules to change, as JSON (subjugation_battle.SUBJUGATION)")
    ap.add_argument("--costumes", action="store_true", help="add every playable costume as a deck of three of it")
    args = ap.parse_args()
    tables = Tables(MASTER, NAMES if NAMES.exists() else None)
    sim.use(tables)
    from deckbuilder.sim import battle, compiled  # noqa: PLC0415 - sim modules are bound by use(tables)
    from deckbuilder.sim import subjugation_battle as sb  # noqa: PLC0415 - sim modules are bound by use(tables)

    sb.SUBJUGATION.update(args.sub)
    sides, names = [], []
    for f in sorted((FIX / "saves").glob("*.json")):
        base = model.Save(model.rows_to_db(json.loads(f.read_text())), 1)
        for row in base.q("select deck_type, user_deck_number from user_decks where user_id=? order by deck_type, user_deck_number"):
            side = battle._side(model.Deck(base, row["deck_type"], row["user_deck_number"]), tables)  # noqa: SLF001 - the simulator's side builder
            if side:
                sides.append(side)
                names.append(f"{f.stem} {row['deck_type']}/{row['user_deck_number']}")
    schema = base
    for f in args.save:
        con = model.snapshot(f)
        base = model.Save(con, con.execute("select user_id from user_decks limit 1").fetchone()[0])
        for row in base.q("select deck_type, user_deck_number from user_decks where user_id=? order by deck_type, user_deck_number"):
            try:
                side = battle._side(model.Deck(base, row["deck_type"], row["user_deck_number"]), tables)  # noqa: SLF001 - the simulator's side builder
            except (IndexError, KeyError, TypeError, AttributeError, sqlite3.Error):
                continue  # a deck this save does not fill
            if side:
                sides.append(side)
                names.append(f"{f.stem} {row['deck_type']}/{row['user_deck_number']}")
    geared = len(sides)
    arena = [(a, d) for a in range(geared) for d in range(geared) if a != d]
    if args.costumes:
        rng = random.Random(20261225)  # noqa: S311 - which pairs to record
        can_awaken = {r["WeaponId"] for r in tables.T("WeaponAwaken")}
        for cid in sorted(c for c in tables.idx("Costume", "CostumeId") if tables.is_fieldable(c)):
            try:
                side = battle._side(screen._deck(cid, schema, tables, can_awaken), tables)  # noqa: SLF001 - the screening's deck
            except (IndexError, KeyError, TypeError):
                continue
            sides.append(side)
            names.append(f"costume {cid}")
        for a in range(geared, len(sides)):  # each against a few other costumes and one geared deck, both ways
            arena += [(a, d) for d in rng.sample(range(geared, len(sides)), 6)]
            g = rng.randrange(geared)
            arena += [(a, g), (g, a)]
    fights, scores = [], []
    for a, d in arena:
        row = []
        for manual in battle.OPENINGS:
            for seed in range(RUNS):
                b = battle.Battle(sides[a], sides[d], random.Random(seed), manual)  # noqa: S311 - simulation RNG
                b.logging = False
                r = b.run()
                row.append([r["win"], r["how"], r["t"], r["hpA"], r["hpD"], r["kills_A"], r["kills_D"], b.chance_draws])
        fights.append(row)
        scores.append(list(battle.score_sides(sides[a], sides[d], RUNS)))

    fight = json.loads((FIX / "fights" / "fire_d5.json").read_text())
    decks = [
        model.Deck.from_inputs({"tables": fight["tables"], "user_id": 1, "deck_type": 5, "deck_number": w["deck_number"]})
        for w in fight["waves"]
    ]
    parties = [battle._side(d, tables) for d in decks]  # noqa: SLF001 - the simulator's side builder
    f = bighunt.boss(tables, fight["boss_id"]).fights[fight["difficulty"]]
    unit = bighunt.boss_unit(f, decks[0].save, tables)
    jobs, results = [], []
    labels = [f"fire_d5 wave {i + 1}" for i in range(len(parties))]
    if args.save:  # every deck of the saves as a party too
        more = range(4, geared, max(1, (geared - 4) // 40))
        parties += [sides[i] for i in more]
        labels += [f"{names[i]} at the boss" for i in more]
    at = []  # each party's place among the sides, as it enters the quest (its bonus costumes stronger)
    for party, label in zip(parties, labels, strict=True):
        entered = sb.with_bonus(party, unit)
        if not any(entered is s for s in sides):
            sides.append(entered)
            names.append(label)
        at.append(next(i for i, s in enumerate(sides) if s is entered))
    for seed in range(SEEDS):
        for p in range(len(parties)):  # every party through the three waves, the gauge handed on
            gauge = 0.0
            for i, phase in enumerate(f.phases):
                r = sb.wave(parties[p], unit, phase, gauge=gauge, seed=seed)
                jobs.append({"party": at[p], "boss": 0, "phase": i, "gauge": gauge, "seed": seed})
                results.append(
                    {k: r[k] for k in ("damage", "knockdowns", "kd_at", "gauge", "t", "standing")}
                    | {"boss_casts": [list(c) for c in r["boss_casts"]]}
                )
                gauge = r["gauge"]

    request = compiled.request(
        sides, arena=[list(p) for p in arena], runs=RUNS, subjugation=compiled.subjugation_json([(unit, f.phases)], jobs)
    )
    single = [[a, d, 1 if k < RUNS else 0, k % RUNS] for (a, d), row in zip(arena[:20], fights, strict=False) for k in range(len(row))]
    request["fights"] = single
    request = json.loads(json.dumps(request))  # its own copy: the sides' JSON forms are kept by compiled
    _renumber(request, {})
    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        {"python": sys.version.split()[0], "names": names, "request": request, "fights": fights, "scores": scores, "waves": results}
    )
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
    chance = sum(1 for row in fights for x in row if x[7])
    print(f"{out}: {len(sides)} sides, {len(arena) * 2 * RUNS} fights ({chance} with chance), {len(jobs)} waves, {len(text) // 1024} KiB")


if __name__ == "__main__":
    main()
