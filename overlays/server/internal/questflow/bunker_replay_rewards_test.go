package questflow

import (
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestReplayFlowRewardPaysOncePerGroup(t *testing.T) {
	const group, item, other = 7, 10, testQuest + 1
	h := testHandler()
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true, QuestReplayFlowRewardGroupId: group}
	h.QuestById[other] = masterdata.EntityMQuest{QuestId: other, IsCountedAsQuest: true, QuestReplayFlowRewardGroupId: group}
	h.ReplayFlowRewardsByGroupId = map[int32][]masterdata.EntityMQuestReplayFlowRewardGroup{
		group: {{PossessionType: int32(model.PossessionTypeConsumableItem), PossessionId: item, Count: 5}},
	}
	win := func(user *store.UserState, quest int32, now int64) FinishOutcome {
		h.HandleQuestStartReplay(user, quest, false, 1, now-1000)
		RecordFinishWave(user, &pb.BattleDetail{})
		return h.HandleQuestFinish(user, quest, false, false, now)
	}

	user := testUser()
	if got := win(user, testQuest, 2000); len(got.ReplayFlowFirstClearRewards) != 1 || user.ConsumableItems[item] != 5 {
		t.Fatalf("first clear paid %v, has %d", got.ReplayFlowFirstClearRewards, user.ConsumableItems[item])
	}
	if at := user.QuestReplayFlowRewardGroups[group].ReceiveDatetime; at != 2000 {
		t.Fatalf("the reward was recorded at %d, want 2000", at)
	}
	// The same quest again, and another quest of the group: nothing more.
	for _, quest := range []int32{testQuest, other} {
		if got := win(user, quest, 9000); len(got.ReplayFlowFirstClearRewards) != 0 || user.ConsumableItems[item] != 5 {
			t.Fatalf("quest %d paid the group again: %v, has %d", quest, got.ReplayFlowFirstClearRewards, user.ConsumableItems[item])
		}
	}
	if user.Quests[other].ClearCount != 1 || user.QuestReplayFlowRewardGroups[group].ReceiveDatetime != 2000 {
		t.Fatalf("the later clear was lost or moved the record: %+v, %d", user.Quests[other], user.QuestReplayFlowRewardGroups[group].ReceiveDatetime)
	}
}

// A save from before the rewards were recorded: a group with a quest already
// cleared was paid then.
func TestReplayFlowRewardCountsEarlierClears(t *testing.T) {
	const group, item, other = 7, 10, testQuest + 1
	h := testHandler()
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true, QuestReplayFlowRewardGroupId: group}
	h.QuestById[other] = masterdata.EntityMQuest{QuestId: other, IsCountedAsQuest: true, QuestReplayFlowRewardGroupId: group}
	h.ReplayFlowRewardsByGroupId = map[int32][]masterdata.EntityMQuestReplayFlowRewardGroup{
		group: {{PossessionType: int32(model.PossessionTypeConsumableItem), PossessionId: item, Count: 5}},
	}
	user := testUser()
	user.Quests[other] = store.UserQuestState{QuestId: other, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 2, LastClearDatetime: 500}
	h.HandleQuestStartReplay(user, testQuest, false, 1, 1000)
	RecordFinishWave(user, &pb.BattleDetail{})
	if got := h.HandleQuestFinish(user, testQuest, false, false, 2000); len(got.ReplayFlowFirstClearRewards) != 0 || user.ConsumableItems[item] != 0 {
		t.Fatalf("paid a group cleared before: %v, has %d", got.ReplayFlowFirstClearRewards, user.ConsumableItems[item])
	}
	if at := user.QuestReplayFlowRewardGroups[group].ReceiveDatetime; at != 500 {
		t.Fatalf("the earlier clear was recorded at %d, want 500", at)
	}
}
