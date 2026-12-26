"""Battle units built from a deck's real pieces.

Ported from the research prototype's sim_units.py: skills and passives compiled into simple ops. Stats come from
deckbuilder.power.character_stats, so they are the game's.
"""

# ruff: noqa: F403, F405 - shared simulator tables/decoders are star-imported by design
import collections
import functools
import re

from deckbuilder import power
from deckbuilder.opponent import ArenaDeck
from deckbuilder.sim.rules import ELEMN
from deckbuilder.sim.status import *  # tables + status decoders

COSTUME = idx("Costume", "CostumeId")
CASG = grp("CostumeActiveSkillGroup", "CostumeActiveSkillGroupId")
CABG = grp("CostumeAbilityGroup", "CostumeAbilityGroupId")
CALG = grp("CostumeAbilityLevelGroup", "CostumeAbilityLevelGroupId")
CAW = idx("CostumeAwaken", "CostumeId")
CAWE = grp("CostumeAwakenEffectGroup", "CostumeAwakenEffectGroupId")
CAWA = idx("CostumeAwakenAbility", "CostumeAwakenAbilityId")
CBASE = idx("CostumeBaseStatus", "CostumeBaseStatusId")
WEAPON = idx("Weapon", "WeaponId")
WSG = grp("WeaponSkillGroup", "WeaponSkillGroupId")
WAG = grp("WeaponAbilityGroup", "WeaponAbilityGroupId")
COMP = idx("Companion", "CompanionId")
COMP_ABG = grp("CompanionAbilityGroup", "CompanionAbilityGroupId")
DEFSKILL = grp("CostumeDefaultSkillGroup", "CostumeDefaultSkillGroupId")
DEFLOT = grp("CostumeDefaultSkillLotteryGroup", "CostumeDefaultSkillLotteryGroupId")
DMA_ALW = idx("SkillDamageMultiplyDetailAlways", "SkillDamageMultiplyDetailId")
ATTACK_TYPES = {"Attack", "AttackIgnoreVitality", "AttackVitality", "AttackClampHp", "AttackMainWeaponAttribute", "AttackFixedDamage"}


def abn_params(abn_id):
    """Executable parameters of one status."""
    a = ABN.get(abn_id)
    if not a:
        return None
    p = {"type": a["SkillAbnormalTypeId"], "ben": a["AbnormalPolarityType"] == 1}
    for g in ABN_BG.get(a["SkillAbnormalBehaviourGroupId"], []):
        b = ABN_B.get(g["SkillAbnormalBehaviourId"])
        if not b:
            continue
        t, aid = b["AbnormalBehaviourActionType"], b["SkillAbnormalBehaviourActionId"]
        if t == 2:
            p["stun"] = True
        elif t == 3 and aid in ABN_ADC:
            x = ABN_ADC[aid]
            p.setdefault("attr", []).append(
                (x["AttributeType"], "dealt" if x["CorrectionTargetDamageType"] == 1 else "taken", x["CorrectionValuePermil"] / 1000)
            )
        elif t == 4 and aid in ABN_REC:
            p["regen"] = ABN_REC[aid]["Value"] / 1000
        elif t == 5 and aid in ABN_HITDOWN:
            p["hit_mult"] = ABN_HITDOWN[aid]["Value"] / 1000
        elif t == 7 and aid in ABN_DM:
            dm = ABN_DM[aid]
            did = dm["DamageMultiplyAbnormalDetailId"]
            if did in ABN_DM_ALW:
                v = ABN_DM_ALW[did]["DamageMultiplyCoefficientValuePermil"] / 1000
                if dm["DamageMultiplyTargetType"] == 1:
                    p["taken_mult"] = v
                else:
                    p["dealt_add"] = v if v < 1 else v - 1
            elif did in ABN_DM_HIT:
                rows = HITVAL.get(ABN_DM_HIT[did]["SkillDamageMultiplyHitIndexValueGroupId"], [])
                if rows:
                    p["chain"] = (
                        min(r["TotalHitCountConditionLower"] for r in rows),
                        max(r["DamageMultiplyCoefficientValuePermil"] for r in rows) / 1000,
                    )
        elif t == 8 and aid in ABN_RES:
            r = ABN_RES[aid]
            p.setdefault("resist", []).append(
                (r["AbnormalResistancePolarityType"], r["AbnormalResistanceSkillAbnormalTypeId"], r["BlockProbabilityPermil"] / 1000)
            )
        elif t == 11:
            p["provoke"] = True
        elif t == 12:
            p["dauntless"] = True
        elif t == 13:
            p["defiance"] = True
    lt = ABN_LT.get(a["SkillAbnormalLifetimeId"])
    life = ("frames", 1800)
    if lt:
        for g in ABN_LTG.get(lt["SkillAbnormalLifetimeBehaviourGroupId"], []):
            m, lid = g["AbnormalLifetimeMethodType"], g["SkillAbnormalLifetimeBehaviourId"]
            v = LT_TAB.get(m, {}).get(lid)
            if v is None:
                continue
            life = {1: ("frames", v), 2: ("turns", v), 4: ("ticks", v), 5: ("hits", v)}[m]
    p["life"] = life
    return p


def compile_skill(d, owner_elem, passive=False):
    """List of ops. For passive skills only battle-start / always behaviours are kept."""
    ops = []
    if not d:
        return ops
    mult = 1.0
    for g in SBG.get(d["SkillBehaviourGroupId"], []):
        b = SB.get(g["SkillBehaviourId"])
        if not b:
            continue
        mid = b["SkillBehaviourActivationMethodId"]
        if mid in AFFINITY_METHOD:
            if AFFINITY_METHOD[mid] != owner_elem:
                continue
            start = False
        else:
            am = ACTMETH.get(mid)
            mt = am["ActivationMethodType"] if am else 1
            if passive and mt not in (6, 3):
                continue
            if not passive and mt != 1:
                continue  # conditional in-skill multipliers etc. are skipped
            start = mt == 6
        bt = BTYPE.get(b["SkillBehaviourType"], str(b["SkillBehaviourType"]))
        aid = b["SkillBehaviourActionId"]
        scope = SCOPE.get(b["SkillTargetScopeAssetCalculatorId"], "self_01")
        nh = max(1, g["SkillHitEndIndex"] - g["SkillHitStartIndex"] + 1)
        prob = b["HitRatioPermil"] / 1000
        if bt in ATTACK_TYPES:
            a = ACT.get(bt, {}).get(aid, {})
            em = (
                a.get("MagnificationRate", 1000) / 1000
                if bt == "AttackMainWeaponAttribute" and ELEM.get(a.get("AttributeType")) == owner_elem
                else 1.0
            )
            ops.append(
                {
                    "op": "dmg",
                    "scope": scope,
                    "power": a.get("SkillPower", 0) / 1000 * em,
                    "hits": nh,
                    "h0": g["SkillHitStartIndex"],
                    "pierce": bt == "AttackIgnoreVitality",
                }
            )
        elif bt == "Buff":
            s = BUFF.get(ACT["Buff"].get(aid, {}).get("SkillBuffId"))
            if s:
                ops.append(
                    {
                        "op": "buff",
                        "scope": scope,
                        "key": s["BuffKey"],
                        "value": (s["Power"] if s["BuffType"] == 1 else -s["Power"]) / 1000,
                        "frames": s["CooltimeFrameCount"],
                        "prob": prob,
                    }
                )
        elif bt == "Abnormal":
            x = ACT["Abnormal"].get(aid)
            p = abn_params(x["SkillBehaviourAbnormalId"]) if x else None
            if p:
                ops.append({"op": "status", "scope": scope, "st": p, "prob": prob})
        elif bt == "Recovery":
            x = ACT["Recovery"].get(aid, {})
            ops.append(
                {
                    "op": "revive" if scope.startswith("dead") else "heal",
                    "scope": scope,
                    "ratio": x.get("HpRatioRecoveryPointPermil", 0) / 1000,
                }
            )
        elif bt in ("AdvanceActiveSkillCooltime", "AdvanceActiveSkillCooltimeImmediate"):
            x = (ADV if bt == "AdvanceActiveSkillCooltime" else ADVI).get(aid, {})
            ops.append(
                {
                    "op": "advance",
                    "scope": scope,
                    "which": "cs" if x.get("ActiveSkillType") == 3 else "weapon",
                    "frac": x.get("AdvanceValue", 0) / 1000,
                    "start": start,
                }
            )
        elif bt == "ShortenActiveSkillCooltime":
            x = SHORT.get(aid, {})
            ops.append(
                {
                    "op": "cdmult",
                    "scope": scope,
                    "which": "cs" if x.get("ActiveSkillType") == 3 else "weapon",
                    "mult": x.get("ShortenValuePermil", 1000) / 1000,
                }
            )
        elif bt == "RemoveAbnormal":
            r = REMOVE_ABN.get(aid, {})
            ops.append(
                {
                    "op": "cleanse" if r.get("TargetPolarityType") == 2 else "purge",
                    "scope": scope,
                    "kinds": r.get("RemoveKindCountUpper", 0) or 9,
                }
            )
        elif bt == "RemoveBuff":
            r = REMOVE_BUFF.get(aid, {})
            ops.append({"op": "removebuff", "scope": scope, "n": r.get("RemoveCount", 1), "positive": r.get("BuffType") == 1})
        elif bt == "HpRatioDamage":
            pw = ACT["HpRatioDamage"].get(aid, {}).get("DamageRatioPermil", aid * 10) / 10
            ops.append({"op": "hpcost", "ratio": min(pw, 100) / 100})
        elif bt == "DamageMultiply":
            dm = ACT["DamageMultiply"].get(aid, {}).get("SkillDamageMultiplyDetailId")
            if dm in DMA_ALW:
                mult *= DMA_ALW[dm]["DamageMultiplyCoefficientValuePermil"] / 1000
    for o in ops:
        if o["op"] == "dmg":
            o["power"] *= mult
    return ops


def ability_list(cid):
    """The costume's abilities as (ability id, level) pairs at max limit breaks and awakenings."""
    c = COSTUME[cid]
    out = []
    for a in CABG.get(c["CostumeAbilityGroupId"], []):
        lv = max(
            (r["AbilityLevel"] for r in CALG.get(a["CostumeAbilityLevelGroupId"], []) if r["CostumeLimitBreakCountLowerLimit"] <= 4),
            default=1,
        )
        out.append((a["AbilityId"], lv))
    if cid in CAW:
        for e in CAWE[CAW[cid]["CostumeAwakenEffectGroupId"]]:
            if e["CostumeAwakenEffectType"] == 2 and e["CostumeAwakenEffectId"] in CAWA:
                x = CAWA[e["CostumeAwakenEffectId"]]
                out.append((x["AbilityId"], x["AbilityLevel"]))
    return out


# ---------------- damage corrections (the client's own, from the master data) ----------------
# What the recorded Arena fights show a hit is multiplied by, beside its base damage, power, critical, element and combo
# (each from the client's own method, hit by hit):
#   element bonuses of skills (CalculateSkillAttributeDamageCorrectionValue): 1 + every adding bonus + the largest of the
#     "largest only" ones (party-wide companion abilities); the Mythic Slab's 9% is one of the adding ones
#   HP bonuses (CalculateDamageCorrectionHpRatioValue): 1 + every bonus at the fighter's HP share
#   damage multipliers (CalculateDamageMultiplyCorrectionValues): each one multiplies
_HIT_ROWS = grp("SkillDamageMultiplyHitIndexValueGroup", "SkillDamageMultiplyHitIndexValueGroupId")
_DM_HIT = idx("SkillDamageMultiplyDetailHitIndex", "SkillDamageMultiplyDetailId")
_DM_CRIT = idx("SkillDamageMultiplyDetailCritical", "SkillDamageMultiplyDetailId")
_COND = grp("SkillBehaviourActivationConditionGroup", "SkillBehaviourActivationConditionGroupId")
_COND_HP = idx("SkillBehaviourActivationConditionHpRatio", "SkillBehaviourActivationConditionId")
_PARTY_SCOPE = 104  # SkillTargetScopeAssetCalculatorId of "the whole party"; 103 is the fighter itself


def empty_corr():
    """No damage corrections: the shape skill_corr fills."""
    return {"attr": [], "recv": [], "hp": [], "always": [], "hit": [], "crit": []}


def _hp_condition(group_id):
    """(op, share) of a condition group that only asks for an HP share (op 1: at least, 2: at most), (0, 0) for none, None if it asks for more."""
    out = (0, 0.0)
    for c in _COND.get(group_id, []):
        kind = c["SkillBehaviourActivationConditionType"]
        if kind in (1, 12):  # none; 12 comes with every passive of this kind
            continue
        h = _COND_HP.get(c["SkillBehaviourActivationConditionId"]) if kind == 6 else None
        if not h or out[0]:
            return None
        op = {1: 1, 2: 1, 3: 2, 4: 2}.get(h["SkillBehaviourActivationConditionHpRatioThresholdType"])
        if not op:
            return None
        out = (op, h["ThresholdRatioPermil"] / 1000)
    return out


def skill_corr(d, method):
    """The damage corrections among a skill's behaviours: {"self": ..., "party": ...}, each as empty_corr().

    method: the ActivationMethodType to read (3: a passive that always holds; 7: a part of an active skill, in force while that
    skill hits). Left out, because no recorded fight shows how they work: corrections of damage taken that are multipliers,
    multipliers that ask for a buff, a status or a weapon type, and conditions other than the fighter's own HP share.
    """
    out = {"self": empty_corr(), "party": empty_corr()}
    if not d:
        return out
    for g in SBG.get(d["SkillBehaviourGroupId"], []):
        b = SB.get(g["SkillBehaviourId"])
        if not b:
            continue
        am = ACTMETH.get(b["SkillBehaviourActivationMethodId"])
        if not am or am["ActivationMethodType"] != method:
            continue
        bt = BTYPE.get(b["SkillBehaviourType"])
        a = ACT.get(bt, {}).get(b["SkillBehaviourActionId"]) if bt else None
        if not a:
            continue
        to = out["party" if b["SkillTargetScopeAssetCalculatorId"] == _PARTY_SCOPE else "self"]
        cond = _hp_condition(am["SkillBehaviourActivationConditionGroupId"])
        if bt == "AttributeDamageCorrection":
            el = ELEM.get(a["AttributeType"])
            if el and cond == (0, 0.0):
                key = "attr" if a["CorrectionTargetDamageType"] == 1 else "recv"
                to[key].append([el, (a["CorrectionValuePermil"] - 1000) / 1000, a["DamageCorrectionOverlapType"] == 2])
        elif bt == "DamageCorrectionHpRatio":
            if cond is not None:
                to["hp"].append(
                    [
                        a["DamageCorrectionHpRatioType"] == 2,
                        a["ActivationThresholdHpRatioPermil"] / 1000,
                        (a["CorrectionMaxValuePermil"] - 1000) / 1000,
                    ]
                )
        elif bt == "DamageMultiply" and a["DamageMultiplyTargetType"] == 2 and cond is not None:
            dm, kind = a["SkillDamageMultiplyDetailId"], a["DamageMultiplyDetailType"]
            if kind == 1 and dm in DMA_ALW:
                to["always"].append([DMA_ALW[dm]["DamageMultiplyCoefficientValuePermil"] / 1000, cond[0], cond[1]])
            elif kind == 2 and dm in _DM_CRIT and cond == (0, 0.0):
                to["crit"].append([bool(_DM_CRIT[dm]["IsCritical"]), _DM_CRIT[dm]["DamageMultiplyCoefficientValuePermil"] / 1000])
            elif kind == 3 and dm in _DM_HIT and cond == (0, 0.0):
                for r in _HIT_ROWS.get(_DM_HIT[dm]["SkillDamageMultiplyHitIndexValueGroupId"], []):
                    if r["DamageMultiplyCoefficientValuePermil"] != 1000:
                        to["hit"].append(
                            [
                                r["TotalHitCountConditionLower"],
                                r["TotalHitCountConditionUpper"],
                                r["HitIndex"],
                                r["DamageMultiplyCoefficientValuePermil"] / 1000,
                            ]
                        )
    return out


def merge_corr(parts):
    """Several skill_corr() results as one."""
    out = {"self": empty_corr(), "party": empty_corr()}
    for x in parts:
        for scope in ("self", "party"):
            for k, rows in x[scope].items():
                out[scope][k] += rows
    return out


def passive_corr(abil):
    """The always-on damage corrections of a list of (ability id, level)."""
    parts = []
    for aid, lv in abil:
        d = ability_detail(aid, lv)
        if not d:
            continue
        for g in ABG.get(d["AbilityBehaviourGroupId"], []):
            b = ABH.get(g["AbilityBehaviourId"])
            p = AB_PASSIVE.get(b["AbilityBehaviourActionId"]) if b and b["AbilityBehaviourType"] == 1 else None
            if p:
                parts.append(skill_corr(SD.get(p["SkillDetailId"]), 3))
    return merge_corr(parts)


def passive_ops(abil, elem):
    """Battle-start ops and team stat passives from a list of (ability id, level)."""
    ops = []
    team = collections.Counter()
    mods = []
    for aid, lv in abil:
        d = ability_detail(aid, lv)
        if not d:
            continue
        for g in ABG.get(d["AbilityBehaviourGroupId"], []):
            b = ABH.get(g["AbilityBehaviourId"])
            if not b:
                continue
            if b["AbilityBehaviourType"] == 1:
                p = AB_PASSIVE.get(b["AbilityBehaviourActionId"])
                if p:
                    ops += compile_skill(SD.get(p["SkillDetailId"]), elem, passive=True)
        f, _ = describe_ability(aid, lv)
        mods.append(ability_mods(aid, lv))
        for k, v in f.items():
            m = re.match(r"stat_(atk|hp|def|critrate|critdmg|agi)_(pct|flat)_team(?:_if(\w+))?$", k)
            if m:
                team[(m.group(1), m.group(2), m.group(3))] += v / 1000
    return ops, team, merge_mods(mods)


@functools.cache
def _hit_shares():
    """{hits in a normal attack: [(first hit index, share of the power), ...]} (BattleSkillBehaviourHitDamageConfiguration)."""
    out = {}
    for r in T("BattleSkillBehaviourHitDamageConfiguration"):
        if r["SkillCategoryType"] == 3:  # normal attacks: the only category the table holds
            out.setdefault(r["HitCount"], []).append((r["HitIndexLowerLimit"], r["DamageCoefficientValuePermil"] / 1000))
    return {n: sorted(rows) for n, rows in out.items()}


def hit_share(total, hits):
    """What `hits` hits of a normal attack with `total` hits deal together, in full hits.

    The client scales each hit of a normal attack by its place (GetHitIndexCoefficient 0x34F64F0; recorded: 2 hits deal
    0.6 + 1, 5 hits 0.3 + 0.4 + 0.5 + 0.7 + 1): the row with the highest first hit index at or below the hit's index.
    """
    rows = _hit_shares().get(total)
    if not rows:
        return float(hits)
    share = 0.0
    for i in range(1, hits + 1):
        c = 1.0
        for lo, v in rows:
            if i >= lo:
                c = v
        share += c
    return share


def default_attack(cid, elem):
    """Expected normal attack: (expected power per action, expected hits)."""
    gid = COSTUME[cid]["CostumeDefaultSkillGroupId"]
    rows = []
    for g in DEFSKILL.get(gid, []):
        rows += DEFLOT.get(g["CostumeDefaultSkillLotteryGroupId"], [])
    tot = sum(r["ProbabilityWeight"] for r in rows) or 1
    pw = hits = 0.0
    for r in rows:
        ops = compile_skill(SD.get(r["SkillDetailId"]), elem)
        h = sum(o["hits"] for o in ops if o["op"] == "dmg") or 1
        p = sum(o["power"] * hit_share(h, o["hits"]) for o in ops if o["op"] == "dmg")
        pw += p * r["ProbabilityWeight"] / tot
        hits += h * r["ProbabilityWeight"] / tot
    return (pw or 1.0), (hits or 1.0)


def merge_mods(mods):
    """Sum ability-text damage modifiers from the given records.

    Ability-text damage modifiers (deckbuilder/data/ability_mods.json) summed: low/high-HP and chain (pursuit) bonuses, full-HP
    bonus, self agility %.
    """
    m = {"low_static": [], "low_dyn": 0.0, "high_static": [], "high_dyn": 0.0, "pursuit": [], "full_hp": 0.0, "agi_pct": 0.0}
    for x in mods:
        if not x:
            continue
        for k in ("low_static", "high_static", "pursuit"):
            m[k] += [tuple(v) for v in x.get(k, [])]
        for k in ("low_dyn", "high_dyn", "full_hp", "agi_pct"):
            m[k] += x.get(k, 0.0)
    return m


def gear_abilities(actor):
    """List the (ability id, level) pairs granted by gear beyond costume and main weapon.

    (ability id, level) of the gear beyond the costume and main weapon, as the client collects them (power.Actor,
    CollectAbilityStatus): both sub weapons' abilities, the active memoir set bonus, the debris. Their stat parts are already in
    the stats; build_unit adds their battle behaviour.
    """
    out = [(x.ability_id, x.level) for w in (actor.sub1, actor.sub2) if w for x in w["abilities"] if not x.locked]
    out += [(x.ability_id, x.level) for x in actor.series_bonus if not x.locked]
    if actor.thought:
        out.append((actor.thought.ability_id, actor.thought.level))
    return out


def companion_abilities(companion_id, actor):
    """(ability id, level) of the companion's ability: the save's, or at the highest companion level."""
    if actor is not None:
        x = actor.companion["ability"] if actor.companion else None
        return [(x.ability_id, x.level)] if x is not None else []
    slots = sorted(COMP_ABG.get(COMP[companion_id]["CompanionAbilityGroupId"], []), key=lambda g: g["SlotNumber"])
    level = max((r["AbilityLevel"] for r in T("CompanionAbilityLevel")), default=1)
    return [(slots[0]["AbilityId"], level)] if slots else []


def build_unit(cid, elem, stats, main_weapon_id=None, companion_id=None, cs_level=15, extra_abilities=(), actor=None):
    """A unit: the costume's character skill and passives, its main weapon's skills and abilities, its companion's skill, the sub weapons', memoir set's and debris' abilities (extra_abilities), and its real stats."""
    c = COSTUME[cid]
    g = max(CASG[c["CostumeActiveSkillGroupId"]], key=lambda x: x["CostumeLimitBreakCountLowerLimit"])
    active = actor.costume["active_skill"] if actor else None
    csd = skill_detail_at(active[0], active[1]) if active else skill_detail_at(g["CostumeActiveSkillId"], cs_level)
    if actor:
        abilities = actor.costume["abilities"] + actor.costume["lottery_abilities"] + actor.char_abilities
        abil = [(a.ability_id, a.level) for a in abilities if not a.locked]
    else:
        abil = ability_list(cid)
    pops, team, mods = passive_ops(abil, elem)
    every = list(abil)  # every ability whose passives hold in the fight
    wskills = []
    if main_weapon_id and main_weapon_id in WEAPON:
        w = WEAPON[main_weapon_id]
        if actor:
            skills = [(sid, level) for sid, level, _ in actor.main["skills"]]
            wab = [(a.ability_id, a.level) for a in actor.main["abilities"] if not a.locked]
        else:
            skills = [(s["SkillId"], 15) for s in sorted(WSG.get(w["WeaponSkillGroupId"], []), key=lambda x: x["SlotNumber"])]
            wab = [(a["AbilityId"], max_ability_level(a["AbilityId"])) for a in WAG.get(w["WeaponAbilityGroupId"], [])]
        for sid, level in skills:
            d = skill_detail_at(sid, level)
            if d:
                wskills.append(
                    {
                        "name": skill_name(d),
                        "cd": d["SkillCooltimeValue"] or 600,
                        "ops": compile_skill(d, elem),
                        "hits": d["SkillHitCount"],
                        "combo": d["IsComboCalculationTarget"],
                        "corr": skill_corr(d, 7)["self"],
                    }
                )
        every += wab
        o2, t2, m2 = passive_ops(wab, elem)
        pops += o2
        team += t2
        mods = merge_mods([mods, m2])
    if extra_abilities:
        every += list(extra_abilities)
        o3, t3, m3 = passive_ops(list(extra_abilities), elem)
        pops += o3
        team += t3
        mods = merge_mods([mods, m3])
    comp = None
    if companion_id and companion_id in COMP:
        skill = actor.companion["skill"] if actor else None
        d = skill_detail_at(COMP[companion_id]["SkillId"], skill[1] if skill else 15)
        if d:
            comp = {
                "cd": d["SkillCooltimeValue"] or 1110,
                "ops": compile_skill(d, elem),
                "atk": float(stats["atk"]),  # recorded: a companion's skill hits with its owner's attack
                "corr": skill_corr(d, 7)["self"],
            }
        every += companion_abilities(companion_id, actor)
    # the client's own damage corrections replace the ones read from ability texts; the agility share stays
    mods = merge_mods([{"agi_pct": mods["agi_pct"]}])
    na_pow, na_hits = default_attack(cid, elem)
    name = f"{(N_COSTUME.get(cid) or {}).get('character_name', '')} {nm(N_COSTUME, cid)}" if N_COSTUME else f"costume {cid}"
    return with_stats(
        {
            "cid": cid,
            "name": name.strip() or f"costume {cid}",
            "elem": elem,
            "cs": {
                "name": skill_name(csd),
                "gauge": csd["SkillCooltimeValue"] or 1000,
                "timed": csd["SkillCooltimeBehaviourGroupId"] == 1,
                "ops": compile_skill(csd, elem),
                "hits": csd["SkillHitCount"],
                "combo": csd["IsComboCalculationTarget"],
                "corr": skill_corr(csd, 7)["self"],
            },
            # team stat passives (ability statuses) are already in stats: power
            # counts every status of the deck, party-wide ones included
            "wskills": wskills,
            "comp": comp,
            "passives": pops,
            "team": collections.Counter(),
            "mods": mods,
            # board: the save's own Mythic Slab abilities are among them (else the fight adds the slab's element share itself)
            "corr": passive_corr(every) | {"board": actor is not None},
            "na": (na_pow, na_hits),
        },
        stats,
    )


def with_stats(t, stats):
    """Return unit template t with stat fields taken from stats.

    The unit template t with its stat fields from stats (power.character_stats): the part of a fighter that teammates' party-wide
    statuses change (deckbuilder.fighters).
    """
    t = dict(
        t,
        hp=float(stats["hp"]),
        atk=float(stats["atk"]),
        df=float(stats["df"]),
        agi=float(stats["agi"]) * (1 + t["mods"]["agi_pct"]),
        crit=stats["crit"] / 1000,
        critdmg=stats["critdmg"] / 1000,
    )
    if t.get("comp") is not None:
        t["comp"] = dict(t["comp"], atk=float(stats["atk"]))
    if "atk_bases" in stats:  # what a quest's bonus goes by (subjugation_battle.with_bonus)
        t["lb"], t["atk_bases"] = stats["lb"], stats["atk_bases"]
    return t


SLOTS = ("L", "M", "R")


def units_for(deck, tables, *, actual_levels=False):
    """(slot, unit template or None) for the deck's left, middle and right characters."""
    if isinstance(deck, ArenaDeck):
        return deck.units
    _, actors, _ = power.actors_for(deck, tables)
    return [(slot, unit_for_actor(a, tables, actual_levels) if a and not a.empty else None) for slot, a in zip(SLOTS, actors, strict=False)]


def unit_for_actor(a, tables, actual_levels):
    """Build a unit for one actor in the current battle."""
    cid = a.costume["id"]
    elem = ELEMN.get(a.main["attr"]) if a.main else None
    elem = elem or tables.costume_element(cid) or "dark"
    active = a.costume.get("active_skill")
    return build_unit(
        cid,
        elem,
        power.character_stats(a, tables),
        a.main["id"] if a.main else None,
        a.companion["id"] if a.companion else None,
        cs_level=active[1] if active else 15,
        extra_abilities=gear_abilities(a),
        actor=a if actual_levels else None,
    )
