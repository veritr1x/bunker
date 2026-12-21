package missions

import (
	"testing"

	"lunar-tear/server/internal/store"
)

// A save made from an official dump (userdump): the game counted its missions.
func TestTrackTakesOfficialMissionsAsTheyAre(t *testing.T) {
	cat := storyTestCatalog()
	// 103 counts main story clears; 9001 had a rule this server once had wrong.
	cat.ruleChanges = map[int32]string{9001: "r2"}
	cat.ById[9001] = &Mission{EntityMMission: missionDefinition(9001, ruleCondition{1}, 3), Rule: Rule{Kind: "quest", Quest: &QuestFilter{Main: true}}}
	cat.Missions = append(cat.Missions, cat.ById[9001])
	cat.shopItemGroups = map[int32]int32{501: shopGroupExchange, 502: shopGroupExchange, 601: shopGroupItemShop, 701: 1}
	// 9100 counts ascensions.
	cat.ById[9100] = &Mission{EntityMMission: missionDefinition(9100, ruleCondition{2}, 100), Rule: Rule{Kind: "costume_limit_break"}}
	cat.Missions = append(cat.Missions, cat.ById[9100])

	save := func() store.UserState {
		u := store.UserState{
			// Forty lifetime clears of a main story battle.
			Quests: map[int32]store.UserQuestState{2: {QuestId: 2, ClearCount: 40}},
			Missions: map[int32]store.UserMissionState{
				103:  {MissionId: 103, ProgressValue: 2, MissionProgressStatusType: StatusInProgress},
				9001: {MissionId: 9001, ProgressValue: 1, MissionProgressStatusType: StatusInProgress},
				9100: {MissionId: 9100, ProgressValue: 37, MissionProgressStatusType: StatusInProgress},
			},
			Costumes: map[string]store.CostumeState{"a": {CostumeId: 1, LimitBreakCount: 4}, "b": {CostumeId: 2, LimitBreakCount: 2}},
			Weapons:  map[string]store.WeaponState{"w": {WeaponId: 1, LimitBreakCount: 3}},
			ShopItems: map[int32]store.UserShopItemState{
				501: {ShopItemId: 501, BoughtCount: 9}, 502: {ShopItemId: 502}, 601: {ShopItemId: 601, BoughtCount: 1}, 701: {ShopItemId: 701, BoughtCount: 4}},
		}
		u.Ext.EnsureMaps()
		return u
	}

	// Without the mark the first request counts the save's clears, and starts 9001 over.
	plain := save()
	before := store.CloneUserState(plain)
	cat.Track(&before, &plain, "", nil, 1000)
	if plain.Missions[103].MissionProgressStatusType != StatusClear {
		t.Fatalf("a save with no count of its own was not counted: %+v", plain.Missions[103])
	}

	u := save()
	u.Ext.OfficialMissions = true
	before = store.CloneUserState(u)
	cat.Track(&before, &u, "", nil, 1000)
	if got := u.Missions[103]; got.ProgressValue != 2 || got.MissionProgressStatusType != StatusInProgress {
		t.Errorf("the game's count was replaced by the save's lifetime clears: %+v", got)
	}
	if got := u.Missions[9001]; got.ProgressValue != 1 {
		t.Errorf("a mission started over for a rule the game never had wrong: %+v", got)
	}
	if u.Ext.OfficialMissions || u.Ext.MissionsVersion != trackVersion || u.Ext.MissionRuleRevisions[9001] != "r2" {
		t.Errorf("not taken over: official %v, version %d, revisions %v", u.Ext.OfficialMissions, u.Ext.MissionsVersion, u.Ext.MissionRuleRevisions)
	}
	if u.Ext.Equal(before.Ext) {
		t.Error("the change would not be saved")
	}
	// The play history starts from the missions' counts and the save itself.
	if got := cat.HistoryValue(&u, HistoryCostumeLimitBreak); got != 37 {
		t.Errorf("ascensions %d, want the mission's 37 (6 are on the costumes)", got)
	}
	if got := cat.HistoryValue(&u, HistoryWeaponLimitBreak); got != 3 {
		t.Errorf("weapon ascensions %d, want the 3 on the weapon", got)
	}
	// Two exchange items bought, one of them restocked since; one item shop item.
	if item, trades := cat.HistoryValue(&u, HistoryItemShopPurchases), cat.HistoryValue(&u, HistoryExchangeTrades); item != 1 || trades != 2 {
		t.Errorf("item shop purchases %d and exchange trades %d, want 1 and 2", item, trades)
	}
	// Later requests count as for any save.
	later := store.CloneUserState(u)
	cat.Track(&later, &u, "", nil, 2000)
	if got := u.Missions[103]; got.ProgressValue != 2 {
		t.Errorf("a later request counted the lifetime clears: %+v", got)
	}
}

// A character quest cleared after its mission's window closed, with the window
// open again: the mission is done, also on a save already taken over.
func TestClearedCharacterQuestsCompleteTheirMissions(t *testing.T) {
	for _, tc := range []struct {
		name     string
		official bool
		version  int32
	}{{"official dump", true, 0}, {"taken over before", false, 5}, {"plain save", false, 0}} {
		t.Run(tc.name, func(t *testing.T) {
			cat := &Catalog{places: map[int32][]questPlace{}, ById: map[int32]*Mission{}, ByKind: map[string][]*Mission{},
				chapterChars: map[int32][]int32{50: {1023}}}
			cat.places[11] = []questPlace{{EventChapter: 50, EventType: 6, Order: 1}}
			cat.places[12] = []questPlace{{EventChapter: 50, EventType: 6, Order: 2}}
			add := func(id, order int32) {
				m := &Mission{EntityMMission: missionDefinition(id, ruleCondition{1}, 1),
					Rule: Rule{Kind: "quest", Quest: &QuestFilter{EventTypes: []int32{6}, Characters: []int32{1023}, Order: order}}}
				cat.ById[id] = m
				cat.Missions = append(cat.Missions, m)
				cat.ByKind["quest"] = append(cat.ByKind["quest"], m)
			}
			add(7209, 1)
			add(7210, 2)
			u := store.UserState{
				Quests: map[int32]store.UserQuestState{11: {QuestId: 11, ClearCount: 1}},
				Missions: map[int32]store.UserMissionState{
					7209: {MissionId: 7209, MissionProgressStatusType: StatusInProgress},
					7210: {MissionId: 7210, MissionProgressStatusType: StatusInProgress},
				},
			}
			u.Ext.EnsureMaps()
			u.Ext.OfficialMissions, u.Ext.MissionsVersion = tc.official, tc.version
			before := store.CloneUserState(u)
			cat.Track(&before, &u, "/apb.api.user.UserService/GetUserData", nil, 1000)
			if got := u.Missions[7209]; got.MissionProgressStatusType != StatusClear || got.ProgressValue != 1 {
				t.Errorf("7209 = %+v, want cleared", got)
			}
			if got := u.Missions[7210]; got.MissionProgressStatusType != StatusInProgress {
				t.Errorf("7210 = %+v, want in progress (quest 12 not cleared)", got)
			}
		})
	}
}
