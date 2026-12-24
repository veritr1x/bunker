"""Read-only charts and inspectors for the visual Deck Builder.

The arena distribution is the installed, unfiltered simulation. A score beside
a selected deck is recomputed for that composition and the chosen opponent.
Viewing a filter preview must never replace the session entry used by Write.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter
from functools import lru_cache
from itertools import islice

from fastapi import HTTPException, Request


@lru_cache(maxsize=4)
def _curve(path, revision, costumes, direction):
    from deckbuilder.baked import REC, SCALE  # noqa: PLC0415 - lazy deckbuilder baked-data import

    raw = zlib.decompress(path.read_bytes())
    n = len(raw) // REC.size
    if not n or len(raw) % REC.size:
        return {}
    # Retain just enough points for a smooth log-rank plot. Do not construct
    # a second 300,000-object rankings list on small phones.
    sample = {round(n ** (step / 255)) for step in range(256)}
    bins = [0] * 20
    appearances = Counter()
    points = []
    column = 5 if direction == "defense" else 3
    leader = []
    for rank, values in enumerate(REC.iter_unpack(raw), 1):
        rate = values[column]
        bins[min(19, rate * 20 // SCALE)] += 1
        if rank in sample:
            points.append([rank, rate * 100 / SCALE])
        if rank <= 1000:
            team = [costumes[idx] for idx in values[:3]]
            appearances.update(team)
            if rank == 1:
                leader = team
    return {"total": n, "points": points, "bins": bins, "appearances": appearances, "top": min(n, 1000), "leader": leader}


def chart(direction: str):
    """Return the arena distribution chart and compatibility flag for direction."""
    from android_deckbuilder import _baked, _stage_baked_ok  # noqa: PLC0415 - deferred until chart request

    if direction not in ("attack", "defense"):
        raise HTTPException(404)
    data = _baked()
    if data is None:
        return {}
    file = data.path / (direction + ".bin.z")
    try:
        return dict(_curve(file, file.stat().st_mtime_ns, tuple(data.costumes), direction), compatible=bool(_stage_baked_ok()))
    except (OSError, IndexError, ValueError, zlib.error):
        return {}


@lru_cache(maxsize=1)
def _roster(tables):
    from deckbuilder import power  # noqa: PLC0415 - lazy deckbuilder stats import

    kinds = power.HP, power.ATK, power.VIT, power.AGI, power.CRIT_RATIO, power.CRIT_ATK
    rarities = tables.idx("CostumeRarity", "RarityType")
    stats = {}
    for cid, costume in tables.idx("Costume", "CostumeId").items():
        if not tables.is_fieldable(cid):
            continue
        try:
            fn = rarities[costume["RarityType"]]["MaxLevelNumericalFunctionId"]
            level = power.calc_parameter(*tables.nf(fn), 4)
            values = power.costume_base_status(tables, cid, level)
            stats[cid] = {"level": level, "values": [values[k] for k in kinds]}
        except (KeyError, ValueError, TypeError):
            continue
    caps = [max((row["values"][i] for row in stats.values()), default=1) for i in range(len(kinds))]
    return {"rows": stats, "max": caps}


def _slots(base):
    # Keep all three positions. A blank slot is useful in a replacement review.
    outfits = {
        row["user_deck_character_uuid"]: row["costume_id"]
        for row in base.q("""
        SELECT dc.user_deck_character_uuid,c.costume_id FROM user_deck_characters dc
          JOIN user_costumes c USING (user_id, user_costume_uuid) WHERE dc.user_id=?
    """)
    }
    return {
        f"{row['deck_type']}:{row['user_deck_number']}": [outfits.get(row[f"user_deck_character_uuid{i:02d}"]) for i in (1, 2, 3)]
        for row in base.q("SELECT * FROM user_decks WHERE user_id=? AND deck_type IN (1,2,5)")
    }


def _bosses(s):
    from bunker_ui import _table  # noqa: PLC0415 - lazy Pod Programs UI helper import
    from deckbuilder import bighunt  # noqa: PLC0415 - lazy deckbuilder hunt import

    actors = {row["ActorId"]: row["ActorAssetId"] for row in _table("Actor")}
    costumes = s.tables.idx("Costume", "CostumeId")
    links = {}
    for boss in bighunt.bosses(s.tables):
        for number, fight in boss.fights.items():
            actor = costumes.get(fight.costume_id, {}).get("ActorId")
            asset = actors.get(actor, "")
            if re.fullmatch(r"mt[0-9]{6}", asset):
                links[f"{boss.id}:{number}"] = "/viewer/" + asset
    return links


def profile(user: int):
    """Return the Deck Builder profile data for user."""
    from android_deckbuilder import _user, session  # noqa: PLC0415 - deferred until profile request

    s = session(_user(user))
    with s.lock:
        from lunar_base.web.services.memoir_service import SETS  # noqa: PLC0415 - lazy Lunar Base service import

        group_names = {m["group_id"]: group["name"] for group in SETS for m in group["memoirs"]}
        return {
            "roster": _roster(s.tables),
            "sets": group_names,
            "destinations": s.slots(),
            "slots": _slots(s.base),
            "bosses": _bosses(s),
            "owned": [r["costume_id"] for r in s.base.q("SELECT costume_id FROM user_costumes WHERE user_id=?")],
        }


@lru_cache(maxsize=4)
def _coverage(tables, catalog, fingerprint, direction):
    """Counts on a labelled reference sample, independent of user filters."""
    from deckbuilder import generate  # noqa: PLC0415 - lazy deckbuilder engine import
    from deckbuilder.baked import REC  # noqa: PLC0415 - lazy deckbuilder baked-data import

    blob = zlib.decompress((catalog.path / (direction + ".bin.z")).read_bytes())
    strategies, effects = Counter(), Counter()

    # Only these two generator methods are needed. Avoid retaining a live
    # session or its player database connection in the reference cache.
    class Reference:
        def flags(self, cid):
            return generate.costume_flags(cid, tables)

        lineup_effects = generate.Generator.lineup_effects
        strategies = generate.Generator.strategies

    reference = Reference()
    for row in islice(REC.iter_unpack(blob), 1000):
        ids = [catalog.costumes[i] for i in row[:3]]
        elements = [catalog.element(cid) for cid in ids]
        strategies["any"] += 1
        strategies.update(reference.strategies(ids, elements))
        effects.update(reference.lineup_effects(ids))
    return {"strategy": strategies, "must": effects}


def coverage(user: int, direction: str):
    """Return strategy and effect coverage counts for the user's cached build."""
    from android_deckbuilder import _user, session  # noqa: PLC0415 - deferred until coverage request

    if direction not in ("attack", "defense"):
        raise HTTPException(404)
    s = session(_user(user))
    with s.lock:
        data = s.gen._baked  # noqa: SLF001 - shared generator internals
        if not data:
            return {}
        return _coverage(s.tables, data, data.fingerprint, direction)


def insight(user: int, key: str):
    """Return win rates and character roles for a saved result or loadout."""
    from android_deckbuilder import _user, session  # noqa: PLC0415 - deferred until insight request
    from deckbuilder import equip, generate  # noqa: PLC0415 - lazy deckbuilder engine imports
    from deckbuilder.text import shown  # noqa: PLC0415 - lazy deckbuilder text import

    s = session(_user(user))
    with s.lock:
        lo = s.find_loadout(key)
        if lo:
            teams = [deck.lineup for deck in lo.decks]
            rates = {}
        elif key in s.results:
            r, criteria = s.results[key]
            teams = [r.lineup]
            rates = {
                kind: round(100 * (r.win_rate if kind == criteria.deck_for else s.gen.rate(r.deck, criteria._replace(deck_for=kind))), 2)
                for kind in ("attack", "defense")
            }
        else:
            return {}
        roles = {}
        for lineup in teams:
            for cid in lineup:
                flags = s.gen.flags(cid)
                roles[cid] = {
                    "role": equip.role(cid, s.experts),
                    "effects": [shown(generate.EFFECT_LABEL[e]) for e in generate.EFFECTS if e in flags],
                }
        return {"rates": rates, "roles": roles}


def preview(request: Request, user: int):
    """Use exactly the same filters as Results, without registering a write key."""
    import android_deckbuilder as decks  # noqa: PLC0415 - deferred until preview request

    q = dict(request.query_params)
    s = decks.session(decks._user(user))  # noqa: SLF001 - shared session internals
    with s.lock:
        try:
            if q.get("deck_for") == "subjugation":
                rows = s.subjugation(int(q.get("boss") or 1), int(q.get("difficulty") or 5), decks.criteria_from(None, q))
                return {"total": len(rows), "first": decks.loadout_card(s, rows[0]) if rows else None}
            criteria = decks.criteria_from(s, q)
            s._staged(criteria)  # noqa: SLF001 - shared session internals
            page = s.gen.page(criteria, 0, 1)
            return {"total": page.total, "first": decks.card(s, page.items[0]) if page.items else None, "relax": page.relax}
        except decks.StageNotReady:
            # Only an explicit application of the filters should start preparation.
            return {"prepare": True}


def install(app):
    """Register the visual Deck Builder routes on app."""
    app.add_api_route("/decks/visual/coverage", coverage, methods=["GET"])
    app.add_api_route("/decks/visual/chart/{direction}", chart, methods=["GET"])
    app.add_api_route("/decks/visual/profile", profile, methods=["GET"])
    app.add_api_route("/decks/visual/insight", insight, methods=["GET"])
    app.add_api_route("/decks/visual/preview", preview, methods=["GET"])
