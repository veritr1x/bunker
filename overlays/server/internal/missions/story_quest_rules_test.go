package missions

import (
	"os"
	"strings"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

// "Story quests" are the main story: the game gives "Clear 50 story quests"
// the condition of "Clear a main quest 50 times" (option group 4), not the
// Character Quests' (event type 6).
func TestStoryQuestsAreMainQuests(t *testing.T) {
	rules, err := loadRules()
	if err != nil {
		t.Fatal(err)
	}
	for _, id := range []int32{900501, 900502, 900503, 900504, 900505, 10101004} {
		r := rules.legacy[id]
		if r.Quest == nil || !r.Quest.Main || len(r.Quest.EventTypes) > 0 {
			t.Errorf("mission %d counts %+v, not the main quests", id, r.Quest)
		}
	}
	sheets, err := loadPanelSheets()
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, s := range sheets {
		for _, pg := range s.Pages {
			for _, p := range pg.Panels {
				if !strings.HasSuffix(p.Text, "story quests") {
					continue
				}
				found = true
				if p.Rule.Quest == nil || !p.Rule.Quest.Main {
					t.Errorf("%s, %q counts %+v, not the main quests", s.Name, p.Text, p.Rule.Quest)
				}
			}
		}
	}
	if !found {
		t.Error("no story quest panel")
	}
}

func storyTestCatalog() *Catalog {
	cat := &Catalog{places: map[int32][]questPlace{}, ById: map[int32]*Mission{}}
	quests := &masterdata.QuestCatalog{QuestById: map[int32]masterdata.EntityMQuest{
		1: {IsRunInTheBackground: true},
		2: {IsCountedAsQuest: true},
		3: {IsCountedAsQuest: true, IsRunInTheBackground: true},
		4: {IsCountedAsQuest: true},
	}}
	// The last row isn't the final battle, and a checkpoint follows the battle.
	cat.addMainSequence(quests, 7, 1, []masterdata.EntityMMainQuestSequence{
		{QuestId: 3, SortOrder: 4}, {QuestId: 1, SortOrder: 7}, {QuestId: 2, SortOrder: 1},
	})
	cat.addMainSequence(quests, 7, 2, []masterdata.EntityMMainQuestSequence{{QuestId: 4, SortOrder: 1}})
	cat.places[5] = []questPlace{{EventChapter: 9, Difficulty: 2, Order: 11, Rank: 1}}
	add := func(id, target int32, filter *QuestFilter) {
		m := &Mission{EntityMMission: missionDefinition(id, ruleCondition{1}, target), Rule: Rule{Kind: "quest", Quest: filter}}
		cat.ById[id] = m
		cat.Missions = append(cat.Missions, m)
	}
	add(103, 5, &QuestFilter{Main: true})
	add(1083, 1, &QuestFilter{MainChapters: []int32{7}})
	add(28701, 1, &QuestFilter{MainChapters: []int32{7}, Diff: []int32{1}})
	return cat
}

func TestStoryQuestFilters(t *testing.T) {
	cat := storyTestCatalog()
	for _, tc := range []struct {
		filter *QuestFilter
		want   []int32
	}{
		{nil, []int32{2, 3, 4, 5}},
		{cat.ById[103].Rule.Quest, []int32{2, 3, 4}},
		{cat.ById[1083].Rule.Quest, []int32{3, 4}},
		{cat.ById[28701].Rule.Quest, []int32{3}},
		{&QuestFilter{MainChapters: []int32{7}, Diff: []int32{1}, Order: 1}, []int32{2}},
		{&QuestFilter{MainChapters: []int32{7}, Order: 2}, []int32{3}},
		{&QuestFilter{MainChapters: []int32{7}, Order: 4}, nil},
		{&QuestFilter{EventChapters: []int32{9}, Order: 11}, []int32{5}},
		{&QuestFilter{EventChapters: []int32{9}, Order: 1, Diff: []int32{2}}, []int32{5}},
	} {
		for id := int32(1); id <= 5; id++ {
			if cat.QuestMatches(tc.filter, id) != contains(tc.want, id) {
				t.Errorf("filter %+v, quest %d: expected matches %v", tc.filter, id, tc.want)
			}
		}
	}
}

func TestStoryQuestProgressUpgrade(t *testing.T) {
	cat := storyTestCatalog()
	u := store.UserState{UserId: 1}
	u.EnsureMaps()
	u.Ext.MissionsVersion = 4
	u.Quests[1] = store.UserQuestState{QuestId: 1, ClearCount: 1}
	u.Quests[2] = store.UserQuestState{QuestId: 2, ClearCount: 3}
	u.Missions[103] = store.UserMissionState{MissionId: 103, ProgressValue: 4, MissionProgressStatusType: StatusInProgress}
	u.Missions[1083] = store.UserMissionState{MissionId: 1083, ProgressValue: 1, MissionProgressStatusType: StatusClear, ClearDatetime: 500}
	u.Missions[28701] = store.UserMissionState{MissionId: 28701, ProgressValue: 1, MissionProgressStatusType: StatusRewardReceived, ClearDatetime: 500}
	if got := cat.backfillValue(cat.ById[103], &u); got != 3 {
		t.Fatalf("backfilled %d main quests, want 3", got)
	}
	// The claim handler can run before the first tracking pass.
	claim := store.CloneUserState(u)
	cat.ReceiveMissions(&claim, nil, []int32{1083}, 1000)
	if rec := claim.Missions[1083]; rec.ProgressValue != 0 || rec.ClearDatetime != 0 || rec.MissionProgressStatusType != StatusInProgress {
		t.Errorf("premature chapter reward still claimable: %+v", rec)
	}
	if claim.Missions[103].ProgressValue != 3 || claim.Missions[28701] != u.Missions[28701] {
		t.Error("expected three wins and the previously received reward")
	}
	// Alternatively the first request can be the final quest itself.
	before := store.CloneUserState(u)
	u.Quests[3] = store.UserQuestState{QuestId: 3, ClearCount: 1}
	cat.Track(&before, &u, "/apb.api.quest.QuestService/FinishMainQuest", &pb.FinishMainQuestRequest{QuestId: 3}, 2000)
	if rec := u.Missions[103]; rec.ProgressValue != 4 || rec.MissionProgressStatusType != StatusInProgress {
		t.Errorf("first win after upgrade: %+v, want 4/5", rec)
	}
	if u.Missions[1083].ClearDatetime != 2000 || u.Missions[28701] != before.Missions[28701] || u.Ext.MissionsVersion != trackVersion {
		t.Error("expected a new chapter clear and the previously received reward")
	}
}

// The prologue (1) is saved as cleared on entry. Chapter 1's four numbered
// quests are 2, 5, 8 and 11. Mission 103 is the five-clear counter.
func TestFirstChapterProgress(t *testing.T) {
	for _, env := range []string{"BUNKER_TEST_GLOBAL_MASTER", "BUNKER_TEST_JP_MASTER"} {
		t.Run(env, func(t *testing.T) {
			path := os.Getenv(env)
			if path == "" {
				t.Skip("set " + env)
			}
			holder, err := runtime.NewHolder(path)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { memorydb.Activate(nil) })
			cats := holder.Get()
			cat, err := loadCatalog(cats.Quest)
			if err != nil {
				t.Fatal(err)
			}
			engine := cats.QuestHandler
			// Use the original time window of the five-clear mission.
			now := cat.ById[103].Start + 1000
			u := store.SeedUserState(1, "test", now, model.DefaultPlatform)
			// Mission 1083 belongs to a mission pack. Grant it as the shop does.
			chapter := cat.ById[1083]
			if cat.active(chapter, u, now) {
				t.Fatal("chapter mission active before buying its pack")
			}
			cats.Mission.Grant(u, chapter.MissionGroupId, time.UnixMilli(now))
			if !cat.active(chapter, u, now) {
				t.Fatal("chapter mission inactive after buying its pack")
			}
			step := func(id int32, action string, want int32) {
				t.Helper()
				before := store.CloneUserState(*u)
				now++
				const service = "/apb.api.quest.QuestService/"
				if action == "start" {
					engine.HandleQuestStart(u, id, false, true, 1, now)
					cat.Track(&before, u, service+"StartMainQuest", &pb.StartMainQuestRequest{QuestId: id, IsMainFlow: true, UserDeckNumber: 1}, now)
				} else {
					req := &pb.FinishMainQuestRequest{QuestId: id, IsMainFlow: true, IsRetired: action == "quit", IsAnnihilated: action == "lose"}
					engine.HandleQuestFinish(u, id, req.IsRetired, req.IsAnnihilated, now)
					cat.Track(&before, u, service+"FinishMainQuest", req, now)
				}
				if got := u.Missions[103].ProgressValue; got != want {
					t.Errorf("quest %d %s: main quest count %d, want %d", id, action, got, want)
				}
				if got := u.Missions[1083].MissionProgressStatusType >= StatusClear; got != (want >= 4) {
					t.Errorf("quest %d %s: chapter completion %t at %d clears", id, action, got, want)
				}
			}
			step(1, "start", 0)
			if u.Quests[1].ClearCount == 0 {
				t.Fatal("lost prologue checkpoint")
			}
			for i, id := range []int32{2, 5, 8} {
				step(id, "start", int32(i))
				step(id, "win", int32(i+1))
			}
			step(11, "start", 3)
			step(11, "quit", 3)
			step(11, "start", 3)
			step(11, "lose", 3)
			step(11, "start", 3)
			step(11, "win", 4)
			step(11, "start", 4)
			step(11, "win", 5)
		})
	}
}
