"""The status-aware Arena simulator (ported from the research prototype).

Call use(tables) once with the active master data; it (re)loads the modules
whose indexes are built from it. Then:

    from deckbuilder import sim
    sim.use(tables)
    outcome = sim.simulate(attacker_deck, defender_deck, tables, seed=0)
    rate = sim.win_rate(attacker_deck, defender_deck, tables)
"""

from __future__ import annotations

import importlib
import sys

_tables = None
_MODULES = ("data", "status", "rules", "units", "battle", "subjugation_battle")


def _bound():
    if _tables is None:
        raise RuntimeError("deckbuilder.sim.use(tables) first")
    return _tables


_use_lock = __import__("threading").RLock()


def use(tables) -> None:
    """Bind the active master tables and reload the simulator modules that index them."""
    with _use_lock:
        _use(tables)


def _use(tables) -> None:
    global _tables  # noqa: PLW0603 - module-level simulator table binding
    if _tables is tables:
        return
    _tables = tables
    for name in _MODULES:
        full = f"deckbuilder.sim.{name}"
        if full in sys.modules:
            importlib.reload(sys.modules[full])
        else:
            importlib.import_module(full)


def simulate(attacker, defender, tables, seed: int = 0, attacker_manual: bool = True):
    """Run one simulated Arena fight and return its outcome dictionary."""
    use(tables)
    from deckbuilder.sim import battle  # noqa: PLC0415 - fetch reloaded battle module after use(tables)

    return battle.simulate(attacker, defender, tables, seed=seed, attacker_manual=attacker_manual)


def score(attacker, defender, tables, runs: int | None = None) -> tuple[float, float]:
    """Average win share and HP margin over runs seeds and both openings."""
    use(tables)
    from deckbuilder.sim import battle  # noqa: PLC0415 - fetch reloaded battle module after use(tables)

    return battle.score(attacker, defender, tables, runs=runs)


def score_sides(pairs, runs: int | None = None) -> list:
    """battle.score_sides for every (attacker side, defender side), after use(tables).

    All of them go to the server's compiled simulator in one request where there is one (sim.compiled), else each is
    fought here: the numbers are the same.
    """
    from deckbuilder.sim import battle, compiled  # noqa: PLC0415 - fetch reloaded battle module after use(tables)

    pairs = list(pairs)
    out = compiled.scores(pairs, runs)
    if out is None:
        out = [battle.score_sides(a, d, runs) for a, d in pairs]
    return out


def waves(party, unit, phases, phase: int, gauge: float, seeds) -> list:
    """subjugation_battle.wave of one party for every seed, without each fighter's own damage ("per")."""
    from deckbuilder.sim import compiled  # noqa: PLC0415 - fetch reloaded battle module after use(tables)
    from deckbuilder.sim import subjugation_battle as sb  # noqa: PLC0415 - fetch reloaded battle module after use(tables)

    out = compiled.waves([(party, unit, phases, phase, gauge, s) for s in seeds])
    if out is None:
        out = [sb.wave(party, unit, phases[phase], gauge=gauge, seed=s) for s in seeds]
        for r in out:
            r.pop("per", None)
    return out


def boss_phase(party, boss, phase, tables, seed: int = 0) -> dict:
    """One Subjugation phase (deckbuilder.bighunt): damage dealt, knock-downs, time lasted."""
    use(tables)
    from deckbuilder.sim import battle  # noqa: PLC0415 - fetch reloaded battle module after use(tables)

    return battle.boss_phase(party, boss, phase, tables, seed=seed)


def win_rate(attacker, defender, tables, runs: int | None = None) -> float:
    """Average share of fights the attacker wins over runs seeds and both openings."""
    use(tables)
    from deckbuilder.sim import battle  # noqa: PLC0415 - fetch reloaded battle module after use(tables)

    return battle.win_rate(attacker, defender, tables, runs=runs)
