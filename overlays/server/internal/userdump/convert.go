// Package userdump turns a dump of a player's official user tables into a
// Bunker save.
//
// Before the end of service, players saved their accounts with tools that
// asked the game servers for every user table and wrote each one as
// Entity<Table>Table.json (EntityIUserCostumeTable.json and so on): a JSON
// array of that table's rows, with the field names of the game's own
// entities. Those are the tables userdata projects a save into, so Convert is
// that projection run backwards; WriteSave then writes the result as a
// game.db that Import save backup accepts.
package userdump

import (
	"encoding/json"
	"fmt"
	"reflect"
	"sort"
	"strings"

	"lunar-tear/server/internal/store"
)

// PlayerID is the imported player's user and player ID. Bunker's own players
// are numbered from 1 with both IDs alike, which the profile and Arena code
// rely on, and Pod Programs handles the ID in JavaScript, where an official
// 19-digit user ID loses its last digits.
const PlayerID = 1

// unsetTime is how the official servers wrote a time that was never set:
// 1970-01-01 00:00 at GMT+8. Bunker stores 0.
const unsetTime = 28800000

// limitedOpenShopItemCell is the IUserLimitedOpen target type of a limited
// offer, the only one a save records (userdata's IUserLimitedOpen).
const limitedOpenShopItemCell = 5

// everydayLoginBonus is the login bonus card that never ends; the dated ones
// are kept apart (store.ExtState.EventLoginBonuses).
const everydayLoginBonus = 1

// Tables is a dump: table name ("IUserCostume") to its JSON array.
type Tables map[string][]byte

// Report says what became of each table in a dump.
type Report struct {
	Imported map[string]int // table -> rows read into the save
	Skipped  []Skipped      // tables with rows that were left out, by name
}

// Skipped is a table whose rows are not in the save, and why.
type Skipped struct {
	Table string
	Rows  int
	Why   string
}

// Why a table is left out. Tables the game derives are rebuilt by userdata
// from the save and the game data, so they need no rows of their own.
const (
	whyDerived = "rebuilt from the save and the game data"
	whyCounted = "counted again from the costumes in the save"
	whyNoHome  = "nothing in a Bunker save keeps it"
	whyAccount = "an official account link, of no use offline"
)

var leftOut = map[string]string{
	"IUserCharacterCostumeLevelBonus":       whyDerived,
	"IUserCostumeLotteryEffectAbility":      whyDerived,
	"IUserCostumeLotteryEffectStatusUp":     whyDerived,
	"IUserMissionCompletionProgress":        whyCounted,
	"IUserCharacterBoardCompleteReward":     whyNoHome,
	"IUserDeckLimitContentDeletedCharacter": whyNoHome,
	"IUserFacebook":                         whyAccount,
	"IUserApple":                            whyAccount,
}

type converter struct {
	tables Tables
	read   map[string]bool
	report *Report
	err    error
}

// rows reads a table's rows into T, whose fields carry the game's own names.
// A missing table has no rows. Times the servers left unset become 0.
func rows[T any](c *converter, table string) []T {
	c.read[table] = true
	raw, ok := c.tables[table]
	if !ok || c.err != nil {
		return nil
	}
	var out []T
	if err := json.Unmarshal(raw, &out); err != nil {
		c.err = fmt.Errorf("%s: %w", table, err)
		return nil
	}
	for i := range out {
		clearUnsetTimes(reflect.ValueOf(&out[i]).Elem())
	}
	c.report.Imported[table] = len(out)
	return out
}

// one reads a table that holds a single row for the player; zero when it has none.
func one[T any](c *converter, table string) T {
	var zero T
	all := rows[T](c, table)
	if len(all) > 1 && c.err == nil {
		c.err = fmt.Errorf("%s: %d rows where a player has one", table, len(all))
	}
	if len(all) == 0 {
		return zero
	}
	return all[0]
}

func clearUnsetTimes(row reflect.Value) {
	if row.Kind() != reflect.Struct {
		return
	}
	t := row.Type()
	for i := 0; i < t.NumField(); i++ {
		f := row.Field(i)
		if f.Kind() == reflect.Struct {
			clearUnsetTimes(f) // a row's key or value struct, embedded
			continue
		}
		if f.Kind() == reflect.Int64 && f.CanSet() && strings.HasSuffix(t.Field(i).Name, "Datetime") && f.Int() == unsetTime {
			f.SetInt(0)
		}
	}
}

// Convert builds a save from a dump. The save's device ID is left empty: the
// import gives the player the ID of the device it is imported on.
func Convert(tables Tables) (*store.UserState, *Report, error) {
	c := &converter{tables: tables, read: map[string]bool{}, report: &Report{Imported: map[string]int{}}}
	u := &store.UserState{}
	u.EnsureMaps()

	c.player(u)
	c.quests(u)
	c.bigHunt(u)
	c.collection(u)
	c.decks(u)
	c.items(u)
	c.records(u)
	c.gimmicks(u)
	c.extension(u)
	if c.err != nil {
		return nil, nil, c.err
	}

	for table, raw := range tables {
		if c.read[table] {
			continue
		}
		var all []json.RawMessage
		if err := json.Unmarshal(raw, &all); err != nil {
			return nil, nil, fmt.Errorf("%s: %w", table, err)
		}
		if len(all) == 0 {
			continue
		}
		why, known := leftOut[table]
		if !known {
			why = "not a table this build knows"
		}
		c.report.Skipped = append(c.report.Skipped, Skipped{Table: table, Rows: len(all), Why: why})
	}
	sort.Slice(c.report.Skipped, func(i, j int) bool { return c.report.Skipped[i].Table < c.report.Skipped[j].Table })
	return u, c.report, nil
}

func (c *converter) player(u *store.UserState) {
	type userRow struct {
		OsType, PlatformType, UserRestrictionType int32
		RegisterDatetime, GameStartDatetime       int64
		LatestVersion                             int64
	}
	users := rows[userRow](c, "IUser")
	if c.err != nil {
		return
	}
	if len(users) != 1 {
		c.err = fmt.Errorf("IUser: a dump holds one player; this one has %d", len(users))
		return
	}
	// As SeedUserState makes a player, with the dump's own dates.
	u.UserId, u.PlayerId = PlayerID, PlayerID
	u.OsType, u.PlatformType, u.UserRestrictionType = users[0].OsType, users[0].PlatformType, users[0].UserRestrictionType
	u.RegisterDatetime, u.GameStartDatetime, u.LatestVersion = users[0].RegisterDatetime, users[0].GameStartDatetime, users[0].LatestVersion
	u.BirthYear, u.BirthMonth, u.BackupToken = 2000, 1, "mock-backup-token"

	u.Setting = one[store.UserSettingState](c, "IUserSetting")
	u.Status = one[store.UserStatusState](c, "IUserStatus")
	u.Gem = one[store.UserGemState](c, "IUserGem")
	u.Profile = one[store.UserProfileState](c, "IUserProfile")
	u.Login = one[store.UserLoginState](c, "IUserLogin")

	u.LoginBonus = store.UserLoginBonusState{LoginBonusId: everydayLoginBonus, CurrentPageNumber: 1}
	for _, card := range rows[store.UserLoginBonusState](c, "IUserLoginBonus") {
		if card.LoginBonusId == everydayLoginBonus {
			u.LoginBonus = card
			continue
		}
		if u.Ext.EventLoginBonuses == nil {
			u.Ext.EventLoginBonuses = map[int32]store.UserLoginBonusState{}
		}
		u.Ext.EventLoginBonuses[card.LoginBonusId] = card
	}
	for _, t := range rows[store.TutorialProgressState](c, "IUserTutorialProgress") {
		u.Tutorials[t.TutorialType] = t
	}
}

func (c *converter) quests(u *store.UserState) {
	// The main quest is one record in a save and four tables in the game.
	flow := one[struct {
		CurrentQuestFlowType int32
		LatestVersion        int64
	}](c, "IUserMainQuestFlowStatus")
	main := one[struct {
		CurrentMainQuestRouteId, CurrentQuestSceneId, HeadQuestSceneId int32
		IsReachedLastQuestScene                                        bool
		LatestVersion                                                  int64
	}](c, "IUserMainQuestMainFlowStatus")
	progress := one[struct {
		CurrentQuestSceneId, HeadQuestSceneId, CurrentQuestFlowType int32
		LatestVersion                                               int64
	}](c, "IUserMainQuestProgressStatus")
	replay := one[struct {
		CurrentHeadQuestSceneId, CurrentQuestSceneId int32
	}](c, "IUserMainQuestReplayFlowStatus")
	u.MainQuest = store.MainQuestState{
		CurrentQuestFlowType:          flow.CurrentQuestFlowType,
		CurrentMainQuestRouteId:       main.CurrentMainQuestRouteId,
		CurrentQuestSceneId:           main.CurrentQuestSceneId,
		HeadQuestSceneId:              main.HeadQuestSceneId,
		IsReachedLastQuestScene:       main.IsReachedLastQuestScene,
		ProgressQuestSceneId:          progress.CurrentQuestSceneId,
		ProgressHeadQuestSceneId:      progress.HeadQuestSceneId,
		ProgressQuestFlowType:         progress.CurrentQuestFlowType,
		MainQuestSeasonId:             1,
		LatestVersion:                 max(flow.LatestVersion, main.LatestVersion, progress.LatestVersion),
		ReplayFlowCurrentQuestSceneId: replay.CurrentQuestSceneId,
		ReplayFlowHeadQuestSceneId:    replay.CurrentHeadQuestSceneId,
	}
	if u.MainQuest.CurrentMainQuestRouteId == 0 {
		u.MainQuest.CurrentMainQuestRouteId = 1
	}
	// The season is the one the current route belongs to. The other seasons'
	// routes are found again from the quests cleared (questflow's SeasonRoutesFor).
	for _, r := range rows[struct{ MainQuestSeasonId, MainQuestRouteId int32 }](c, "IUserMainQuestSeasonRoute") {
		if r.MainQuestRouteId == u.MainQuest.CurrentMainQuestRouteId {
			u.MainQuest.MainQuestSeasonId = r.MainQuestSeasonId
		}
	}

	u.EventQuest = one[store.EventQuestState](c, "IUserEventQuestProgressStatus")
	u.ExtraQuest = one[store.ExtraQuestState](c, "IUserExtraQuestProgressStatus")
	u.SideStoryActiveProgress = one[store.SideStoryActiveProgress](c, "IUserSideStoryQuestSceneProgressStatus")
	for _, r := range rows[struct {
		SideStoryQuestId int32
		store.SideStoryQuestProgress
	}](c, "IUserSideStoryQuest") {
		u.SideStoryQuests[r.SideStoryQuestId] = r.SideStoryQuestProgress
	}
	for _, r := range rows[struct {
		QuestId int32
		store.QuestLimitContentStatus
	}](c, "IUserQuestLimitContentStatus") {
		u.QuestLimitContentStatus[r.QuestId] = r.QuestLimitContentStatus
	}

	for _, q := range rows[store.UserQuestState](c, "IUserQuest") {
		// The game has no such field: a cleared quest has paid its first-clear
		// reward, and without this a replay would pay it again.
		q.IsRewardGranted = q.ClearCount > 0
		u.Quests[q.QuestId] = q
	}
	for _, m := range rows[store.UserQuestMissionState](c, "IUserQuestMission") {
		u.QuestMissions[store.QuestMissionKey{QuestId: m.QuestId, QuestMissionId: m.QuestMissionId}] = m
	}
	for _, m := range rows[store.UserMissionState](c, "IUserMission") {
		u.Missions[m.MissionId] = m
	}
	u.QuestAutoOrbit = one[store.QuestAutoOrbitState](c, "IUserQuestAutoOrbit")

	for _, r := range rows[store.TowerAccumulationRewardState](c, "IUserEventQuestTowerAccumulationReward") {
		u.TowerAccumulationRewards[r.EventQuestChapterId] = r
	}
	for _, r := range rows[store.LabyrinthSeasonState](c, "IUserEventQuestLabyrinthSeason") {
		u.LabyrinthSeasons[r.EventQuestChapterId] = r
		// The climb goes on in the season open when the board is next opened.
		if r.LastJoinSeasonNumber != 0 {
			if u.Ext.ImportedLabyrinths == nil {
				u.Ext.ImportedLabyrinths = map[int32]bool{}
			}
			u.Ext.ImportedLabyrinths[r.EventQuestChapterId] = true
		}
	}
	for _, r := range rows[store.LabyrinthStageState](c, "IUserEventQuestLabyrinthStage") {
		u.LabyrinthStages[store.LabyrinthStageKey{EventQuestChapterId: r.EventQuestChapterId, StageOrder: r.StageOrder}] = r
	}
	u.GuerrillaFreeOpen = one[store.GuerrillaFreeOpenState](c, "IUserEventQuestGuerrillaFreeOpen")
	u.PortalCageStatus = one[store.PortalCageStatusState](c, "IUserPortalCageStatus")
	u.Explore = one[store.ExploreState](c, "IUserExplore")
	for _, r := range rows[store.ExploreScoreState](c, "IUserExploreScore") {
		u.ExploreScores[r.ExploreId] = r
	}
}

func (c *converter) bigHunt(u *store.UserState) {
	u.BigHuntProgress = one[store.BigHuntProgress](c, "IUserBigHuntProgressStatus")
	for _, r := range rows[struct {
		BigHuntBossId int32
		store.BigHuntMaxScore
	}](c, "IUserBigHuntMaxScore") {
		u.BigHuntMaxScores[r.BigHuntBossId] = r.BigHuntMaxScore
	}
	for _, r := range rows[struct {
		BigHuntBossQuestId int32
		store.BigHuntStatus
	}](c, "IUserBigHuntStatus") {
		u.BigHuntStatuses[r.BigHuntBossQuestId] = r.BigHuntStatus
	}
	for _, r := range rows[struct {
		BigHuntScheduleId, BigHuntBossId int32
		store.BigHuntScheduleMaxScore
	}](c, "IUserBigHuntScheduleMaxScore") {
		u.BigHuntScheduleMaxScores[store.BigHuntScheduleScoreKey{BigHuntScheduleId: r.BigHuntScheduleId, BigHuntBossId: r.BigHuntBossId}] = r.BigHuntScheduleMaxScore
	}
	// The official week keys are already the game's GMT-8 weeks (gametime.WeeklyVersion).
	for _, r := range rows[struct {
		BigHuntWeeklyVersion int64
		AttributeType        int32
		store.BigHuntWeeklyMaxScore
	}](c, "IUserBigHuntWeeklyMaxScore") {
		u.BigHuntWeeklyMaxScores[store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: r.BigHuntWeeklyVersion, AttributeType: r.AttributeType}] = r.BigHuntWeeklyMaxScore
	}
	for _, r := range rows[struct {
		BigHuntWeeklyVersion int64
		store.BigHuntWeeklyStatus
	}](c, "IUserBigHuntWeeklyStatus") {
		u.BigHuntWeeklyStatuses[r.BigHuntWeeklyVersion] = r.BigHuntWeeklyStatus
	}
	// The last schedule's and week's scores count for the ones open at the first request.
	u.Ext.ImportedBigHunt = len(u.BigHuntScheduleMaxScores) > 0 || len(u.BigHuntWeeklyMaxScores) > 0
}

func (c *converter) collection(u *store.UserState) {
	for _, r := range rows[store.CharacterState](c, "IUserCharacter") {
		u.Characters[r.CharacterId] = r
	}
	for _, r := range rows[store.CharacterRebirthState](c, "IUserCharacterRebirth") {
		u.CharacterRebirths[r.CharacterId] = r
	}
	for _, r := range rows[store.CharacterBoardState](c, "IUserCharacterBoard") {
		u.CharacterBoards[r.CharacterBoardId] = r
	}
	for _, r := range rows[store.CharacterBoardAbilityState](c, "IUserCharacterBoardAbility") {
		u.CharacterBoardAbilities[store.CharacterBoardAbilityKey{CharacterId: r.CharacterId, AbilityId: r.AbilityId}] = r
	}
	for _, r := range rows[store.CharacterBoardStatusUpState](c, "IUserCharacterBoardStatusUp") {
		u.CharacterBoardStatusUps[store.CharacterBoardStatusUpKey{CharacterId: r.CharacterId, StatusCalculationType: r.StatusCalculationType}] = r
	}

	for _, r := range rows[store.CostumeState](c, "IUserCostume") {
		u.Costumes[r.UserCostumeUuid] = r
	}
	for _, r := range rows[store.CostumeActiveSkillState](c, "IUserCostumeActiveSkill") {
		u.CostumeActiveSkills[r.UserCostumeUuid] = r
	}
	for _, r := range rows[store.CostumeAwakenStatusUpState](c, "IUserCostumeAwakenStatusUp") {
		u.CostumeAwakenStatusUps[store.CostumeAwakenStatusKey{UserCostumeUuid: r.UserCostumeUuid, StatusCalculationType: r.StatusCalculationType}] = r
	}
	for _, r := range rows[store.CostumeLotteryEffectState](c, "IUserCostumeLotteryEffect") {
		u.CostumeLotteryEffects[store.CostumeLotteryEffectKey{UserCostumeUuid: r.UserCostumeUuid, SlotNumber: r.SlotNumber}] = r
		// The game has no count of unlocked slots: a slot with an effect is unlocked.
		if costume, ok := u.Costumes[r.UserCostumeUuid]; ok && costume.CostumeLotteryEffectUnlockedSlotCount < r.SlotNumber {
			costume.CostumeLotteryEffectUnlockedSlotCount = r.SlotNumber
			u.Costumes[r.UserCostumeUuid] = costume
		}
	}
	for _, r := range rows[store.CostumeLotteryEffectPendingState](c, "IUserCostumeLotteryEffectPending") {
		u.CostumeLotteryEffectPending[r.UserCostumeUuid] = r
	}

	for _, r := range rows[store.WeaponState](c, "IUserWeapon") {
		u.Weapons[r.UserWeaponUuid] = r
	}
	for _, r := range rows[store.WeaponSkillState](c, "IUserWeaponSkill") {
		u.WeaponSkills[r.UserWeaponUuid] = append(u.WeaponSkills[r.UserWeaponUuid], r)
	}
	for _, r := range rows[store.WeaponAbilityState](c, "IUserWeaponAbility") {
		u.WeaponAbilities[r.UserWeaponUuid] = append(u.WeaponAbilities[r.UserWeaponUuid], r)
	}
	for uuid, skills := range u.WeaponSkills {
		sort.Slice(skills, func(i, j int) bool { return skills[i].SlotNumber < skills[j].SlotNumber })
		u.WeaponSkills[uuid] = skills
	}
	for uuid, abilities := range u.WeaponAbilities {
		sort.Slice(abilities, func(i, j int) bool { return abilities[i].SlotNumber < abilities[j].SlotNumber })
		u.WeaponAbilities[uuid] = abilities
	}
	for _, r := range rows[store.WeaponAwakenState](c, "IUserWeaponAwaken") {
		u.WeaponAwakens[r.UserWeaponUuid] = r
	}
	for _, r := range rows[store.WeaponStoryState](c, "IUserWeaponStory") {
		u.WeaponStories[r.WeaponId] = r
	}
	for _, r := range rows[store.WeaponNoteState](c, "IUserWeaponNote") {
		u.WeaponNotes[r.WeaponId] = r
	}

	for _, r := range rows[store.CompanionState](c, "IUserCompanion") {
		u.Companions[r.UserCompanionUuid] = r
	}
	for _, r := range rows[store.ThoughtState](c, "IUserThought") {
		u.Thoughts[r.UserThoughtUuid] = r
	}

	for _, r := range rows[store.PartsState](c, "IUserParts") {
		u.Parts[r.UserPartsUuid] = r
	}
	for _, r := range rows[store.PartsStatusSubState](c, "IUserPartsStatusSub") {
		u.PartsStatusSubs[store.PartsStatusSubKey{UserPartsUuid: r.UserPartsUuid, StatusIndex: r.StatusIndex}] = r
	}
	for _, r := range rows[store.PartsGroupNoteState](c, "IUserPartsGroupNote") {
		u.PartsGroupNotes[r.PartsGroupId] = r
	}
	for _, r := range rows[store.PartsPresetState](c, "IUserPartsPreset") {
		u.PartsPresets[r.UserPartsPresetNumber] = r
	}
	for _, r := range rows[store.PartsPresetTagState](c, "IUserPartsPresetTag") {
		u.PartsPresetTags[r.UserPartsPresetTagNumber] = r
	}
}

func (c *converter) decks(u *store.UserState) {
	for _, r := range rows[store.DeckCharacterState](c, "IUserDeckCharacter") {
		u.DeckCharacters[r.UserDeckCharacterUuid] = r
	}
	for _, r := range rows[struct {
		UserDeckCharacterUuid string
		DressupCostumeId      int32
	}](c, "IUserDeckCharacterDressupCostume") {
		if dc, ok := u.DeckCharacters[r.UserDeckCharacterUuid]; ok {
			dc.DressupCostumeId = r.DressupCostumeId
			u.DeckCharacters[r.UserDeckCharacterUuid] = dc
		}
	}
	for _, r := range rows[store.DeckState](c, "IUserDeck") {
		u.Decks[store.DeckKey{DeckType: r.DeckType, UserDeckNumber: r.UserDeckNumber}] = r
	}
	for _, r := range rows[store.TripleDeckState](c, "IUserTripleDeck") {
		u.TripleDecks[store.DeckKey{DeckType: r.DeckType, UserDeckNumber: r.UserDeckNumber}] = r
	}
	for _, r := range rows[store.DeckTypeNoteState](c, "IUserDeckTypeNote") {
		u.DeckTypeNotes[r.DeckType] = r
	}

	// A save lists a deck character's sub weapons and memoirs in slot order.
	type slot struct {
		UserDeckCharacterUuid string
		Uuid                  string
		SortOrder             int32
	}
	inOrder := func(slots []slot) map[string][]string {
		sort.SliceStable(slots, func(i, j int) bool { return slots[i].SortOrder < slots[j].SortOrder })
		out := map[string][]string{}
		for _, s := range slots {
			out[s.UserDeckCharacterUuid] = append(out[s.UserDeckCharacterUuid], s.Uuid)
		}
		return out
	}
	var weapons, parts []slot
	for _, r := range rows[struct {
		UserDeckCharacterUuid, UserWeaponUuid string
		SortOrder                             int32
	}](c, "IUserDeckSubWeaponGroup") {
		weapons = append(weapons, slot{r.UserDeckCharacterUuid, r.UserWeaponUuid, r.SortOrder})
	}
	for _, r := range rows[struct {
		UserDeckCharacterUuid, UserPartsUuid string
		SortOrder                            int32
	}](c, "IUserDeckPartsGroup") {
		parts = append(parts, slot{r.UserDeckCharacterUuid, r.UserPartsUuid, r.SortOrder})
	}
	u.DeckSubWeapons, u.DeckParts = inOrder(weapons), inOrder(parts)

	for _, r := range rows[store.LimitContentRestricted](c, "IUserDeckLimitContentRestricted") {
		u.Ext.Quest.LimitContentRestricted = append(u.Ext.Quest.LimitContentRestricted, r)
	}
}

func (c *converter) items(u *store.UserState) {
	// A save keeps how many of each item the player has, not when the first came.
	for _, r := range rows[struct{ ConsumableItemId, Count int32 }](c, "IUserConsumableItem") {
		u.ConsumableItems[r.ConsumableItemId] = r.Count
	}
	for _, r := range rows[struct{ MaterialId, Count int32 }](c, "IUserMaterial") {
		u.Materials[r.MaterialId] = r.Count
	}
	for _, r := range rows[struct{ ImportantItemId, Count int32 }](c, "IUserImportantItem") {
		u.ImportantItems[r.ImportantItemId] = r.Count
	}
	for _, r := range rows[struct {
		PremiumItemId       int32
		AcquisitionDatetime int64
	}](c, "IUserPremiumItem") {
		u.PremiumItems[r.PremiumItemId] = r.AcquisitionDatetime
	}
	for _, r := range rows[store.AutoSaleSettingState](c, "IUserAutoSaleSettingDetail") {
		u.AutoSaleSettings[r.PossessionAutoSaleItemType] = r
	}
	for _, r := range rows[store.UserShopItemState](c, "IUserShopItem") {
		u.ShopItems[r.ShopItemId] = r
	}
	u.ShopReplaceable = one[store.UserShopReplaceableState](c, "IUserShopReplaceable")
	for _, r := range rows[store.UserShopReplaceableLineupState](c, "IUserShopReplaceableLineup") {
		u.ShopReplaceableLineup[r.SlotNumber] = r
	}
}

// records are the things a player has seen or been given once.
func (c *converter) records(u *store.UserState) {
	for _, r := range rows[struct{ NaviCutInId int32 }](c, "IUserNaviCutIn") {
		u.NaviCutInPlayed[r.NaviCutInId] = true
	}
	for _, r := range rows[struct{ DokanId int32 }](c, "IUserDokan") {
		u.DokanConfirmed[r.DokanId] = true
	}
	for _, r := range rows[struct {
		MovieId              int32
		LatestViewedDatetime int64
	}](c, "IUserMovie") {
		u.ViewedMovies[r.MovieId] = r.LatestViewedDatetime
	}
	for _, r := range rows[struct {
		ContentsStoryId int32
		PlayDatetime    int64
	}](c, "IUserContentsStory") {
		u.ContentsStories[r.ContentsStoryId] = r.PlayDatetime
	}
	for _, r := range rows[struct {
		OmikujiId          int32
		LatestDrawDatetime int64
	}](c, "IUserOmikuji") {
		u.DrawnOmikuji[r.OmikujiId] = r.LatestDrawDatetime
	}
	for _, r := range rows[store.CageOrnamentRewardState](c, "IUserCageOrnamentReward") {
		u.CageOrnamentRewards[r.CageOrnamentId] = r
	}
}

func (c *converter) gimmicks(u *store.UserState) {
	type sequence struct{ GimmickSequenceScheduleId, GimmickSequenceId int32 }
	type gimmick struct{ GimmickSequenceScheduleId, GimmickSequenceId, GimmickId int32 }
	key := func(g gimmick) store.GimmickKey {
		return store.GimmickKey{GimmickSequenceScheduleId: g.GimmickSequenceScheduleId, GimmickSequenceId: g.GimmickSequenceId, GimmickId: g.GimmickId}
	}
	for _, r := range rows[struct {
		gimmick
		IsGimmickCleared bool
		StartDatetime    int64
		LatestVersion    int64
	}](c, "IUserGimmick") {
		u.Gimmick.Progress[key(r.gimmick)] = store.GimmickProgressState{Key: key(r.gimmick),
			IsGimmickCleared: r.IsGimmickCleared, StartDatetime: r.StartDatetime, LatestVersion: r.LatestVersion}
	}
	for _, r := range rows[struct {
		gimmick
		GimmickOrnamentIndex int32
		ProgressValueBit     int32
		BaseDatetime         int64
		LatestVersion        int64
	}](c, "IUserGimmickOrnamentProgress") {
		k := store.GimmickOrnamentKey{GimmickSequenceScheduleId: r.GimmickSequenceScheduleId, GimmickSequenceId: r.GimmickSequenceId,
			GimmickId: r.GimmickId, GimmickOrnamentIndex: r.GimmickOrnamentIndex}
		u.Gimmick.OrnamentProgress[k] = store.GimmickOrnamentProgressState{Key: k,
			ProgressValueBit: r.ProgressValueBit, BaseDatetime: r.BaseDatetime, LatestVersion: r.LatestVersion}
	}
	for _, r := range rows[struct {
		sequence
		IsGimmickSequenceCleared bool
		ClearDatetime            int64
		LatestVersion            int64
	}](c, "IUserGimmickSequence") {
		k := store.GimmickSequenceKey{GimmickSequenceScheduleId: r.GimmickSequenceScheduleId, GimmickSequenceId: r.GimmickSequenceId}
		u.Gimmick.Sequences[k] = store.GimmickSequenceState{Key: k,
			IsGimmickSequenceCleared: r.IsGimmickSequenceCleared, ClearDatetime: r.ClearDatetime, LatestVersion: r.LatestVersion}
	}
	for _, r := range rows[struct {
		gimmick
		IsUnlocked    bool
		LatestVersion int64
	}](c, "IUserGimmickUnlock") {
		u.Gimmick.Unlocks[key(r.gimmick)] = store.GimmickUnlockState{Key: key(r.gimmick), IsUnlocked: r.IsUnlocked, LatestVersion: r.LatestVersion}
	}
}

// extension reads the tables a save keeps in store.ExtState.
func (c *converter) extension(u *store.UserState) {
	e := &u.Ext
	// The dump's day and week keys are the game's own; nothing to move (store.UpgradeTimeKeys).
	e.TimeKeysVersion = 1

	for _, r := range rows[store.MissionPassPointState](c, "IUserMissionPassPoint") {
		e.MissionPass[r.MissionPassId] = r
	}
	e.DailyGroupReward = one[store.DailyGroupRewardState](c, "IUserEventQuestDailyGroupCompleteReward")
	for _, r := range rows[store.SceneChoiceState](c, "IUserQuestSceneChoice") {
		e.SceneChoices[r.QuestSceneChoiceGroupingId] = r
	}
	for _, r := range rows[struct {
		QuestSceneChoiceEffectId int32
		ChoiceDatetime           int64
	}](c, "IUserQuestSceneChoiceHistory") {
		e.SceneChoiceHistory[r.QuestSceneChoiceEffectId] = r.ChoiceDatetime
	}
	// The level bonuses the player has seen. LastReleasedBonusLevel follows
	// from the costume's level, but for a costume the player no longer has:
	// the game went on counting its bonus, so that level is kept.
	owned := map[int32]bool{}
	for _, costume := range u.Costumes {
		owned[costume.CostumeId] = true
	}
	for _, r := range rows[struct{ CostumeId, LastReleasedBonusLevel, ConfirmedBonusLevel int32 }](c, "IUserCostumeLevelBonusReleaseStatus") {
		e.LevelBonusConfirmed[r.CostumeId] = r.ConfirmedBonusLevel
		if !owned[r.CostumeId] && r.LastReleasedBonusLevel > 0 {
			if e.LevelBonusKept == nil {
				e.LevelBonusKept = map[int32]int32{}
			}
			e.LevelBonusKept[r.CostumeId] = r.LastReleasedBonusLevel
		}
	}
	// Replay-flow rewards pay once: the groups already paid.
	for _, r := range rows[struct {
		QuestReplayFlowRewardGroupId int32
		ReceiveDatetime              int64
	}](c, "IUserQuestReplayFlowRewardGroup") {
		if e.ReplayFlowRewards == nil {
			e.ReplayFlowRewards = map[int32]int64{}
		}
		// An unset time still means paid.
		e.ReplayFlowRewards[r.QuestReplayFlowRewardGroupId] = max(r.ReceiveDatetime, 1)
	}
	e.AutoConverts = rows[store.AutoConvertState](c, "IUserPossessionAutoConvert")
	// The missions are the game's own count: the server takes them as they are.
	e.OfficialMissions = true
	for _, r := range rows[struct {
		CharacterViewerFieldId int32
		ReleaseDatetime        int64
	}](c, "IUserCharacterViewerField") {
		if e.CharacterViewerFields == nil {
			e.CharacterViewerFields = map[int32]int64{}
		}
		e.CharacterViewerFields[r.CharacterViewerFieldId] = r.ReleaseDatetime
	}
	// An offer opens once: one the player was shown stays used.
	limited := rows[struct {
		LimitedOpenTargetType, TargetId int32
		OpenDatetime, CloseDatetime     int64
	}](c, "IUserLimitedOpen")
	other := 0
	for _, r := range limited {
		if r.LimitedOpenTargetType != limitedOpenShopItemCell {
			other++
			continue
		}
		if e.LimitedOpens == nil {
			e.LimitedOpens = map[int32]store.LimitedOpenState{}
		}
		e.LimitedOpens[r.TargetId] = store.LimitedOpenState{Open: r.OpenDatetime, Close: r.CloseDatetime}
	}
	if other > 0 {
		c.report.Imported["IUserLimitedOpen"] -= other
		c.report.Skipped = append(c.report.Skipped, Skipped{Table: "IUserLimitedOpen", Rows: other, Why: "a save records limited offers only; these open by the game data"})
	}
	for _, r := range rows[struct {
		WebviewPanelMissionPageId int32
		RewardReceiveDatetime     int64
	}](c, "IUserWebviewPanelMission") {
		if e.PanelPagesImported == nil {
			e.PanelPagesImported = map[int32]int64{}
		}
		e.PanelPagesImported[r.WebviewPanelMissionPageId] = r.RewardReceiveDatetime
	}
	if r := rows[struct {
		BeginnerCampaignId       int32
		CampaignRegisterDatetime int64
	}](c, "IUserBeginnerCampaign"); len(r) > 0 {
		e.Beginner = store.CampaignJoinState{CampaignId: r[len(r)-1].BeginnerCampaignId, Datetime: r[len(r)-1].CampaignRegisterDatetime}
	}
	if r := rows[struct {
		ComebackCampaignId int32
		ComebackDatetime   int64
	}](c, "IUserComebackCampaign"); len(r) > 0 {
		e.Comeback = store.CampaignJoinState{CampaignId: r[len(r)-1].ComebackCampaignId, Datetime: r[len(r)-1].ComebackDatetime}
	}

	// The Arena: battle points, streak and past weeks. The dump has no points
	// for the week in play: the player starts the season open at the first
	// visit with the points their last week ended on (pvp's Sync).
	status := one[struct {
		StaminaMilliValue                   int32
		StaminaUpdateDatetime               int64
		LatestRewardReceivePvpSeasonId      int32
		LatestRewardReceivePvpWeeklyVersion int64
		WinStreakCount                      int32
		WinStreakCountUpdateDatetime        int64
		LatestVersion                       int64
	}](c, "IUserPvpStatus")
	e.Pvp.BattlePointMilli, e.Pvp.BattlePointUpdated = status.StaminaMilliValue, status.StaminaUpdateDatetime
	e.Pvp.RewardSeasonId, e.Pvp.RewardWeekVersion = status.LatestRewardReceivePvpSeasonId, status.LatestRewardReceivePvpWeeklyVersion
	e.Pvp.WinStreak, e.Pvp.WinStreakUpdated, e.Pvp.LatestVersion = status.WinStreakCount, status.WinStreakCountUpdateDatetime, status.LatestVersion
	e.Pvp.DefenseDeckNumber = one[struct{ UserDeckNumber int32 }](c, "IUserPvpDefenseDeck").UserDeckNumber
	for _, r := range rows[struct {
		PvpWeeklyVersion      int64
		PvpSeasonId, GroupId  int32
		FinalPoint, FinalRank int32
	}](c, "IUserPvpWeeklyResult") {
		e.Pvp.Weekly = append(e.Pvp.Weekly, store.PvpWeeklyResult{WeekVersion: r.PvpWeeklyVersion, SeasonId: r.PvpSeasonId,
			GroupId: r.GroupId, FinalPoint: r.FinalPoint, FinalRank: r.FinalRank})
	}
	sort.Slice(e.Pvp.Weekly, func(i, j int) bool { return e.Pvp.Weekly[i].WeekVersion < e.Pvp.Weekly[j].WeekVersion })
	if n := len(e.Pvp.Weekly); n > 0 {
		e.Pvp.Point = e.Pvp.Weekly[n-1].FinalPoint
	}
}
