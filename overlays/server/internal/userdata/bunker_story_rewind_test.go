package userdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestRewindHidesOnlyUnstartedRewardReceipts(t *testing.T) {
	u := store.UserState{Quests: map[int32]store.UserQuestState{
		1: {QuestId: 1, IsRewardGranted: true},
		2: {QuestId: 2, IsRewardGranted: true, QuestStateType: model.UserQuestStateTypeActive},
		3: {QuestId: 3, IsRewardGranted: true, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 1},
	}}
	rows := sortedQuestRecords(u)
	if len(rows) != 2 || rows[0]["questId"] != int32(2) || rows[1]["questId"] != int32(3) {
		t.Fatalf("wrong visible quest states: %+v", rows)
	}
}
