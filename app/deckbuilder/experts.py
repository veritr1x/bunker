"""What experienced Arena players picked (data/experts.json).

Ids and weights are reduced from the nierrein.guide tier lists, and loadouts and decks are read from Arena videos
(scripts/deck_tools/build_deckbuilder_experts.py).

Experts pick the lineup; the data equips it, and may overrule an expert choice only with a stated reason
(deckbuilder.equip, deckbuilder.generate).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("deckbuilder.experts")
DATA = Path(__file__).resolve().parent / "data" / "experts.json"


@dataclass(frozen=True)
class ExpertLineup:
    name: str
    costumes: tuple  # left, middle, right
    loadout: dict | None  # costume id (str) -> {weapons, memoir_set, companion, debris}
    source: str
    role: str = "attack"
    weight: float = 0.0  # share of the meta pool


class Experts:
    def __init__(self, costumes: dict, lineups: list):
        self._costumes = costumes
        self._lineups = lineups

    @classmethod
    def load(cls, tables, path: Path | None = None) -> Experts:
        data = json.loads(Path(path or DATA).read_text())
        known = tables.idx("Costume", "CostumeId")
        costumes = {}
        for k, v in data.get("costumes", {}).items():
            if int(k) not in known:
                log.warning("expert costume %s is not in the game data; skipped", k)
                continue
            costumes[int(k)] = v
        lineups = []
        for entry in data.get("lineups", []):
            missing = [c for c in entry["costumes"] if c not in known]
            if missing:
                log.warning("expert lineup %r names %s, not in the game data; skipped", entry["name"], missing)
                continue
            lineups.append(
                ExpertLineup(
                    entry["name"],
                    tuple(entry["costumes"]),
                    entry.get("loadout") or None,
                    entry.get("source", ""),
                    entry.get("role", "attack"),
                )
            )
        return cls(costumes, lineups)

    def weight(self, costume_id: int) -> float:
        return float(self._costumes.get(costume_id, {}).get("weight", 0.0))

    def roles(self, costume_id: int) -> set:
        return set(self._costumes.get(costume_id, {}).get("roles", []))

    def costumes(self) -> list:
        """Expert picks, best first."""
        return sorted(self._costumes, key=lambda c: (-self.weight(c), c))

    def lineups(self) -> list:
        return list(self._lineups)

    def meta_pool(self) -> list:
        """The weighted meta lineup pool (weights sum to 1).

        The lineups General best is measured against, weighted (summing to 1) by how strong their costumes are rated; each lineup
        appears once.
        """
        seen, pool = set(), []
        for expert in self._lineups:
            if expert.costumes in seen:
                continue
            seen.add(expert.costumes)
            pool.append(expert)
        raw = [sum(self.weight(c) for c in expert.costumes) or 0.1 for expert in pool]
        total = sum(raw)
        return [
            ExpertLineup(expert.name, expert.costumes, expert.loadout, expert.source, expert.role, w / total)
            for expert, w in zip(pool, raw, strict=False)
        ]
