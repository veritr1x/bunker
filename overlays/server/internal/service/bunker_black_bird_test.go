package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
)

// A hidden Black Bird pays its Cage ornament reward on the first tap only
// (Lunar Tear 3bea489). Runs on real game data.
func TestHiddenBlackBirdPaysOnce(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	var gimmickId, ornament int32
	for _, id := range []int32{71012001, 71013002, 71014003} {
		for i := int32(0); i <= 5; i++ {
			if _, ok := cat.Gimmick.HiddenBirdReward(id, i); ok {
				gimmickId, ornament = id, i
				break
			}
		}
		if gimmickId != 0 {
			break
		}
	}
	if gimmickId == 0 {
		t.Fatal("no hidden Black Bird with a reward in the master data")
	}
	srv := NewGimmickServiceServer(users, users, holder)
	req := &pb.UpdateGimmickProgressRequest{GimmickSequenceScheduleId: 1, GimmickSequenceId: 1, GimmickId: gimmickId, GimmickOrnamentIndex: ornament, ProgressValueBit: 1}
	first, err := srv.UpdateGimmickProgress(context.Background(), req)
	if err != nil {
		t.Fatal(err)
	}
	if len(first.GimmickOrnamentReward) != 1 {
		t.Fatalf("first tap paid %d rewards, want 1", len(first.GimmickOrnamentReward))
	}
	again, err := srv.UpdateGimmickProgress(context.Background(), req)
	if err != nil {
		t.Fatal(err)
	}
	if len(again.GimmickOrnamentReward) != 0 {
		t.Fatalf("a second tap paid again: %v", again.GimmickOrnamentReward)
	}
}
