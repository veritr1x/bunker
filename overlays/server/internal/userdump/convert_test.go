package userdump

import (
	"archive/zip"
	"bytes"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
)

// A small made-up dump with the shapes the converter has to change: one row
// per table that is not a plain copy.
var sample = map[string]string{
	"IUser": `[{"UserId": 1740000000000000001, "PlayerId": 326000000001, "OsType": 2, "PlatformType": 2,
		"UserRestrictionType": 1, "RegisterDatetime": 1627525248000, "GameStartDatetime": 1627525339000, "LatestVersion": 2}]`,
	"IUserStatus": `[{"UserId": 1740000000000000001, "Level": 349, "Exp": 193183177, "StaminaMilliValue": 999000,
		"StaminaUpdateDatetime": 1714453527000, "LatestVersion": 7}]`,
	"IUserProfile": `[{"UserId": 1740000000000000001, "Name": "Mama", "NameUpdateDatetime": 1627525340000, "Message": "hello",
		"MessageUpdateDatetime": 1627525341000, "FavoriteCostumeId": 10100, "FavoriteCostumeIdUpdateDatetime": 1627525342000, "LatestVersion": 3}]`,
	"IUserLoginBonus": `[
		{"UserId": 1740000000000000001, "LoginBonusId": 1, "CurrentPageNumber": 4, "CurrentStampNumber": 6, "LatestRewardReceiveDatetime": 1714400000000, "LatestVersion": 900},
		{"UserId": 1740000000000000001, "LoginBonusId": 22, "CurrentPageNumber": 1, "CurrentStampNumber": 7, "LatestRewardReceiveDatetime": 1640000000000, "LatestVersion": 8}]`,
	"IUserMainQuestFlowStatus":       `[{"UserId": 1740000000000000001, "CurrentQuestFlowType": 3, "LatestVersion": 1394}]`,
	"IUserMainQuestMainFlowStatus":   `[{"UserId": 1740000000000000001, "CurrentMainQuestRouteId": 4, "CurrentQuestSceneId": 2480, "HeadQuestSceneId": 2480, "IsReachedLastQuestScene": true, "LatestVersion": 1139}]`,
	"IUserMainQuestProgressStatus":   `[{"UserId": 1740000000000000001, "CurrentQuestSceneId": 0, "HeadQuestSceneId": 0, "CurrentQuestFlowType": 0, "LatestVersion": 4957}]`,
	"IUserMainQuestReplayFlowStatus": `[{"UserId": 1740000000000000001, "CurrentHeadQuestSceneId": 111, "CurrentQuestSceneId": 110, "LatestVersion": 923}]`,
	"IUserMainQuestSeasonRoute": `[
		{"UserId": 1740000000000000001, "MainQuestSeasonId": 2, "MainQuestRouteId": 2, "LatestVersion": 1},
		{"UserId": 1740000000000000001, "MainQuestSeasonId": 3, "MainQuestRouteId": 4, "LatestVersion": 1}]`,
	"IUserQuest": `[
		{"UserId": 1740000000000000001, "QuestId": 11, "QuestStateType": 2, "IsBattleOnly": false, "LatestStartDatetime": 1627600000000,
			"ClearCount": 3, "DailyClearCount": 1, "LastClearDatetime": 1627600100000, "ShortestClearFrames": 812, "LatestVersion": 5},
		{"UserId": 1740000000000000001, "QuestId": 12, "QuestStateType": 4, "IsBattleOnly": false, "LatestStartDatetime": 1627600200000,
			"ClearCount": 0, "DailyClearCount": 0, "LastClearDatetime": 28800000, "ShortestClearFrames": 0, "LatestVersion": 2}]`,
	"IUserCostume": `[{"UserId": 1740000000000000001, "UserCostumeUuid": "costume-a", "CostumeId": 10100, "LimitBreakCount": 4, "Level": 100,
		"Exp": 777, "HeadupDisplayViewId": 1, "AcquisitionDatetime": 1627525400000, "AwakenCount": 5, "LatestVersion": 40}]`,
	"IUserCostumeLotteryEffect": `[
		{"UserId": 1740000000000000001, "UserCostumeUuid": "costume-a", "SlotNumber": 2, "OddsNumber": 7, "LatestVersion": 2},
		{"UserId": 1740000000000000001, "UserCostumeUuid": "costume-a", "SlotNumber": 1, "OddsNumber": 3, "LatestVersion": 1}]`,
	"IUserCostumeLevelBonusReleaseStatus": `[
		{"UserId": 1740000000000000001, "CostumeId": 10100, "LastReleasedBonusLevel": 100, "ConfirmedBonusLevel": 90, "LatestVersion": 4},
		{"UserId": 1740000000000000001, "CostumeId": 10900, "LastReleasedBonusLevel": 70, "ConfirmedBonusLevel": 70, "LatestVersion": 3}]`,
	"IUserQuestReplayFlowRewardGroup": `[
		{"UserId": 1740000000000000001, "QuestReplayFlowRewardGroupId": 30001, "ReceiveDatetime": 1712679372000, "LatestVersion": 1},
		{"UserId": 1740000000000000001, "QuestReplayFlowRewardGroupId": 30002, "ReceiveDatetime": 28800000, "LatestVersion": 1}]`,
	"IUserPossessionAutoConvert": `[{"UserId": 1740000000000000001, "PossessionType": 5, "PossessionId": 501001, "FromCount": 10,
		"ToPossessionType": 5, "ToPossessionId": 322002, "ToCount": 1, "ConvertDatetime": 1714101550000, "LatestVersion": 91}]`,
	"IUserWeapon": `[{"UserId": 1740000000000000001, "UserWeaponUuid": "weapon-a", "WeaponId": 100001, "Level": 90, "Exp": 5, "LimitBreakCount": 4,
		"IsProtected": true, "AcquisitionDatetime": 1627525500000, "LatestVersion": 9}]`,
	"IUserWeaponSkill": `[
		{"UserId": 1740000000000000001, "UserWeaponUuid": "weapon-a", "SlotNumber": 2, "Level": 15, "LatestVersion": 1},
		{"UserId": 1740000000000000001, "UserWeaponUuid": "weapon-a", "SlotNumber": 1, "Level": 14, "LatestVersion": 1}]`,
	"IUserCharacterBoard": `[{"UserId": 1740000000000000001, "CharacterBoardId": 1001, "PanelReleaseBit1": 2147483647, "PanelReleaseBit2": -2147483648,
		"PanelReleaseBit3": 0, "PanelReleaseBit4": 0, "LatestVersion": 60}]`,
	"IUserDeckCharacter": `[{"UserId": 1740000000000000001, "UserDeckCharacterUuid": "dc-a", "UserCostumeUuid": "costume-a", "MainUserWeaponUuid": "weapon-a",
		"UserCompanionUuid": "", "Power": 123456, "UserThoughtUuid": "", "LatestVersion": 11}]`,
	"IUserDeckCharacterDressupCostume": `[{"UserId": 1740000000000000001, "UserDeckCharacterUuid": "dc-a", "DressupCostumeId": 10200, "LatestVersion": 1}]`,
	"IUserDeck": `[{"UserId": 1740000000000000001, "DeckType": 1, "UserDeckNumber": 2, "UserDeckCharacterUuid01": "dc-a", "UserDeckCharacterUuid02": "",
		"UserDeckCharacterUuid03": "", "Name": "Main", "Power": 123456, "LatestVersion": 12}]`,
	"IUserDeckSubWeaponGroup": `[
		{"UserId": 1740000000000000001, "UserDeckCharacterUuid": "dc-a", "UserWeaponUuid": "weapon-c", "SortOrder": 2, "LatestVersion": 1},
		{"UserId": 1740000000000000001, "UserDeckCharacterUuid": "dc-a", "UserWeaponUuid": "weapon-b", "SortOrder": 1, "LatestVersion": 1}]`,
	"IUserConsumableItem": `[{"UserId": 1740000000000000001, "ConsumableItemId": 1, "Count": 470360583, "FirstAcquisitionDatetime": 1627525300000, "LatestVersion": 99}]`,
	"IUserPartsStatusSub": `[{"UserId": 1740000000000000001, "UserPartsUuid": "parts-a", "StatusIndex": 4, "PartsStatusSubLotteryId": 12, "Level": 3,
		"StatusKindType": 2, "StatusCalculationType": 1, "StatusChangeValue": 480, "LatestVersion": 1}]`,
	"IUserGimmickSequence": `[{"UserId": 1740000000000000001, "GimmickSequenceScheduleId": 5, "GimmickSequenceId": 6, "IsGimmickSequenceCleared": false,
		"ClearDatetime": 28800000, "LatestVersion": 1}]`,
	"IUserBigHuntMaxScore":       `[{"UserId": 1740000000000000001, "BigHuntBossId": 5, "MaxScore": 26606095, "MaxScoreUpdateDatetime": 1700000000000, "LatestVersion": 3}]`,
	"IUserBigHuntWeeklyMaxScore": `[{"UserId": 1740000000000000001, "BigHuntWeeklyVersion": 1711353600000, "AttributeType": 2, "MaxScore": 9000000, "LatestVersion": 4}]`,
	"IUserLimitedOpen": `[
		{"UserId": 1740000000000000001, "LimitedOpenTargetType": 5, "TargetId": 140003, "OpenDatetime": 1627525300000, "CloseDatetime": 1627611700000, "LatestVersion": 1},
		{"UserId": 1740000000000000001, "LimitedOpenTargetType": 2, "TargetId": 42, "OpenDatetime": 1627525300000, "CloseDatetime": 1627611700000, "LatestVersion": 1}]`,
	"IUserWebviewPanelMission": `[{"UserId": 1740000000000000001, "WebviewPanelMissionPageId": 11, "RewardReceiveDatetime": 1711677779000, "LatestVersion": 1}]`,
	"IUserPvpStatus": `[{"UserId": 1740000000000000001, "StaminaMilliValue": 56004, "StaminaUpdateDatetime": 1705898796000, "LatestRewardReceivePvpSeasonId": 202038,
		"LatestRewardReceivePvpWeeklyVersion": 1708934400000, "WinStreakCount": 157, "WinStreakCountUpdateDatetime": 1705898662000, "LatestVersion": 10699}]`,
	"IUserPvpDefenseDeck": `[{"UserId": 1740000000000000001, "UserDeckNumber": 1, "LatestVersion": 4}]`,
	"IUserPvpWeeklyResult": `[
		{"UserId": 1740000000000000001, "PvpWeeklyVersion": 1708934400000, "PvpSeasonId": 202038, "GroupId": 3, "FinalPoint": 2100, "FinalRank": 12, "LatestVersion": 2},
		{"UserId": 1740000000000000001, "PvpWeeklyVersion": 1707724800000, "PvpSeasonId": 202037, "GroupId": 3, "FinalPoint": 2000, "FinalRank": 15, "LatestVersion": 1}]`,
	"IUserFacebook":                    `[{"UserId": 1740000000000000001, "FacebookId": 123, "LatestVersion": 1}]`,
	"IUserCostumeLotteryEffectAbility": `[{"UserId": 1740000000000000001, "UserCostumeUuid": "costume-a", "SlotNumber": 1, "AbilityId": 5, "AbilityLevel": 1, "LatestVersion": 1}]`,
	"IUserSomethingNew":                `[{"UserId": 1740000000000000001, "Value": 1}]`,
	"IUserApple":                       `[]`,
}

func sampleTables() Tables {
	tables := Tables{}
	for name, rows := range sample {
		tables[name] = []byte(rows)
	}
	return tables
}

func TestConvert(t *testing.T) {
	u, report, err := Convert(sampleTables())
	if err != nil {
		t.Fatal(err)
	}
	check := func(name string, got, want any) {
		t.Helper()
		if !reflect.DeepEqual(got, want) {
			t.Errorf("%s: got %+v, want %+v", name, got, want)
		}
	}

	// The player is numbered as Bunker numbers its own, and keeps the dump's dates.
	check("ids", []int64{u.UserId, u.PlayerId}, []int64{PlayerID, PlayerID})
	check("dates", []int64{u.RegisterDatetime, u.GameStartDatetime}, []int64{1627525248000, 1627525339000})
	check("status", u.Status, store.UserStatusState{Level: 349, Exp: 193183177, StaminaMilliValue: 999000, StaminaUpdateDatetime: 1714453527000, LatestVersion: 7})
	check("name", u.Profile.Name, "Mama")

	// The everyday login card stays the card; dated ones go beside it.
	check("everyday card", u.LoginBonus.CurrentStampNumber, int32(6))
	check("dated cards", u.Ext.EventLoginBonuses, map[int32]store.UserLoginBonusState{
		22: {LoginBonusId: 22, CurrentPageNumber: 1, CurrentStampNumber: 7, LatestRewardReceiveDatetime: 1640000000000, LatestVersion: 8}})

	// Four tables make the main quest, and the season is the current route's.
	check("main quest", u.MainQuest, store.MainQuestState{CurrentQuestFlowType: 3, CurrentMainQuestRouteId: 4, CurrentQuestSceneId: 2480,
		HeadQuestSceneId: 2480, IsReachedLastQuestScene: true, MainQuestSeasonId: 3, LatestVersion: 4957,
		ReplayFlowCurrentQuestSceneId: 110, ReplayFlowHeadQuestSceneId: 111})

	// A cleared quest has had its first-clear reward; an unset time is 0.
	check("cleared quest", u.Quests[11], store.UserQuestState{QuestId: 11, QuestStateType: model.UserQuestStateTypeCleared, LatestStartDatetime: 1627600000000,
		ClearCount: 3, DailyClearCount: 1, LastClearDatetime: 1627600100000, ShortestClearFrames: 812, IsRewardGranted: true, LatestVersion: 5})
	check("lost quest", u.Quests[12], store.UserQuestState{QuestId: 12, QuestStateType: model.UserQuestStateTypeChallenged, LatestStartDatetime: 1627600200000, LatestVersion: 2})
	check("unset sequence time", u.Gimmick.Sequences[store.GimmickSequenceKey{GimmickSequenceScheduleId: 5, GimmickSequenceId: 6}].ClearDatetime, int64(0))

	// Slots with an effect are unlocked; the seen level bonus is kept.
	check("lottery slots", u.Costumes["costume-a"].CostumeLotteryEffectUnlockedSlotCount, int32(2))
	check("lottery effect", u.CostumeLotteryEffects[store.CostumeLotteryEffectKey{UserCostumeUuid: "costume-a", SlotNumber: 2}].OddsNumber, int32(7))
	check("level bonus seen", u.Ext.LevelBonusConfirmed, map[int32]int32{10100: 90, 10900: 70})
	// A costume no longer held keeps the bonus level it had released.
	check("level bonus kept", u.Ext.LevelBonusKept, map[int32]int32{10900: 70})
	// A replay-flow reward paid stays paid, also without a time.
	check("replay rewards", u.Ext.ReplayFlowRewards, map[int32]int64{30001: 1712679372000, 30002: 1})
	check("conversions", u.Ext.AutoConverts, []store.AutoConvertState{{PossessionType: 5, PossessionId: 501001, FromCount: 10,
		ToPossessionType: 5, ToPossessionId: 322002, ToCount: 1, ConvertDatetime: 1714101550000, LatestVersion: 91}})
	// The missions are the game's count: the server is told not to count them again.
	check("official missions", []any{u.Ext.OfficialMissions, u.Ext.MissionsVersion}, []any{true, int32(0)})

	// Slot order, not file order.
	check("weapon skills", u.WeaponSkills["weapon-a"], []store.WeaponSkillState{
		{UserWeaponUuid: "weapon-a", SlotNumber: 1, Level: 14}, {UserWeaponUuid: "weapon-a", SlotNumber: 2, Level: 15}})
	check("sub weapons", u.DeckSubWeapons["dc-a"], []string{"weapon-b", "weapon-c"})
	check("dressup", u.DeckCharacters["dc-a"].DressupCostumeId, int32(10200))
	check("deck", u.Decks[store.DeckKey{DeckType: 1, UserDeckNumber: 2}].Name, "Main")

	check("panel bits", u.CharacterBoards[1001].PanelReleaseBit2, int32(-2147483648))
	check("gold", u.ConsumableItems[1], int32(470360583))
	check("memoir stat", u.PartsStatusSubs[store.PartsStatusSubKey{UserPartsUuid: "parts-a", StatusIndex: 4}].StatusChangeValue, int32(480))
	check("subjugation score", u.BigHuntMaxScores[5].MaxScore, int64(26606095))
	check("weekly score", u.BigHuntWeeklyMaxScores[store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: 1711353600000, AttributeType: 2}].MaxScore, int64(9000000))

	// Only limited offers are recorded; Anecdote pages keep their ids.
	check("limited offers", u.Ext.LimitedOpens, map[int32]store.LimitedOpenState{140003: {Open: 1627525300000, Close: 1627611700000}})
	check("anecdote pages", u.Ext.PanelPagesImported, map[int32]int64{11: 1711677779000})

	check("arena", []any{u.Ext.Pvp.BattlePointMilli, u.Ext.Pvp.BattlePointUpdated, u.Ext.Pvp.RewardSeasonId, u.Ext.Pvp.RewardWeekVersion,
		u.Ext.Pvp.WinStreak, u.Ext.Pvp.DefenseDeckNumber},
		[]any{int32(56004), int64(1705898796000), int32(202038), int64(1708934400000), int32(157), int32(1)})
	check("arena weeks, oldest first", u.Ext.Pvp.Weekly, []store.PvpWeeklyResult{
		{WeekVersion: 1707724800000, SeasonId: 202037, GroupId: 3, FinalPoint: 2000, FinalRank: 15},
		{WeekVersion: 1708934400000, SeasonId: 202038, GroupId: 3, FinalPoint: 2100, FinalRank: 12}})
	// The Arena starts where the last week ended, and the Subjugation scores wait for the first request.
	check("arena points", u.Ext.Pvp.Point, int32(2100))
	check("subjugation to carry", u.Ext.ImportedBigHunt, true)
	check("time keys", u.Ext.TimeKeysVersion, int32(1))
	check("facebook", u.FacebookId, int64(0))

	// What was left out is named; an empty table is not.
	check("left out", report.Skipped, []Skipped{
		{Table: "IUserCostumeLotteryEffectAbility", Rows: 1, Why: whyDerived},
		{Table: "IUserFacebook", Rows: 1, Why: whyAccount},
		{Table: "IUserLimitedOpen", Rows: 1, Why: "a save records limited offers only; these open by the game data"},
		{Table: "IUserSomethingNew", Rows: 1, Why: "not a table this build knows"},
	})
	check("rows read", []int{report.Imported["IUserQuest"], report.Imported["IUserLimitedOpen"]}, []int{2, 1})
}

func TestConvertRejects(t *testing.T) {
	for name, change := range map[string]func(Tables){
		"no player":   func(tables Tables) { delete(tables, "IUser") },
		"two players": func(tables Tables) { tables["IUser"] = []byte(`[{"UserId": 1}, {"UserId": 2}]`) },
		"two statuses": func(tables Tables) {
			tables["IUserStatus"] = []byte(`[{"Level": 1}, {"Level": 2}]`)
		},
		"a count too large to keep": func(tables Tables) {
			tables["IUserConsumableItem"] = []byte(`[{"ConsumableItemId": 1, "Count": 4294967296}]`)
		},
		"not rows":          func(tables Tables) { tables["IUserQuest"] = []byte(`{"QuestId": 1}`) },
		"a broken extra":    func(tables Tables) { tables["IUserSomethingNew"] = []byte(`[{`) },
		"text for a number": func(tables Tables) { tables["IUserCostume"] = []byte(`[{"CostumeId": "x"}]`) },
	} {
		tables := sampleTables()
		change(tables)
		if _, _, err := Convert(tables); err == nil {
			t.Errorf("%s: converted", name)
		}
	}
}

func TestFileTable(t *testing.T) {
	for name, want := range map[string]string{
		"EntityIUserCostumeTable.json":        "IUserCostume",
		"userdata/EntityIUserTable.json":      "IUser",
		`dump\EntityIUserQuestTable.json`:     "IUserQuest",
		"EntityMCostumeTable.json":            "",
		"EntityIUserCostumeTable.json.bak":    "",
		"game.db":                             "",
		"notes/EntityIUserCostumeTable.jsonl": "",
	} {
		if got, ok := FileTable(name); got != want || ok != (want != "") {
			t.Errorf("%s: %q, %v", name, got, ok)
		}
	}
}

func archive(t *testing.T, files map[string]string) *zip.Reader {
	t.Helper()
	var buffer bytes.Buffer
	w := zip.NewWriter(&buffer)
	for name, data := range files {
		part, err := w.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		part.Write([]byte(data))
	}
	w.Close()
	r, err := zip.NewReader(bytes.NewReader(buffer.Bytes()), int64(buffer.Len()))
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func TestReadArchive(t *testing.T) {
	tables, err := ReadArchive(archive(t, map[string]string{
		"dump/EntityIUserTable.json":        `[{"UserId": 1}]`,
		"dump/EntityIUserStatusTable.json":  `[]`,
		"dump/README.txt":                   "how this was made",
		"__MACOSX/EntityIUserGemTable.json": `[]`,
	}))
	if err != nil || len(tables) != 2 || string(tables["IUser"]) != `[{"UserId": 1}]` {
		t.Fatalf("%v, %v", tables, err)
	}
	if tables, err := ReadArchive(archive(t, map[string]string{"game.db": "SQLite format 3\x00"})); err != nil || len(tables) != 0 {
		t.Fatalf("a backup read as a dump: %v, %v", tables, err)
	}
	_, err = ReadArchive(archive(t, map[string]string{"a/EntityIUserTable.json": `[]`, "b/EntityIUserTable.json": `[]`}))
	if err == nil || !strings.Contains(err.Error(), "more than one") {
		t.Fatalf("two copies of a table: %v", err)
	}
}

// The save written is one the server reads back as the same player.
func TestWriteSave(t *testing.T) {
	u, _, err := Convert(sampleTables())
	if err != nil {
		t.Fatal(err)
	}
	name := filepath.Join(t.TempDir(), "game.db")
	if err := WriteSave(name, u); err != nil {
		t.Fatal(err)
	}
	if err := WriteSave(name, u); err == nil {
		t.Fatal("wrote over a save")
	}
	if left, _ := filepath.Glob(name + "-*"); len(left) != 0 {
		t.Fatalf("journals left beside the save: %v", left)
	}
	db, err := database.Open(name)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	var uuid string
	var players, score int64
	if err := db.QueryRow("SELECT COUNT(*), MAX(uuid) FROM users").Scan(&players, &uuid); err != nil || players != 1 || uuid != deviceID {
		t.Fatalf("players %d, device %q: %v", players, uuid, err)
	}
	// Written after the migration that rescales older saves' scores.
	if err := db.QueryRow("SELECT max_score FROM user_big_hunt_max_scores").Scan(&score); err != nil || score != 26606095 {
		t.Fatalf("score %d: %v", score, err)
	}
	loaded, err := sqlite.New(db, nil).LoadUser(PlayerID)
	if err != nil {
		t.Fatal(err)
	}
	for name, same := range map[string]bool{
		"quests":        reflect.DeepEqual(loaded.Quests, u.Quests),
		"costumes":      reflect.DeepEqual(loaded.Costumes, u.Costumes),
		"sub weapons":   reflect.DeepEqual(loaded.DeckSubWeapons, u.DeckSubWeapons),
		"memoir stats":  reflect.DeepEqual(loaded.PartsStatusSubs, u.PartsStatusSubs),
		"main quest":    loaded.MainQuest == u.MainQuest,
		"dated cards":   reflect.DeepEqual(loaded.Ext.EventLoginBonuses, u.Ext.EventLoginBonuses),
		"arena":         reflect.DeepEqual(loaded.Ext.Pvp, u.Ext.Pvp),
		"anecdotes":     reflect.DeepEqual(loaded.Ext.PanelPagesImported, u.Ext.PanelPagesImported),
		"limited offer": reflect.DeepEqual(loaded.Ext.LimitedOpens, u.Ext.LimitedOpens),
	} {
		if !same {
			t.Errorf("%s changed in the save", name)
		}
	}
}
