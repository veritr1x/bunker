package questflow

import (
	"encoding/json"
	"reflect"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestMenuQuestPreservesWorldMapPosition(t *testing.T) {
	const field, battle = int32(431), int32(10451)
	h := testHandler()
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true}
	h.SceneById = map[int32]masterdata.EntityMQuestScene{
		field:  {QuestSceneId: field, SortOrder: 1},
		battle: {QuestSceneId: battle, QuestId: testQuest, SortOrder: 2},
	}
	h.SceneIdsByQuestId = map[int32][]int32{testQuest: {battle}}
	for _, tc := range []struct {
		name           string
		resume, retire bool
	}{{"clear", false, false}, {"resume and quit", true, true}} {
		t.Run(tc.name, func(t *testing.T) {
			user := testUser()
			flow := int32(model.QuestFlowTypeReplayFlow)
			user.MainQuest.CurrentQuestFlowType = flow
			user.MainQuest.ReplayFlowCurrentQuestSceneId = field
			user.MainQuest.ReplayFlowHeadQuestSceneId = field
			user.Quests[testQuest] = store.UserQuestState{QuestId: testQuest, ClearCount: 1, QuestStateType: model.UserQuestStateTypeCleared}
			h.HandleQuestStart(user, testQuest, false, false, 1, 1000)
			if tc.resume {
				// A menu quest already in progress on an older save still has the replay flow.
				user.MainQuest.CurrentQuestFlowType = flow
			}
			h.HandleMainQuestSceneProgress(user, battle)
			if user.MainQuest.ProgressQuestSceneId != battle || user.MainQuest.CurrentQuestFlowType != int32(model.QuestFlowTypeSubFlow) {
				t.Errorf("menu battle did not use its own progress")
			}
			h.HandleQuestFinish(user, testQuest, tc.retire, false, 2000)
			if user.MainQuest.CurrentQuestFlowType != flow || user.MainQuest.ReplayFlowCurrentQuestSceneId != field || user.MainQuest.ReplayFlowHeadQuestSceneId != field {
				t.Errorf("returned to flow %d at scene %d, head %d", user.MainQuest.CurrentQuestFlowType, user.MainQuest.ReplayFlowCurrentQuestSceneId, user.MainQuest.ReplayFlowHeadQuestSceneId)
			}
		})
	}
}

func TestReplayUsesSelectedDeckForRewards(t *testing.T) {
	for _, tc := range []struct {
		name       string
		previous   store.UserQuestState
		battleOnly bool
	}{
		{name: "first replay"},
		{name: "previous deck", previous: store.UserQuestState{UserDeckNumber: 7, ClearCount: 2}, battleOnly: true},
		{name: "leave battle-only mode", previous: store.UserQuestState{UserDeckNumber: 7, IsBattleOnly: true}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h := testHandler()
			h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true, CostumeExp: 75}
			user := testUser()
			user.MainQuest.CurrentQuestFlowType = int32(model.QuestFlowTypeReplayFlow)
			user.Quests[testQuest] = tc.previous

			h.HandleQuestStartReplay(user, testQuest, tc.battleOnly, 1, 1000)
			start := user.Quests[testQuest]
			if start.UserDeckNumber != 1 || start.IsBattleOnly != tc.battleOnly {
				t.Errorf("replay started with deck %d, battle-only %t; want deck 1, battle-only %t", start.UserDeckNumber, start.IsBattleOnly, tc.battleOnly)
			}
			h.HandleQuestFinish(user, testQuest, false, false, 2000)
			if got := user.Costumes["c1"].Exp; got != 75 {
				t.Errorf("selected costume earned %d experience, want 75", got)
			}
			if got := user.Quests[testQuest].ClearCount; got != tc.previous.ClearCount+1 {
				t.Errorf("clear count = %d, want %d", got, tc.previous.ClearCount+1)
			}
		})
	}
}

func TestContinueUsesThisBattlesPartyAndMissionStats(t *testing.T) {
	const first = testQuest + 1
	const noDeaths = 1
	h := testHandler(mission(noDeaths, int32(model.QuestMissionConditionTypeLessThanOrEqualXPeopleNotAlive), 0))
	h.QuestById[first] = masterdata.EntityMQuest{QuestId: first, IsCountedAsQuest: true}
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true, CostumeExp: 75}
	h.SceneIdsByQuestId = map[int32][]int32{first: {100}, testQuest: {101}}
	for _, end := range []struct {
		name                  string
		retired, lost, replay bool
	}{{"victory", false, false, false}, {"retire", true, false, false}, {"defeat", false, true, false}, {"World Map", false, false, true}} {
		t.Run(end.name, func(t *testing.T) {
			user := testUser()
			if end.replay {
				h.HandleQuestStartReplay(user, first, false, 1, 1000)
			} else {
				h.HandleQuestStart(user, first, false, true, 1, 1000)
			}
			party := []*pb.UserPartyInitialInfo{{DeckType: int32(model.DeckTypeQuest), UserDeckNumber: 1}}
			RecordStartWave(user, party)
			RecordFinishWave(user, &pb.BattleDetail{CharacterDeathCount: 1})
			h.HandleQuestFinish(user, first, end.retired, end.lost, 2000)

			// The Continue button starts these waves without another quest-start RPC.
			RecordStartWave(user, party)
			RecordFinishWave(user, &pb.BattleDetail{})
			RecordStartWave(user, party)
			RecordFinishWave(user, &pb.BattleDetail{})
			if got := user.Ext.Quest.Battle.Waves; got != 2 {
				t.Errorf("second battle has %d waves, want 2", got)
			}
			h.HandleQuestFinish(user, testQuest, false, false, 3000)
			if got := user.Quests[testQuest]; got.UserDeckNumber != 1 || got.ClearCount != 1 {
				t.Errorf("second clear saved deck %d and clear count %d", got.UserDeckNumber, got.ClearCount)
			}
			if got := user.Costumes["c1"].Exp; got != 75 {
				t.Errorf("second battle awarded %d costume experience, want 75", got)
			}
			key := store.QuestMissionKey{QuestId: testQuest, QuestMissionId: noDeaths}
			if !end.replay && !user.QuestMissions[key].IsClear {
				t.Error("death in the previous battle prevented the no-deaths mission")
			}
		})
	}
}

func TestContinueKeepsSelectedDeckWhenWavePartyIsIneligible(t *testing.T) {
	for _, tc := range []struct {
		name     string
		deckType int32
		number   int64
		rental   bool
	}{
		{"missing deck", int32(model.DeckTypeQuest), 99, false},
		{"another deck type", 6, 1, false},
		{"rental quest", int32(model.DeckTypeQuest), 1, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h := testHandler()
			h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true}
			h.RentalQuestIds = map[int32]bool{testQuest: tc.rental}
			user := testUser()
			h.HandleQuestStartReplay(user, testQuest, false, 7, 1000)
			RecordStartWave(user, []*pb.UserPartyInitialInfo{{DeckType: tc.deckType, UserDeckNumber: tc.number}})
			h.HandleQuestFinish(user, testQuest, false, false, 2000)
			if got := user.Quests[testQuest].UserDeckNumber; got != 7 {
				t.Fatalf("saved deck %d, want original selection 7", got)
			}
		})
	}
}

func TestReplayResultSurvivesReloadAtTheClosingScene(t *testing.T) {
	const scene = 101
	const item = 10
	h := testHandler()
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true, CostumeExp: 75, QuestReplayFlowRewardGroupId: 7}
	h.SceneById = map[int32]masterdata.EntityMQuestScene{scene: {QuestSceneId: scene, QuestId: testQuest}}
	h.ReplayFlowRewardsByGroupId = map[int32][]masterdata.EntityMQuestReplayFlowRewardGroup{
		7: {{PossessionType: int32(model.PossessionTypeConsumableItem), PossessionId: item, Count: 5}},
	}
	user := testUser()
	h.HandleQuestStartReplay(user, testQuest, false, 1, 1000)
	RecordFinishWave(user, &pb.BattleDetail{})
	h.HandleMainQuestSceneProgress(user, scene)
	original := h.HandleQuestFinish(user, testQuest, false, false, 2000)
	if user.Quests[testQuest].ClearCount != 1 || user.ConsumableItems[item] != 5 || user.Costumes["c1"].Exp != 75 {
		t.Fatal("first victory failed to save its rewards")
	}

	// SQLite stores the extended quest state as JSON. Replacing it from that
	// representation also breaks any reference to the previous response.
	saved, err := json.Marshal(user.Ext.Quest)
	if err != nil {
		t.Fatal(err)
	}
	user.Ext.Quest = store.QuestExtState{}
	if err := json.Unmarshal(saved, &user.Ext.Quest); err != nil {
		t.Fatal(err)
	}
	h.HandleMainQuestSceneProgress(user, scene)
	reopened := h.HandleQuestFinish(user, testQuest, false, false, 3000)
	if !reflect.DeepEqual(reopened, original) || user.Quests[testQuest].ClearCount != 1 ||
		user.ConsumableItems[item] != 5 || user.Costumes["c1"].Exp != 75 || user.MainQuest.ProgressQuestSceneId != 0 {
		t.Fatal("resuming the result changed the rewards or the saved clear")
	}
	// A genuine new battle at the same point still counts and earns its
	// experience; the replay-flow reward pays once (bunker_replay_rewards.go).
	RecordFinishWave(user, &pb.BattleDetail{})
	h.HandleMainQuestSceneProgress(user, scene)
	h.HandleQuestFinish(user, testQuest, false, false, 4000)
	if user.Quests[testQuest].ClearCount != 2 || user.ConsumableItems[item] != 5 || user.Costumes["c1"].Exp != 150 {
		t.Fatal("subsequent genuine win was lost, or paid the replay-flow reward again")
	}
}
