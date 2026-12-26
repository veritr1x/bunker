"""A Subjugation (Big Hunt) wave as the game plays it on Auto.

The rules come from the game client (decoded from libil2cpp and the battle assets) and from three fights recorded hit
by hit in the PC player against the Fiery Cursed God, quest 4 (the recorded hits add up to the result screen's total
to within 6,000). With each save's own levels, over 40 seeds:

  the test fixture's decks (water, fire, water)   game 200.4M            here 211M (waves 96 / 43 / 71; game 110 / 29 / 61)
  three light decks                               game 85.2M and 84.6M   here 55M median, 67M mean (46M to 85M)

The light decks knock the boss down in one or two waves of a fight, and which ones changes from fight to fight, in
the game as here: their totals spread widely.

- Damage: the client's formula (rules.dmg_game: base damage, the 1,500,000 cap per hit). Against the boss the PvE
  element table applies (x1.5 advantage, x0.75 disadvantage; the Arena's is x1.2 / x0.8), and the boss takes x0.5
  from every element but its weakness (each boss's battle groups attach an "except element X" resist ability);
  recorded: that -0.5 joins the sum of the element bonuses of statuses (0.5 alone, 1.0 beside a +50% status).
  While the boss is knocked down a hit is multiplied by the threshold's DamageRatio after the cap, at most
  45,000,000 (CalculatorActorStatusBigHunt.CalculateDamageValue), and the skill combo counts as 0.
- Knock-down: skill hits (not normal attacks) fill the gauge, each by its own damage (bighunt.Phase.gauge; recorded:
  4% of a small hit). One knock-down per wave; a wave without one hands its gauge to the next wave. A knock-down
  lasts its threshold's frames, the boss does nothing meanwhile, and the wave's clock stops.
- A wave: the phase's NormalPhaseFrameCount at 30 frames per second (3,600 = 2:00 on the game's clock). It does not
  end inside a knock-down.
- Weapon skill cooldowns gain 1 per frame and are as long as the data says; they stand still while a skill of the
  party plays (weapon, character or companion skill), and run during normal attacks and the boss's skills (recorded).
- Auto is one switch in the game (TurnBattlePreference.IsAutoEnabled). With it on the party casts weapon skills,
  character skills and companion skills (recorded); with it off, none.
- The flow (FLOW "game", recorded): one action at a time. A skill that is ready goes before any normal attack, the
  one that has been ready longest first, the boss's included; with no skill ready, normal attacks in rounds, every
  unit by agility x random 950-1050 permil. A companion's skill hits with its owner's attack.
- The boss: it asks for one or two skills at a time, rests after them, and asks again (BOSS_CHAINS, BOSS_FIRST,
  BOSS_REST, BOSS_TIME: read off the two recorded fights of one boss, the same for every boss here). Which fighter
  it hits changed from one recorded fight to the next: drawn at random here. Nothing while knocked down.
- FLOW "rounds" is the flow fitted on videos before a fight was recorded (BOSS_TURN_S, ANIM_SCALE, skill AI 909's
  counters); it is kept for comparison.

The older emulator fights of the tests (the fixture's decks at D5: 59.4M and 56.9M, knocked down 105 s into wave 1)
come out at 80M and 85 s. The same decks recorded hit by hit: quest 4 gave 200.4M (201M here, the save's own levels),
D5 gave 93.9M (87M here). Not settled: the boss's skill lists are read off this one boss.

Companions (COMP_TURNS, recorded in five fights): the party's companions cast one at a time. The one ready first
opens (the middle fighter's when all are), then they take turns middle, left, right, and every companion's cooldown
starts again when one casts. Before this rule all three cast back to back, which filled character skills too fast.

The quest's bonus costumes (with_bonus): every boss's quests name about twenty costumes of the element it is weak to,
which fight with 25% to 50% more attack (by limit breaks) and their weapon skills 10% sooner. With it the recorded
attack and cooldowns of all nine fighters of the quest 4 fight are the game's (attack within 0.2%).
"""

from __future__ import annotations

import contextlib
import random
import threading

from deckbuilder import power
from deckbuilder.sim import battle, rules

P = rules.P
HIT_CAP_DOWN = 45_000_000
GAUGE_SKILL_SHARE = 1.0  # no limit for one skill: a recorded five-hit skill filled 26% (a guide said 20% at most)
PVE_ADV, PVE_DISADV = 1.5, 0.75  # AttributeDamageCoefficientGroup 1 (player) and 2 (NPC), BattleSchemeType 1
BOSS_RESIST = 0.5  # the boss's "except its weakness" receive correction (CorrectionValuePermil 500)

# The game's pace. The client's rules (decoded) with one measured number: how long the boss's turn holds the chain.
SUBJUGATION = {
    "CD_RATE": 1.0,  # cooldown units per 30-fps frame (data: +1 per battle frame; the clock is 30 fps)
    "BLIGHTED": 0.0,  # the Arena assumes every unit starts with Blighted Flowers' head start
    "ANIM_SCALE": 3.5,  # action animations, x the Arena-calibrated frames (measured: fitted with BOSS_TURN_S on recorded fights)
    "BOSS_TURN_S": 12.0,  # seconds the boss's turn holds the chain (measured: fitted on recorded fights)
    "OPEN_S": 3.0,  # wave intro before the first action
    "CHARACTER_SKILLS": True,  # Auto casts character skills (recorded)
    "COMPANION_SKILLS": True,  # and companion skills (recorded)
    # FLOW "game" (the default), as a recorded fight goes: one action at a time; a skill that is ready goes before any
    # normal attack, the one ready first going first; normal attacks in rounds by agility. "rounds": the flow fitted on
    # videos before a fight was recorded (BOSS_TURN_S, ANIM_SCALE).
    "FLOW": "game",
    "LIFE_RATE": 1.0,  # a frame here is one of the game's updates, which is what buff and status lifetimes count
    "HASTE": 1.0,  # weapon skill cooldowns as the data gives them (recorded)
    "SKILL_HOLD": True,  # the party's weapon skill cooldowns stand still while one of its skills plays (recorded)
    # recorded in five fights: the party's companions cast one at a time, in turns in this order, starting with the one
    # that is ready first, and every companion's cooldown starts again when one casts. () = each on its own cooldown.
    "COMP_TURNS": ["M", "L", "R"],
    "GAME_SCALE": 2.0,  # the Arena's action lengths (GAME_*) are in its frames of two updates
    "BOSS_FIRST": {"1": 350, "2": 350, "3": 100},  # by wave: frames before the boss asks for its first skill (recorded 331 to 403; 102)
    "BOSS_PAIR": 150,  # frames between the two skills the boss asks for together (recorded 8 to 228)
    "BOSS_REST": 120,  # frames after its skills end before it asks for the next (recorded 87 to 155)
}
# FLOW "game", recorded on the Fiery Cursed God (the five bosses share skill AI 909 and these slots):
BOSS_TIME = {0: 527, 1: 202, 2: 395, 3: 527, 4: 395}  # frames a boss skill takes, by slot
BOSS_NA_TIME = 150  # and its normal attack
# the skills the boss asks for, by wave: the lists in turn, the last two alternating
BOSS_CHAINS = {1: ((4,), (0, 4)), 2: ((4,), (2, 4)), 3: ((3, 4), (4, 1), (4,), (4,))}
# The boss's skills by slot (weapon 9030511, skill_ai_0909): cast frames; slots 3 and 4 have no cooldown in the data.
BOSS_CAST = {0: 150, 1: 150, 2: 1800, 3: 0, 4: 90}
BOSS_NO_COOLDOWN = (2, 3)

_lock = threading.Lock()


@contextlib.contextmanager
def _params(over):
    """The simulator's parameters as Subjugation needs them, for the duration of one wave (P is shared with the Arena)."""
    with _lock:
        game = ("GAME_NA_BASE", "GAME_NA_HIT", "GAME_WS", "GAME_CS", "GAME_COMP")
        keep = {k: P[k] for k in ("CD_RATE", "BLIGHTED", "ANIM_CS", "ANIM_WS", "ANIM_NA", "ANIM_COMP", "LIFE_RATE", "HASTE_MULT", *game)}
        P["CD_RATE"], P["BLIGHTED"] = over["CD_RATE"], over["BLIGHTED"]
        if over["FLOW"] == "game":
            P["LIFE_RATE"], P["HASTE_MULT"] = over["LIFE_RATE"], over["HASTE"]
            for k in game:
                P[k] = keep[k] * over["GAME_SCALE"]
        for k in ("ANIM_CS", "ANIM_WS", "ANIM_NA", "ANIM_COMP"):
            P[k] = keep[k] * over["ANIM_SCALE"]
        try:
            yield
        finally:
            P.update(keep)


def pve_coefficient(att_elem, tgt_elem) -> float:
    """The PvE element coefficient (the Arena table says which pairs are advantages)."""
    a = rules.ADV.get((att_elem, tgt_elem), 1.0)
    return PVE_ADV if a > 1 else PVE_DISADV if a < 1 else 1.0


def kind_ends_chain(best) -> bool:
    """The action just played was the boss's skill (FLOW "game")."""
    return best is not None and best[2] == "boss"


def weakness(boss_elem) -> str | None:
    """The element the boss does not resist: the one with the advantage over it."""
    return next((a for (a, d), v in rules.ADV.items() if d == boss_elem and v > 1), None)


_ENTERED: dict = {}  # (a fighter's passives, the bonus abilities, its element) -> (the passives, the passives with the bonus)


def with_bonus(party, boss):
    """The party as it enters this boss's quest: its bonus costumes with more attack and the bonus abilities.

    boss: the boss unit template; its "bonus" names the costumes (bighunt.boss_unit). A fighter needs its "lb" and
    "atk_bases" (units.with_stats). The party itself when no fighter of it is a bonus costume.
    """
    from deckbuilder.sim import units  # noqa: PLC0415 - sim modules are reloaded by use(tables)

    table = boss.get("bonus")
    if not table:
        return party
    out, changed = {}, False
    for slot, u in party.items():
        out[slot] = u
        rows = table.get(u.get("cid")) if u.get("atk_bases") is not None else None
        row = next((r for r in reversed(rows or ()) if r[0] <= u["lb"]), None)
        if row is None:
            continue
        _, permil, abilities = row
        key = (id(u["passives"]), abilities, u["elem"])
        kept = _ENTERED.get(key)
        if kept is None or kept[0] is not u["passives"]:
            if len(_ENTERED) >= 4096:
                _ENTERED.clear()
            kept = _ENTERED[key] = (u["passives"], u["passives"] + units.passive_ops(list(abilities), u["elem"])[0])
        atk = u["atk"] + float(sum(power.permil(b, permil) for b in u["atk_bases"]))
        out[slot] = dict(u, atk=atk, passives=kept[1])
        if u.get("comp") is not None:
            out[slot]["comp"] = dict(u["comp"], atk=atk)
        changed = True
    return out if changed else party


class SubjugationBattle(battle.Battle):
    def __init__(self, party, boss, phase, rng=None, gauge=0.0, params=None):
        """Initialize one Subjugation battle wave.

        party: dict slot -> unit template, as built (the quest's bonus is added here); boss: the boss unit template (bighunt.boss_unit); phase: bighunt.Phase; gauge:
        knock-down gauge carried over from the previous wave.
        """
        self.par = dict(SUBJUGATION, **(params or {}))
        with _params(self.par):
            super().__init__(with_bonus(party, boss), {"M": boss}, rng or random.Random(0), True)  # noqa: S311 - simulation RNG
        self.boss = self.sides["D"][0]
        self.phase = phase
        self.normal = phase.frames * P["FPS"] / 30  # the wave's clock in simulator frames
        self.kd_th = next((x for x in phase.thresholds if x.down), None)
        self.gauge_value = float(gauge)
        self.skill_gauge = 0.0
        self.down_until = -1.0
        self.ratio = 1.0
        self.knockdowns = 0
        self.kd_frames = 0.0
        self.kd_at = None
        self.dealt = 0.0
        self.per = {}
        self.queue = []  # requested party skills: (unit, slot)
        b = self.boss
        b.gmult = 1e9
        b.w = [0.0 if i in BOSS_NO_COOLDOWN else ws["cd"] * b.wmult for i, ws in enumerate(b.t["wskills"])]
        self.ai_init = False
        self.ctr = {"s1": 0, "s2": 0, "s4": 0, "l3": 0, "l4": 0}
        self.cast = None
        self.boss_casts = []
        # FLOW "game": the skills the boss has asked for [(since, slot)], which list comes next and when it asks
        self.asked = []
        self.chain = 0
        self.comp_last = None  # the slot whose companion cast last (COMP_TURNS)
        self.ask_at = float(self.par["BOSS_FIRST"].get(str(phase.order), 350)) + self.par["OPEN_S"] * P["FPS"]

    # ---------------------------------------------------------------- state
    def down(self):
        return self.t < self.down_until

    def clock(self):
        """Seconds of the wave's clock used (it stops during a knock-down)."""
        return (self.t - self.kd_frames) / P["FPS"]

    def bad(self, e):
        """The boss hits e at a disadvantage."""
        return rules.ADV.get((self.boss.elem, e.elem), 1.0) < 1

    def taken_mult(self, tgt):
        return 1.0  # the knock-down ratio applies after the cap (on_hit)

    # ---------------------------------------------------------------- damage
    def hit(self, u, tgt, power, hits_in_skill, normal=False, pierce=False, comp_atk=None, idx=1):
        k = pve_coefficient(u.elem, tgt.elem) / rules.ADV.get((u.elem, tgt.elem), 1.0)
        # recorded: the resist joins the sum of the statuses' element bonuses (0.5 alone, 1.0 beside a +50% status)
        self.taken_add = BOSS_RESIST - 1 if tgt is self.boss and u.elem != weakness(self.boss.elem) else 0.0
        if self.down():
            self._combo_target = False  # no skill combo while the boss is down
        return super().hit(u, tgt, power * k, hits_in_skill, normal, pierce, comp_atk, idx)

    def run_ops(self, u, ops, hits_in_skill, comp_atk=None):
        self.skill_gauge = 0.0
        return super().run_ops(u, ops, hits_in_skill, comp_atk)

    def on_hit(self, u, tgt, dmg, hits_in_skill, normal):
        if tgt is not self.boss:
            return
        dealt = min(dmg * (self.ratio if self.down() else 1.0), HIT_CAP_DOWN)
        self.dealt += dealt
        rec = self.per.setdefault(u.t["name"], [0.0, 0])
        rec[0] += dealt
        rec[1] += 1
        if normal or self.down() or self.kd_th is None or self.knockdowns:
            return
        cap = GAUGE_SKILL_SHARE * self.kd_th.at
        add = min(self.phase.gauge(hits_in_skill, dmg), max(0.0, cap - self.skill_gauge))
        self.skill_gauge += add
        self.gauge_value = min(self.gauge_value + add, self.kd_th.at)
        if self.gauge_value >= self.kd_th.at:
            self.knockdowns = 1
            self.ratio = self.kd_th.ratio
            self.kd_at = round(self.clock(), 1)
            self.down_until = self.t + self.kd_th.frames * P["FPS"] / 30
            self.cast = None  # the boss's cast does not survive the knock-down
            self.asked = []
            self.ask_at = self.down_until + self.par["BOSS_REST"]

    # ---------------------------------------------------------------- time
    def advance(self, frames, acting=False):
        """Frames pass (cooldowns run throughout: the client never pauses them in a battle)."""
        if self.down():
            self.kd_frames += min(frames, self.down_until - self.t)
        self.tick(frames)
        if self.cast is not None and not self.down():
            self.cast[1] -= frames

    def over(self):
        if not any(u.alive for u in self.sides["A"]):
            return True
        return (self.t - self.kd_frames) >= self.normal and not self.down()

    # ---------------------------------------------------------------- AIs
    def party_ai(self):
        """Skill AI 1 for every living party unit not already waiting: one ready weapon skill, drawn at random."""
        waiting = {id(u) for u, _ in self.queue}
        for u in self.sides["A"]:
            if not u.alive or id(u) in waiting:
                continue
            ready = [i for i, x in enumerate(u.w) if x <= 0]
            if ready:
                self.queue.append((u, ready[0] if len(ready) == 1 else self.rng.choice(ready)))
            elif self.par["CHARACTER_SKILLS"] and u.gauge >= u.t["cs"]["gauge"] * u.gmult:
                self.queue.append((u, "cs"))

    def boss_ai(self):
        """Skill AI 909: at most one skill, by priority; counters count AI runs."""
        b = self.boss
        if not b.alive or self.cast is not None:
            return
        if not self.ai_init:
            self.ai_init = True
            return
        if self.down():
            return
        c = self.ctr
        c["s1"] += 1
        c["s2"] += 1
        c["s4"] += 1
        wave = self.phase.order
        ready = lambda i: b.w[i] <= 0
        pick = None
        if ready(4) and any(not self.bad(e) for e in self.enemies(b)):
            pick = 4
        elif wave == 2 and c["l3"] == 0 and ready(2):
            pick = 2
            c["l3"] += 1
        elif wave == 3 and c["l4"] == 0 and c["s4"] >= 20 and self.knockdowns == 0 and ready(3):
            pick = 3
            c["l4"] = 1
        elif c["s1"] >= 12 and ready(0):
            pick = 0
            c["s1"] = 0
        elif c["s2"] >= 18 and ready(1):
            pick = 1
            c["s2"] = 0
        if pick is not None:
            self.cast = [pick, BOSS_CAST[pick]]

    def pick(self, u, sc="alive_single_enemy_01"):
        if u is self.boss and self.par["FLOW"] == "game":
            # recorded: the same boss hits different fighters of the same party from one fight to the next
            es = self.enemies(u)
            prov = [e for e in es if self.has(e, "provoke")]
            if prov:
                return prov[0]
            if "not_bad" in sc:
                es = [e for e in es if not self.bad(e)] or es
            if len(es) > 1:
                self.chance_draws += 1
            return es[self.rng.randrange(len(es))] if len(es) > 1 else es[0]
        if u is self.boss and "not_bad" in sc:
            es = [e for e in self.enemies(u) if not self.bad(e)]
            if es:
                return min(es, key=lambda e: e.hp / e.maxhp)
        return super().pick(u, sc)

    def enemies(self, u):
        if u is self.boss and self.down():
            return []
        return super().enemies(u)

    # ---------------------------------------------------------------- actions
    def finished(self, by_boss=False):
        """An action ended (anyone's): the AIs run."""
        self.boss_ai()
        self.party_ai()

    def party_skill(self, u, i):
        ws = u.t["wskills"][i]
        u.w[i] = ws["cd"] * u.wmult
        self.run_ops(u, ws["ops"], ws["hits"])
        if u.first_act is None:
            u.first_act = self.t
        self.advance(P["ANIM_WS"], acting=True)
        self.finished()

    def character_skill(self, u):
        if u.gauge < u.t["cs"]["gauge"] * u.gmult:
            return
        u.gauge = 0
        self.run_ops(u, u.t["cs"]["ops"], u.t["cs"]["hits"])
        self.advance(P["ANIM_CS"], acting=True)
        self.finished()

    def normal_attack(self, u):
        if not self.enemies(u):
            return
        pw, hits = u.t["na"]
        tgt = self.pick(u)
        n = max(1, round(hits))
        for k in range(n):
            self.hit(u, tgt, pw / n, n, normal=True, idx=k + 1)
        self.combo.on_action(u.side, True, normal=True)
        self.advance(P["ANIM_NA"], acting=True)
        self.finished()

    def boss_skill(self):
        i = self.cast[0]
        self.cast = None
        b = self.boss
        ws = b.t["wskills"][i]
        if i not in BOSS_NO_COOLDOWN:
            b.w[i] = ws["cd"] * b.wmult
        self.boss_casts.append((round(self.clock()), i + 1))
        self.run_ops(b, ws["ops"], ws["hits"])
        self.advance(P["ANIM_WS"], acting=True)
        self.finished(by_boss=True)

    def next_round(self):
        """Every living unit, the boss included, by agility x random 950-1050 permil, fastest first."""
        units = [u for s in ("A", "D") for u in self.sides[s] if u.alive]
        keyed = [((u.t["agi"] + u.agi_bonus) * self.rng.randint(950, 1050), i, u) for i, u in enumerate(units)]
        return [u for _, _, u in sorted(keyed, key=lambda x: (-x[0], x[1]))]

    def boss_asks(self):
        """FLOW "game": the boss asks for its next skills once it has rested."""
        if self.asked or self.ask_at is None or self.t < self.ask_at or self.down() or not self.boss.alive:
            return
        chains = BOSS_CHAINS.get(self.phase.order, ((4,),))
        i = self.chain if self.chain < len(chains) else len(chains) - 2 + (self.chain - len(chains)) % 2
        self.chain += 1
        self.asked = [(self.ask_at + k * self.par["BOSS_PAIR"], slot) for k, slot in enumerate(chains[i])]
        self.ask_at = None

    def companion_turn(self):
        """The fighter whose companion casts next (COMP_TURNS), or None: every ready one may (no turns)."""
        turns = self.par["COMP_TURNS"]
        have = [u for u in self.sides["A"] if u.alive and u.comp is not None]
        if not turns:
            return None
        if self.comp_last is None:  # the one ready first opens
            return min(have, key=lambda u: (u.comp, turns.index(u.slot)), default=None)
        at = turns.index(self.comp_last)
        return min(have, key=lambda u: (turns.index(u.slot) - at - 1) % len(turns), default=None)

    def run_game(self):
        """A wave as a recorded fight goes (FLOW "game")."""
        so = {s: i for i, s in enumerate(P["GAME_SLOT_ORDER"])}
        self.advance(self.par["OPEN_S"] * P["FPS"])
        order = []
        boss = self.boss
        while not self.over():
            self.boss_asks()
            best = None
            if self.asked and self.asked[0][0] <= self.t and not self.down():
                best = ((self.asked[0][0], 0, 0, 0), boss, "boss", self.asked[0][1])
            for u in self.sides["A"]:
                if not u.alive or self.has(u, "stun"):
                    continue
                if self.par["CHARACTER_SKILLS"] and u.gauge >= u.t["cs"]["gauge"] * u.gmult:
                    if u.cs_ready is None:
                        u.cs_ready = self.t
                    key = (u.cs_ready, 1, so[u.slot], 1)
                    if best is None or key < best[0]:
                        best = (key, u, "cs", None)
                else:
                    u.cs_ready = None
                for i, x in enumerate(u.w):
                    if x <= 0:
                        key = (self.t + x / P["CD_RATE"], 1, so[u.slot], 2 + i)
                        if best is None or key < best[0]:
                            best = (key, u, "ws", i)
                if self.par["COMPANION_SKILLS"] and u.comp is not None and u.comp <= 0 and self.companion_turn() in (u, None):
                    key = (self.t + u.comp / P["CD_RATE"], 1, so[u.slot], 0)
                    if best is None or key < best[0]:
                        best = (key, u, "comp", None)
            if best is not None:
                _, u, kind, i = best
                if kind == "boss":
                    self.asked.pop(0)
                    ws = boss.t["wskills"][i]
                    self.boss_casts.append((round(self.clock()), i + 1))
                    self.run_ops(boss, ws["ops"], ws["hits"])
                    dur = BOSS_TIME[i]
                elif kind == "cs":
                    u.gauge = 0
                    u.cs_ready = None
                    self.run_ops(u, u.t["cs"]["ops"], u.t["cs"]["hits"])
                    dur = P["GAME_CS"]
                elif kind == "ws":
                    ws = u.t["wskills"][i]
                    u.w[i] = ws["cd"] * u.wmult
                    self.run_ops(u, ws["ops"], ws["hits"])
                    u.gauge += P["GAUGE_WS"]
                    dur = P["GAME_WS"]
                else:
                    self.run_ops(u, u.t["comp"]["ops"], 1, comp_atk=u.t["comp"]["atk"])
                    u.gauge += P["GAUGE_COMP"]
                    u.comp = u.t["comp"]["cd"]
                    if self.par["COMP_TURNS"]:
                        self.comp_last = u.slot
                        for v in self.sides["A"]:
                            if v.comp is not None:
                                v.comp = v.t["comp"]["cd"]
                    dur = P["GAME_COMP"]
            else:
                if not order:
                    order = self.next_round()
                u = order.pop(0)
                if not u.alive or (u is boss and self.down()):
                    continue
                stunned = self.has(u, "stun")
                self.count_turn(u)
                if stunned or not self.enemies(u):
                    self.advance(P["STEP"])
                    continue
                pw, hits = u.t["na"]
                tgt = self.pick(u)
                n = max(1, round(hits))
                for k in range(n):
                    self.hit(u, tgt, pw / n, n, normal=True, idx=k + 1)
                self.combo.on_action(u.side, True, normal=True)
                u.gauge += P["GAUGE_NA"].get(min(5, n), 50)
                dur = BOSS_NA_TIME if u is boss else P["GAME_NA_BASE"] + P["GAME_NA_HIT"] * min(5, n)
            if u.first_act is None:
                u.first_act = self.t
            # recorded: the party's weapon skill cooldowns stand still while one of its skills plays
            self.ws_hold = "A" if self.par["SKILL_HOLD"] and best is not None and best[2] != "boss" else None
            self.advance(dur)
            self.ws_hold = None
            if kind_ends_chain(best) and not self.asked and not self.down():
                self.ask_at = self.t + self.par["BOSS_REST"]

    def run(self):
        with _params(self.par):
            self.logging = getattr(self, "logging", True)
            if self.par["FLOW"] == "game":
                self.run_game()
                return
            self.advance(self.par["OPEN_S"] * P["FPS"])
            order, held_until = [], -1.0
            while not self.over():
                if self.cast is not None and self.cast[1] <= 0 and not self.down():
                    self.boss_skill()  # a cast goes off as an interrupt, even mid-turn
                elif self.t < held_until and not self.down():
                    self.advance(P["STEP"])  # the boss's turn holds the chain
                else:
                    if len(order) < 2:
                        order += self.next_round()
                    u = order.pop(0)
                    if not u.alive:
                        continue
                    if u is self.boss:
                        if not self.down():
                            held_until = self.t + self.par["BOSS_TURN_S"] * P["FPS"]
                            self.finished(by_boss=True)
                        continue
                    req = next((r for r in self.queue if r[0] is u), None)
                    if req is not None:
                        self.queue.remove(req)
                        if req[1] == "cs":
                            self.character_skill(u)
                        elif u.w[req[1]] <= 0:
                            self.party_skill(u, req[1])
                        else:
                            self.normal_attack(u)
                    else:
                        self.normal_attack(u)

    def result(self):
        return {
            "damage": round(self.dealt),
            "knockdowns": self.knockdowns,
            "kd_at": self.kd_at,
            "gauge": 0.0 if self.knockdowns else self.gauge_value,
            "t": round(self.clock(), 1),
            "standing": sum(u.alive for u in self.sides["A"]),
            "per": {k: (round(v[0]), v[1]) for k, v in self.per.items()},
            "boss_casts": self.boss_casts,
        }


def wave(party, boss, phase, gauge=0.0, seed=0, params=None):
    """One wave: the result (damage, knock-downs, the gauge it hands on, ...)."""
    b = SubjugationBattle(party, boss, phase, random.Random(seed), gauge, params)  # noqa: S311 - simulation RNG
    b.logging = False
    b.run()
    return b.result()
