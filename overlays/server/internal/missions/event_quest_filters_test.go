package missions

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

func TestEventQuestDifficultyAndOldClears(t *testing.T) {
	rules, err := loadRules()
	if err != nil {
		t.Fatal(err)
	}
	const copiedQuest = 1_010_200_141
	cat := Catalog{
		places: map[int32][]questPlace{
			22:          {{MainChapter: 4, Difficulty: 1}},
			200121:      {{EventChapter: 505, Difficulty: 1, Rank: 1}},
			200131:      {{EventChapter: 505, Difficulty: 2, Rank: 1}},
			200141:      {{EventChapter: 505, Difficulty: 3, Rank: 1}},
			copiedQuest: {{EventChapter: 10_000_505, Difficulty: 3, Rank: 1}},
			201042:      {{EventChapter: 549, Difficulty: 4, Rank: 1}},
			201046:      {{EventChapter: 549, Difficulty: 4, Rank: 5}},
			201616:      {{EventChapter: 581, Difficulty: 4, Rank: 5}},
		},
		ById: map[int32]*Mission{}, ruleChanges: map[int32]string{},
	}
	for _, test := range []struct {
		mission, quest int32
		matches        bool
	}{
		{1150, 200121, true}, {1151, 200121, false}, {1152, 200121, false},
		{1151, 200131, true}, {1152, 200141, true}, {1150, 22, false},
		{901255, copiedQuest, true}, {901255, 201616, false},
		{25002, 200121, false}, {25002, 201042, false}, {25002, 201046, true}, {25002, 201616, true},
	} {
		r := rules.byId[test.mission][0]
		if cat.QuestMatches(r.Quest, test.quest) != test.matches {
			t.Errorf("mission %d, quest %d: expected match %v", test.mission, test.quest, test.matches)
		}
	}
	for _, id := range []int32{1151, 1152, 901255, 901256} {
		r := rules.byId[id][0]
		cat.ById[id] = &Mission{EntityMMission: masterdata.EntityMMission{MissionId: id}, Rule: r}
		if change := rules.change(id, r); change != "" {
			cat.ruleChanges[id] = change
		} else {
			t.Fatalf("missing save migration for mission %d", id)
		}
	}
	u := store.UserState{Quests: map[int32]store.UserQuestState{
		200141: {ClearCount: 2}, copiedQuest: {ClearCount: 2},
	}, Missions: map[int32]store.UserMissionState{}}
	for id := range cat.ById {
		u.Missions[id] = store.UserMissionState{MissionId: id, ProgressValue: 1, MissionProgressStatusType: StatusClear, ClearDatetime: 4}
	}
	u.Missions[901255] = store.UserMissionState{MissionId: 901255, ProgressValue: 1, MissionProgressStatusType: StatusRewardReceived}
	u.Missions[901256] = store.UserMissionState{MissionId: 901256, ProgressValue: 8, MissionProgressStatusType: StatusInProgress}
	cat.reconcileRules(&u, 100)
	cat.reconcileRules(&u, 101)
	if got := u.Missions[1151]; got.ProgressValue != 0 || got.MissionProgressStatusType != StatusInProgress || got.ClearDatetime != 0 || got.LatestVersion != 100 {
		t.Fatalf("incorrect Hard achievement after migration: %+v", got)
	}
	if u.Missions[1152].ClearDatetime != 4 || u.Missions[901255].MissionProgressStatusType != StatusRewardReceived || u.Missions[901256].ProgressValue != 2 {
		t.Fatalf("earned progress, prior payment or rerun count changed incorrectly: %+v", u.Missions)
	}
}
