package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Chapter 10 holds a chain of four Hidden Stories. The game shows all four
// and lets each be read once its own challenge is done: No. 03 (quest 10 on
// Hard with only Griff, mission 500087) while No. 02 still waits.
func TestHiddenStoryClaimOutOfChainOrder(t *testing.T) {
	h, u := harness(t)
	ctx := context.Background()
	gimmicks := NewGimmickServiceServer(u, u, h)

	const schedule = 901001
	tap := func(sequence, story, item int32, want bool) {
		t.Helper()
		r, err := gimmicks.UpdateGimmickProgress(ctx, &pb.UpdateGimmickProgressRequest{GimmickSequenceScheduleId: schedule,
			GimmickSequenceId: sequence, GimmickId: story, GimmickOrnamentIndex: 1, ProgressValueBit: 1, FlowType: 2})
		if err != nil || r.IsSequenceCleared != want || (u.user.ImportantItems[item] == 1) != want {
			t.Fatalf("story %d: want paid %t, got %v %v, items %d", story, want, r, err, u.user.ImportantItems[item])
		}
	}

	u.user.Quests[101] = store.UserQuestState{QuestId: 101, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 1}
	tap(901003, 91103003, 510903, false) // its challenge is not done yet

	u.user.Missions[500087] = store.UserMissionState{MissionId: 500087, ProgressValue: 1,
		MissionProgressStatusType: int32(model.MissionProgressStatusTypeClear)}
	tap(901003, 91103003, 510903, true)
	if u.user.ImportantItems[510901] != 0 || u.user.ImportantItems[510902] != 0 {
		t.Fatal("the earlier stories were paid too", u.user.ImportantItems)
	}
	tap(901002, 91102002, 510902, false) // No. 02 still needs its own challenge

	r, err := gimmicks.UpdateGimmickProgress(ctx, &pb.UpdateGimmickProgressRequest{GimmickSequenceScheduleId: schedule,
		GimmickSequenceId: 901003, GimmickId: 91103003, GimmickOrnamentIndex: 1, ProgressValueBit: 1, FlowType: 2})
	if err != nil || r.IsSequenceCleared || len(r.GimmickSequenceClearReward) != 0 || u.user.ImportantItems[510903] != 1 {
		t.Fatalf("a second tap paid again: %v %v, items %d", r, err, u.user.ImportantItems[510903])
	}
}
