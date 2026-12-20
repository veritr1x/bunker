package userdump

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strings"
	"testing"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/internal/userdata"
)

// Tables the game data decides: compared only with BUNKER_TEST_MASTER naming
// the original master data the dump's account played on. The last three are
// the ones a save does not keep at all, rebuilt whole from the game data.
var needsGameData = map[string]bool{
	"IUserMainQuestSeasonRoute":           true, // the routes of the quests cleared
	"IUserCostumeLevelBonusReleaseStatus": true, // the bonus levels of each costume
	"IUserWebviewPanelMission":            true, // the Anecdotes' pages
	"IUserEventQuestLabyrinthSeason":      true, // sent only with the labyrinth's seasons loaded
	"IUserEventQuestLabyrinthStage":       true,
	"IUserCharacterCostumeLevelBonus":     true,
	"IUserCostumeLotteryEffectAbility":    true,
	"IUserCostumeLotteryEffectStatusUp":   true,
}

// With everything open the server sends every offer's sale period, not the player's.
const neverCompared = "IUserLimitedOpen"

// Fields the server sends differently from the dump, by design.
var differs = map[string][]string{
	// A save counts items; it does not keep when the first one came.
	"IUserConsumableItem": {"firstAcquisitionDatetime", "latestVersion"},
	"IUserMaterial":       {"firstAcquisitionDatetime", "latestVersion"},
	"IUserImportantItem":  {"firstAcquisitionDatetime", "latestVersion"},
	// Seen or not, without the time.
	"IUserNaviCutIn": {"playDatetime", "latestVersion"},
	"IUserDokan":     {"displayDatetime", "latestVersion"},
	// Rows a save keeps without a version of their own.
	"IUserMovie":                       {"latestVersion"},
	"IUserContentsStory":               {"latestVersion"},
	"IUserOmikuji":                     {"latestVersion"},
	"IUserPremiumItem":                 {"latestVersion"},
	"IUserWeaponSkill":                 {"latestVersion"},
	"IUserWeaponAbility":               {"latestVersion"},
	"IUserDeckSubWeaponGroup":          {"latestVersion"},
	"IUserDeckPartsGroup":              {"latestVersion"},
	"IUserDeckCharacterDressupCostume": {"latestVersion"},
	"IUserAutoSaleSettingDetail":       {"latestVersion"},
	"IUserQuestSceneChoiceHistory":     {"latestVersion"},
	"IUserCharacterViewerField":        {"latestVersion"},
	"IUserPvpWeeklyResult":             {"latestVersion"},
	"IUserPvpDefenseDeck":              {"latestVersion"},
	// A replay-flow reward's version is when it was paid.
	"IUserQuestReplayFlowRewardGroup": {"latestVersion"},
	// Versions the server makes up for rows it works out.
	"IUserMainQuestSeasonRoute":           {"latestVersion"},
	"IUserCostumeLevelBonusReleaseStatus": {"latestVersion"},
	"IUserWebviewPanelMission":            {"latestVersion"},
	"IUserCharacterCostumeLevelBonus":     {"latestVersion"},
	"IUserCostumeLotteryEffectAbility":    {"latestVersion"},
	"IUserCostumeLotteryEffectStatusUp":   {"latestVersion"},
	// One version for the main quest's tables.
	"IUserMainQuestFlowStatus":       {"latestVersion"},
	"IUserMainQuestMainFlowStatus":   {"latestVersion"},
	"IUserMainQuestReplayFlowStatus": {"latestVersion"},
	// The player is renumbered (PlayerID).
	"IUser": {"playerId"},
}

// account is what the comparison knows of the dump's player and the game data.
type account struct {
	weapons, costumes map[string]bool // ids the player has
	shown             map[string]bool // missions and quest missions the server sends as cleared
}

// What the server holds back or adds, by design: only the dump's rows that
// pass are looked for (sends), and rows beyond the dump's are expected (adds).
var sends = map[string]func(row map[string]string, a account) bool{
	// Stories of the weapons the player still has; the save keeps the rest.
	"IUserWeaponStory": func(row map[string]string, a account) bool { return a.weapons[row["weaponId"]] },
	// Nothing while no auto-orbit is running.
	"IUserQuestAutoOrbit": func(row map[string]string, _ account) bool { return row["maxAutoOrbitCount"] != "0" },
	// Only the level bonus rows that add something.
	"IUserCharacterCostumeLevelBonus": func(row map[string]string, _ account) bool { return row["statusCalculationType"] == "1" },
	// The hidden stories' conditions are sent as met (userdata's projectedMissions).
	"IUserMission": func(row map[string]string, a account) bool { return !a.shown["m"+row["missionId"]] },
	"IUserQuestMission": func(row map[string]string, a account) bool {
		return !a.shown["q"+row["questId"]+":"+row["questMissionId"]]
	},
}

// Sent beyond the dump's rows: a tower's claimed rewards under each of its
// earlier runs' chapters, every labyrinth stage and gimmick the game data
// has, and the hidden stories' conditions.
var adds = map[string]bool{
	"IUserEventQuestTowerAccumulationReward": true,
	"IUserEventQuestLabyrinthStage":          true,
	"IUserGimmick":                           true,
	"IUserGimmickOrnamentProgress":           true,
	"IUserMission":                           true,
	"IUserQuestMission":                      true,
}

var keyField = regexp.MustCompile(`(Id|Uuid|Number|Type|Index|Order|WeeklyVersion)$`)

// tableRows decodes a table's rows with their keys in the server's spelling
// (lower first letter), without the user id.
func tableRows(t *testing.T, table string, raw []byte, official bool) []map[string]string {
	t.Helper()
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	var rows []map[string]any
	if err := decoder.Decode(&rows); err != nil {
		t.Fatalf("%s: %v", table, err)
	}
	out := make([]map[string]string, 0, len(rows))
	for _, row := range rows {
		fields := map[string]string{}
		for name, value := range row {
			name = strings.ToLower(name[:1]) + name[1:]
			if name == "userId" {
				continue
			}
			text := fmt.Sprint(value)
			if official && strings.HasSuffix(name, "Datetime") && text == fmt.Sprint(unsetTime) {
				text = "0"
			}
			fields[name] = text
		}
		out = append(out, fields)
	}
	return out
}

func rowKey(row map[string]string, skip map[string]bool) string {
	names := make([]string, 0, len(row))
	for name := range row {
		if keyField.MatchString(name) && !skip[name] {
			names = append(names, name)
		}
	}
	sort.Strings(names)
	var key strings.Builder
	for _, name := range names {
		key.WriteString(name + "=" + row[name] + ";")
	}
	return key.String()
}

// With BUNKER_USERDUMP naming a dump ZIP: the save made from it, read back and
// sent to the game as the server sends a save, is the dump again, table by
// table, but for the differences listed above. BUNKER_USERDUMP_SAVE keeps the
// save at that path. With BUNKER_TEST_MASTER too, the tables the game data
// decides are compared as well, and the save's first request is tracked: no
// mission whose reward the account had taken opens again.
func TestDumpRoundTrip(t *testing.T) {
	source := os.Getenv("BUNKER_USERDUMP")
	if source == "" {
		t.Skip("set BUNKER_USERDUMP to a dump ZIP to compare it with the save made from it")
	}
	var catalog *missions.Catalog
	if master := os.Getenv("BUNKER_TEST_MASTER"); master != "" {
		holder, err := runtime.NewHolder(master)
		if err != nil {
			t.Fatal(err)
		}
		missions.SetHolder(holder)
		catalog = missions.Current()
		previous := userdata.PanelPagesDone
		if catalog.Panels != nil {
			userdata.PanelPagesDone = catalog.Panels.PagesDone
		}
		t.Cleanup(func() { missions.SetHolder(nil); userdata.PanelPagesDone = previous })
	}
	tables, err := ReadFile(source)
	if err != nil || len(tables) == 0 {
		t.Fatalf("%d tables: %v", len(tables), err)
	}
	u, report, err := Convert(tables)
	if err != nil {
		t.Fatal(err)
	}
	save := os.Getenv("BUNKER_USERDUMP_SAVE")
	if save == "" {
		save = filepath.Join(t.TempDir(), "game.db")
	}
	if err := WriteSave(save, u); err != nil {
		t.Fatal(err)
	}
	db, err := database.Open(save)
	if err != nil {
		t.Fatal(err)
	}
	defer func() {
		database.Checkpoint(db)
		db.Close()
		os.Remove(save + "-wal")
		os.Remove(save + "-shm")
	}()
	loaded, err := sqlite.New(db, nil).LoadUser(PlayerID)
	if err != nil {
		t.Fatal(err)
	}

	left := map[string]bool{neverCompared: true}
	for _, s := range report.Skipped {
		left[s.Table] = !needsGameData[s.Table]
		t.Logf("left out %s (%d rows): %s", s.Table, s.Rows, s.Why)
	}
	names := make([]string, 0, len(tables))
	for name := range tables {
		names = append(names, name)
	}
	sort.Strings(names)
	owned := account{weapons: map[string]bool{}, costumes: map[string]bool{}, shown: map[string]bool{}}
	for _, row := range tableRows(t, "IUserWeapon", tables["IUserWeapon"], true) {
		owned.weapons[row["weaponId"]] = true
	}
	for _, row := range tableRows(t, "IUserCostume", tables["IUserCostume"], true) {
		owned.costumes[row["costumeId"]] = true
	}
	if catalog != nil {
		hidden := masterdata.LoadHiddenStoryRequirements()
		for _, id := range hidden.MissionIds {
			owned.shown[fmt.Sprintf("m%d", id)] = true
		}
		for _, key := range hidden.QuestMissions {
			owned.shown[fmt.Sprintf("q%d:%d", key.QuestId, key.QuestMissionId)] = true
		}
	}
	// What the server does not send back whole is in the save all the same.
	for name, same := range map[string]bool{
		"weapon stories":    reflect.DeepEqual(loaded.WeaponStories, u.WeaponStories),
		"labyrinth seasons": reflect.DeepEqual(loaded.LabyrinthSeasons, u.LabyrinthSeasons),
		"labyrinth stages":  reflect.DeepEqual(loaded.LabyrinthStages, u.LabyrinthStages),
		"auto-orbit":        loaded.QuestAutoOrbit.Equal(u.QuestAutoOrbit),
		"anecdote pages":    reflect.DeepEqual(loaded.Ext.PanelPagesImported, u.Ext.PanelPagesImported),
		"limited offers":    reflect.DeepEqual(loaded.Ext.LimitedOpens, u.Ext.LimitedOpens),
		"level bonuses":     reflect.DeepEqual(loaded.Ext.LevelBonusConfirmed, u.Ext.LevelBonusConfirmed),
	} {
		if !same {
			t.Errorf("%s changed in the save", name)
		}
	}
	compared, rowsCompared := 0, 0
	for _, table := range names {
		if left[table] || (needsGameData[table] && catalog == nil) {
			continue
		}
		want := tableRows(t, table, tables[table], true)
		if passes := sends[table]; passes != nil {
			kept := want[:0]
			for _, row := range want {
				if passes(row, owned) {
					kept = append(kept, row)
				}
			}
			want = kept
		}
		got := tableRows(t, table, []byte(userdata.ProjectTables(loaded, []string{table})[table]), false)
		skip := map[string]bool{}
		for _, name := range differs[table] {
			skip[name] = true
		}
		sent := map[string]map[string]string{}
		for _, row := range got {
			sent[rowKey(row, skip)] = row
		}
		if len(want) == 0 {
			// The server sends a row for some tables an account never touched.
			continue
		}
		compared++
		missing, wrong := 0, map[string]int{}
		for _, row := range want {
			rowsCompared++
			other, ok := sent[rowKey(row, skip)]
			if !ok {
				if missing++; missing <= 2 {
					t.Logf("%s: no row for %s", table, rowKey(row, skip))
				}
				continue
			}
			for name, value := range row {
				if !skip[name] && other[name] != value {
					if wrong[name]++; wrong[name] <= 2 {
						t.Logf("%s.%s: dump %s, save %q", table, name, value, other[name])
					}
				}
			}
		}
		if missing > 0 || len(wrong) > 0 || (len(got) != len(want) && !adds[table]) {
			t.Errorf("%s: %d rows in the dump, %d from the save, %d missing, fields that differ: %v", table, len(want), len(got), missing, wrong)
		}
	}
	t.Logf("%d tables and %d rows are the dump's again", compared, rowsCompared)
	if catalog != nil {
		firstRequest(t, catalog, loaded)
	}
}

// firstRequest tracks the save's first request, as the server does when the
// imported player signs in, and says what the missions made of it.
func firstRequest(t *testing.T, catalog *missions.Catalog, loaded store.UserState) {
	before, after := loaded, store.CloneUserState(loaded)
	catalog.Track(&before, &after, "", nil, gametime.NowMillis())
	changed, reopened, claimable, daily, recounted := 0, 0, 0, 0, 0
	for id, was := range loaded.Missions {
		now := after.Missions[id]
		if now.MissionProgressStatusType == was.MissionProgressStatusType && now.ProgressValue == was.ProgressValue {
			continue
		}
		changed++
		// The game counted the quest missions; the save's lifetime clears must not count them again.
		if m := catalog.ById[id]; m != nil && m.Rule.Kind == "quest" && !m.Daily() {
			recounted++
			t.Logf("mission %d: progress %d, now %d", id, was.ProgressValue, now.ProgressValue)
		}
		if was.MissionProgressStatusType == missions.StatusRewardReceived && now.MissionProgressStatusType != missions.StatusRewardReceived {
			// A daily mission starts over on a new day, as it should.
			if m := catalog.ById[id]; m != nil && m.Daily() {
				daily++
				continue
			}
			reopened++
			t.Logf("mission %d: reward taken, now status %d progress %d", id, now.MissionProgressStatusType, now.ProgressValue)
		}
		if was.MissionProgressStatusType == missions.StatusInProgress && now.MissionProgressStatusType == missions.StatusClear {
			claimable++
		}
	}
	t.Logf("first request: %d of %d missions changed, %d daily ones started over, %d became claimable, %d new, missions version %d",
		changed, len(loaded.Missions), daily, claimable, len(after.Missions)-len(loaded.Missions), after.Ext.MissionsVersion)
	if reopened > 0 {
		t.Errorf("%d missions whose reward was taken opened again", reopened)
	}
	if recounted > 0 || after.Ext.OfficialMissions {
		t.Errorf("%d quest missions were counted again from the save (still marked official: %v)", recounted, after.Ext.OfficialMissions)
	}
	// The play history starts from what the dump's missions and collection show.
	history := map[int32]int64{}
	for _, item := range catalog.PlayHistory(&after) {
		history[item.HistoryItemId] = item.Count
	}
	t.Logf("play history: %v", history)
	for _, id := range []int32{missions.HistoryChapterSummons, missions.HistoryItemShopPurchases, missions.HistoryExchangeTrades,
		missions.HistoryMissionsCompleted, missions.HistoryDaysLoggedIn, missions.HistoryCostumeEnhance, missions.HistoryCostumeSkill,
		missions.HistoryCostumeLimitBreak, missions.HistoryWeaponSkill, missions.HistoryWeaponEvolve, missions.HistoryWeaponLimitBreak} {
		if history[id] == 0 {
			t.Errorf("play history counter %d is empty", id)
		}
	}
	if len(after.Costumes) != len(loaded.Costumes) || len(after.Weapons) != len(loaded.Weapons) || len(after.Quests) != len(loaded.Quests) {
		t.Errorf("the first request changed what the player has")
	}
	// The Subjugation scores of the account's last schedule and week count for the ones open now.
	now := gametime.NowMillis()
	schedule, week := missions.BigHuntScheduleAt(now), gametime.WeeklyVersion(now)
	if after.Ext.ImportedBigHunt {
		t.Errorf("the Subjugation scores are still to be carried over")
	}
	for boss, best := range loaded.BigHuntMaxScores {
		carried := after.BigHuntScheduleMaxScores[store.BigHuntScheduleScoreKey{BigHuntScheduleId: schedule, BigHuntBossId: boss}].MaxScore
		if len(loaded.BigHuntScheduleMaxScores) > 0 && (carried == 0 || carried > best.MaxScore) {
			t.Errorf("boss %d: schedule %d has %d, the account's best is %d", boss, schedule, carried, best.MaxScore)
		}
	}
	weekly := 0
	for k, score := range after.BigHuntWeeklyMaxScores {
		if k.BigHuntWeeklyVersion == week && score.MaxScore > 0 {
			weekly++
		}
	}
	if len(loaded.BigHuntWeeklyMaxScores) > 0 && weekly == 0 {
		t.Errorf("this week has none of the account's weekly scores")
	}
	t.Logf("Subjugation: schedule %d and this week hold the account's scores for %d bosses and %d attributes", schedule, len(loaded.BigHuntMaxScores), weekly)
}
