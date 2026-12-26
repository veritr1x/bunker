"""Compile a chapter of named fights into the game's normal event tables."""

from collections import defaultdict
from copy import deepcopy
from typing import Literal

from pydantic.v1 import Field, StrictBool, conint, constr, root_validator

from .workshop import Id, Label, Model, between

Positive = conint(strict=True, ge=1, le=2147483647)
NpcKey = constr(strict=True, regex=r"^[0-9A-Za-z_-]{1,64}\Z")
Enemy = Positive | NpcKey | constr(strict=True, regex=r"^@[a-z][a-z0-9_-]{0,47}\Z")
REWARDS = {
    "costume": (1, "m_costume", "CostumeId"),
    "weapon": (2, "m_weapon", "WeaponId"),
    "companion": (3, "m_companion", "CompanionId"),
    "material": (5, "m_material", "MaterialId"),
    "item": (6, "m_consumable_item", "ConsumableItemId"),
    "gems": (12, None, None),
}


class Opponent(Model):
    id: Positive
    costume: conint(strict=True, ge=1000000, le=2147483647)
    loadout: Positive | NpcKey
    level: conint(strict=True, ge=1, le=1000000)
    boss: StrictBool = False


class FirstClear(Model):
    type: Literal["gems", "item", "material", "costume", "weapon", "companion"]
    id: Positive | None = None
    count: conint(strict=True, ge=1, le=1000000) = 1

    @root_validator(skip_on_failure=True)
    def check_reward(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        kind, item = fields["type"], fields.get("id")
        if (kind == "gems") != (item is None):
            raise ValueError("Free gems take no ID. Every other reward requires an ID")
        if kind in ("costume", "weapon", "companion") and fields["count"] != 1:
            raise ValueError("An equipment or companion reward grants one copy")
        if kind in ("costume", "weapon") and item >= 1000000:
            raise ValueError("Choose player equipment for a first clear")
        return fields


Payout = conint(strict=True, ge=0, le=1000000)


class Clear(Model):
    gold: Payout = 0
    userExp: Payout = 0  # noqa: N815 - manifest schema field
    characterExp: Payout = 0  # noqa: N815 - manifest schema field
    costumeExp: Payout = 0  # noqa: N815 - manifest schema field


class Fight(Model):
    quest: conint(strict=True, ge=1, le=214748363)
    title: Label
    background: Positive
    waves: list[list[Enemy]]
    force: conint(strict=True, ge=0, le=2147483647)
    musicGroup: Positive = 60  # noqa: N815 - manifest schema field
    music: Positive | None = None
    stem: conint(strict=True, ge=1, le=99) = 2
    camera: Positive = 11
    point: Positive = 1
    schedule: Positive = 1
    attributeGroup: Positive | None = None  # noqa: N815 - manifest schema field
    stamina: conint(strict=True, ge=0, le=999) = 0
    clear: Clear = Clear()
    firstClear: list[FirstClear] = Field(default_factory=list)  # noqa: N815 - manifest schema field

    @root_validator(skip_on_failure=True)
    def formation(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        between(len(fields["waves"]), 1, 3, "Waves per battle")
        for wave in fields["waves"]:
            between(len(wave), 1, 3, "Opponents per wave")
        rewards = fields["firstClear"]
        between(len(rewards), 0, 8, "First-clear rewards")
        if len({(r.type, r.id) for r in rewards}) != len(rewards):
            raise ValueError("Combine duplicate first-clear rewards into one entry")
        return fields


class Chapter(Model):
    chapter: Positive
    sort: conint(strict=True, ge=-2147483648, le=2147483647) = -2
    opponents: dict[Id, Opponent] = Field(default_factory=dict)
    quests: dict[Id, Fight]

    @root_validator(skip_on_failure=True)
    def unique_ids(cls, fields):  # noqa: N805 - Pydantic v1 root validator receives the model class
        quests = fields["quests"]
        between(len(quests), 1, 24, "Encounters per chapter")
        roster = fields["opponents"]
        between(len(roster), 0, 64, "Named opponents")
        if len({unit.id for unit in roster.values()}) != len(roster):
            raise ValueError("Duplicate opponent ID")
        ids, used = set(), set()
        for fight in quests.values():
            for formation in fight.waves:
                for member in formation:
                    if isinstance(member, str) and member.startswith("@"):
                        if member[1:] not in roster:
                            raise ValueError(f"Unknown opponent {member}")
                        used.add(member[1:])
            for wave in range(len(fight.waves)):
                ident = fight.quest if not wave else fight.quest * 10 + wave
                if ident in ids:
                    raise ValueError(f"Duplicate encounter or wave ID {ident}")
                ids.add(ident)
        if roster.keys() - used:
            raise ValueError("Use every named opponent in at least one wave")
        return fields

    def patches(self):
        """Always use fresh insertions, never clone, relabel or delete a stock quest."""
        output = []

        def add(table, **row):
            output.append({"table": "m_" + table, "insert": row, "match": {}, "set": {}, "clone": False, "encounter": True})

        for unit in self.opponents.values():
            uid = str(unit.id)
            category = 2 if unit.boss else 1
            add(
                "battle_npc_costume",
                BattleNpcId=1,
                BattleNpcCostumeUuid=uid,
                CostumeId=unit.costume,
                LimitBreakCount=0,
                Level=unit.level,
                Exp=0,
                HeadupDisplayViewId=3,
                AcquisitionDatetime=946713600000,
                AwakenCount=0,
            )
            add(
                "battle_npc_deck_character",
                BattleNpcId=1,
                BattleNpcDeckCharacterUuid=uid,
                BattleNpcCostumeUuid=uid,
                MainBattleNpcWeaponUuid=str(unit.loadout),
                BattleNpcCompanionUuid="",
                Power=1,
                BattleNpcThoughtUuid="",
            )
            add("battle_npc_deck_character_type", BattleNpcId=1, BattleNpcDeckCharacterUuid=uid, BattleEnemyType=category)
            add("battle_npc_deck_character_drop_category", BattleNpcId=1, BattleNpcDeckCharacterUuid=uid, BattleDropCategoryId=category)

        def member(key):
            return str(self.opponents[key[1:]].id) if isinstance(key, str) and key.startswith("@") else str(key)

        chapter = self.chapter
        group = next(iter(self.quests.values())).quest
        add(
            "event_quest_chapter",
            EventQuestChapterId=chapter,
            EventQuestType=1,
            SortOrder=0,
            NameEventQuestTextId=chapter,
            BannerAssetId=chapter,
            EventQuestLinkId=0,
            EventQuestDisplayItemGroupId=0,
            EventQuestSequenceGroupId=group,
            StartDatetime=1577926800000,
            EndDatetime=4102444799000,
            DisplaySortOrder=self.sort,
        )
        add("event_quest_sequence_group", EventQuestSequenceGroupId=group, DifficultyType=1, EventQuestSequenceId=group)
        for slot, fight in enumerate(self.quests.values(), 1):
            quest = fight.quest
            scene = quest * 10 + 1
            add("event_quest_sequence", EventQuestSequenceId=group, SortOrder=slot, QuestId=quest)
            for order, reward in enumerate(fight.firstClear, 1):
                add(
                    "quest_first_clear_reward_group",
                    QuestFirstClearRewardGroupId=quest,
                    QuestFirstClearRewardType=1,
                    SortOrder=order,
                    PossessionType=REWARDS[reward.type][0],
                    PossessionId=reward.id or 0,
                    Count=reward.count,
                    IsPickup=False,
                )
            add(
                "quest",
                QuestId=quest,
                NameQuestTextId=quest,
                PictureBookNameQuestTextId=0,
                QuestReleaseConditionListId=0,
                StoryQuestTextId=0,
                QuestDisplayAttributeGroupId=fight.attributeGroup or 0,
                RecommendedDeckPower=fight.force,
                QuestFirstClearRewardGroupId=quest if fight.firstClear else 0,
                QuestPickupRewardGroupId=0,
                QuestDeckRestrictionGroupId=0,
                QuestMissionGroupId=0,
                Stamina=fight.stamina,
                UserExp=fight.clear.userExp,
                CharacterExp=fight.clear.characterExp,
                CostumeExp=fight.clear.costumeExp,
                Gold=fight.clear.gold,
                DailyClearableCount=0,
                IsRunInTheBackground=False,
                IsCountedAsQuest=True,
                QuestBonusId=0,
                IsNotShowAfterClear=False,
                IsBigWinTarget=False,
                IsUsableSkipTicket=False,
                QuestReplayFlowRewardGroupId=0,
                InvisibleQuestMissionGroupId=0,
                FieldEffectGroupId=0,
            )
            add("quest_schedule_correspondence", QuestId=quest, QuestScheduleId=fight.schedule)
            add(
                "quest_scene",
                QuestSceneId=scene,
                QuestId=quest,
                SortOrder=1,
                QuestSceneType=3,
                AssetBackgroundId=fight.background,
                EventMapNumberUpper=0,
                EventMapNumberLower=slot,
                IsMainFlowQuestTarget=False,
                IsBattleOnlyTarget=True,
                QuestResultType=1,
                IsStorySkipTarget=False,
            )
            add(
                "quest_scene_battle",
                QuestSceneId=scene,
                BattleGroupId=quest,
                BattleDropBoxGroupId=0,
                BattleFieldLocaleSettingIndex=1,
                BattleEventGroupId=0,
                PostProcessConfigurationIndex=1,
            )
            add("battle_quest_scene_bgm_set_group", QuestSceneId=scene, BgmSetGroupId=fight.musicGroup)
            if fight.music:
                add("battle_quest_scene_bgm", QuestSceneId=scene, StartWaveNumber=1, BgmId=fight.music, Stem=fight.stem, TrackNumber=1)
            for i, wave in enumerate(fight.waves):
                battle = quest if not i else quest * 10 + i
                add(
                    "battle_group",
                    BattleGroupId=quest,
                    WaveNumber=i + 1,
                    BattleId=battle,
                    WaveStartActAssetId=6 if i else 1,
                    WaveEndActAssetId=2 if i + 1 == len(fight.waves) else 3,
                    BattleCameraControllerAssetId=fight.camera,
                    BattlePointIndex=fight.point,
                    BattleStartCameraType=1 if i else 3,
                )
                add("battle", BattleId=battle, BattleNpcId=1, DeckType=1, BattleNpcDeckNumber=battle)
                enemies = [member(enemy) for enemy in wave] + [""] * (3 - len(wave))
                add(
                    "battle_npc_deck",
                    BattleNpcId=1,
                    DeckType=1,
                    BattleNpcDeckNumber=battle,
                    BattleNpcDeckCharacterUuid01=enemies[0],
                    BattleNpcDeckCharacterUuid02=enemies[1],
                    BattleNpcDeckCharacterUuid03=enemies[2],
                    Name=fight.title,
                    Power=fight.force,
                )
        return output

    def named(self, name):
        if name not in self.quests:
            raise ValueError(f"Unknown encounter {name}")
        return self.quests[name]


def link(values):
    """Resolve local aliases before Pydantic validates the regular numeric fields."""
    section = values.get("encounters")
    if section is None:
        return values
    chapter = section if isinstance(section, Chapter) else Chapter.parse_obj(section)
    data = deepcopy(values)
    data["encounters"] = chapter
    campaign = data.get("campaign")
    if not isinstance(campaign, dict):
        raise ValueError("A chapter of encounters needs a campaign")  # noqa: TRY004 - manifest validation reports schema errors as ValueError
    actions = campaign.get("actions", {})
    if not isinstance(actions, dict):
        raise ValueError("Campaign actions must be named")  # noqa: TRY004 - manifest validation reports schema errors as ValueError
    for item in actions.values():
        if isinstance(item, dict) and isinstance(item.get("battle"), str):
            fight = chapter.named(item["battle"])
            item["battle"] = {"chapter": chapter.chapter, "quest": fight.quest, "title": fight.title}
    for rows in (campaign.get("events", []), data.get("battleAI", []), data.get("techniques", [])):
        if not isinstance(rows, list):
            raise ValueError("Events, battleAI and techniques must be lists")  # noqa: TRY004 - manifest validation reports schema errors as ValueError
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("quest"), str):
                row["quest"] = chapter.named(row["quest"]).quest
    return data


def check_references(toc, blob, changed, grouped):
    """Look up references in the final selection, including any earlier content pack."""
    refs = defaultdict(set)
    for table, edits in grouped.items():
        for mod, patch in edits:
            if not patch.get("encounter"):
                continue
            row = patch["insert"]
            if table == "m_quest_first_clear_reward_group":
                for kind, source, field in REWARDS.values():
                    if source and kind == row["PossessionType"]:
                        refs[source, field].add((mod, row["PossessionId"]))
            if table == "m_battle_npc_deck_character":
                refs["m_battle_npc_weapon", "BattleNpcWeaponUuid"].add((mod, row["MainBattleNpcWeaponUuid"]))
            if table == "m_battle_npc_costume":
                refs["m_costume", "CostumeId"].add((mod, row["CostumeId"]))
            if table == "m_battle_npc_deck":
                for n in ("01", "02", "03"):
                    enemy = row["BattleNpcDeckCharacterUuid" + n]
                    if enemy:
                        refs["m_battle_npc_deck_character", "BattleNpcDeckCharacterUuid"].add((mod, enemy))
            for column, source, key in [
                ("AssetBackgroundId", "m_asset_background", "AssetBackgroundId"),
                ("BgmSetGroupId", "m_battle_bgm_set_group", "BgmSetGroupId"),
                ("BgmId", "m_battle_bgm_set", "BgmAssetId"),
                ("QuestScheduleId", "m_quest_schedule", "QuestScheduleId"),
                ("QuestDisplayAttributeGroupId", "m_quest_display_attribute_group", "QuestDisplayAttributeGroupId"),
            ]:
                if row.get(column):
                    refs[source, key].add((mod, row[column]))
    if not refs:
        return
    import android_challenges as challenges  # noqa: PLC0415 - avoid circular import with android_challenges

    for (source, key), entries in refs.items():
        if source not in toc:
            raise ValueError(f"The installed game has no {source} table")
        valid = {
            r[key]
            for r in challenges.records(toc, blob, changed, source)
            if not source.startswith("m_battle_npc_") or r["BattleNpcId"] == 1
        }
        for mod, value in entries:
            if value not in valid:
                raise ValueError(f"{mod} needs {key} {value} in {source}")
