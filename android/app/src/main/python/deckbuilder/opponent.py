"""Read the Arena's PvpDeckCharacter messages without staging or upgrading any pieces."""

from deckbuilder import model, power


def _statuses(rows):
    fields = {
        power.HP: "hp",
        power.ATK: "attack",
        power.VIT: "vitality",
        power.AGI: "agility",
        power.CRIT_RATIO: "criticalRatio",
        power.CRIT_ATK: "criticalAttack",
    }
    return [(row.get("statusCalculationType", 0), {k: row.get(name, 0) for k, name in fields.items()}) for row in rows]


def _abilities(m, rows, source):
    return [power.Ability(m, a["abilityId"], a.get("level", 0), source) for a in rows if a.get("abilityId")]


def _weapon(m, row):
    w = m.idx("Weapon", "WeaponId")[row["weaponId"]]
    abilities = _abilities(m, row.get("weaponAbility", []), "weapon")
    abilities += _abilities(m, [row.get("weaponAwakenAbility", {})], "weapon awaken")
    skills = []
    for skill in row.get("weaponSkill", []):
        sid, level = skill["skillId"], skill.get("level", 0)
        detail = power.skill_detail_id(m, sid, level)
        if detail is not None:
            skills.append((sid, level, detail))
    return {
        "id": row["weaponId"],
        "level": row["level"],
        "attr": w["AttributeType"],
        "type": w["WeaponType"],
        "skills": skills,
        "abilities": abilities,
        "awaken_status": _statuses(row.get("weaponAwakenStatusUps", [])),
    }


def _memory(m, row):
    p = m.idx("Parts", "PartsId")[row["partsId"]]
    return {
        "id": row["partsId"],
        "level": row["level"],
        "series": m.idx("PartsGroup", "PartsGroupId")[p["PartsGroupId"]]["PartsSeriesId"],
        "main": m.idx("PartsStatusMain", "PartsStatusMainId").get(row.get("partsMainStatusId")),
        "subs": [
            (s.get("statusKindType", 0), s.get("statusCalculationType", 0), s.get("statusChangeValue", 0))
            for s in row.get("subPartsStatus", [])
        ],
    }


class OpponentActor(power.Actor):
    """Use the same party buffs and stat calculations as a save-backed actor."""

    def __init__(self, m, row, slot):
        self.uuid, self.empty = f"opponent:{slot}", False
        cos = row["costume"]
        c = m.idx("Costume", "CostumeId")[cos["costumeId"]]
        active, abilities = power.costume_skills(m, c, cos.get("limitBreakCount", 0), cos.get("activeSkillLevel", 1))
        abilities += _abilities(m, row.get("awakenAbilities", []), "awaken")
        self.costume = {
            "id": cos["costumeId"],
            "level": cos["level"],
            "character": c["CharacterId"],
            "skillful": c["SkillfulWeaponType"],
            "active_skill": active,
            "abilities": abilities,
            "lottery_abilities": _abilities(m, row.get("costumeLotteryEffectAbilities", []), "karma"),
            "lottery_status": _statuses(row.get("costumeLotteryEffectStatusUps", [])),
        }
        self.main = _weapon(m, row["mainWeapon"])
        subs = [_weapon(m, w) for w in row.get("subWeapon", [])]
        self.sub1, self.sub2 = ([*subs, None, None])[:2]
        comp = row.get("companion", {})
        self.companion = power.companion_at(m, comp["companionId"], comp["level"]) if comp.get("companionId") else None
        self.memories = [_memory(m, p) for p in row.get("parts", [])]
        self.series_bonus = power.memory_series_bonus(m, self.memories)
        th = m.idx("Thought", "ThoughtId").get(row.get("thought", {}).get("thoughtId"))
        self.thought = power.Ability(m, th["AbilityId"], th["AbilityLevel"], "debris") if th else None
        self.char_abilities = power.rank_abilities(m, c["CharacterId"], cos.get("characterLevel", 0))
        self.char_abilities += _abilities(m, row.get("characterBoardAbilities", []), "board")
        self.board_status = _statuses(row.get("characterBoardStatusUps", []))
        self.level_bonus = _statuses(row.get("costumeLevelBonusStatusUps", []))
        self.awaken_status = _statuses(row.get("awakenStatusUps", []))
        self.stained = _statuses(row.get("stainedGlassStatusUps", []))
        self.collect_status()


class ArenaDeck:
    """The selected match, compiled once for all candidates in the search."""

    def __init__(self, rows, tables):
        from deckbuilder.sim import units  # noqa: PLC0415 - requires sim.use(tables) binding before import

        actors = [OpponentActor(tables, row, slot) for slot, row in zip(units.SLOTS, rows, strict=False)]
        power.apply_party_statuses(actors, tables)
        self.units = []
        self._characters = []
        for slot, a, row in zip(units.SLOTS, actors, rows, strict=False):
            cid = a.costume["id"]
            self.units.append((slot, units.unit_for_actor(a, tables, actual_levels=True)))
            self._characters.append(
                model.CharacterLoadout(
                    model.Piece("costume", cid, ""),
                    model.Piece("weapon", a.main["id"], ""),
                    [model.Piece("weapon", w["weaponId"], "") for w in row.get("subWeapon", [])],
                    model.Piece("companion", a.companion["id"], "") if a.companion else None,
                    [model.Piece("memoir", p["id"], "") for p in a.memories],
                    model.Piece("debris", row["thought"]["thoughtId"], "") if a.thought else None,
                )
            )

    def characters(self):
        return self._characters
