package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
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

func TestAprilBlueBirdRewards(t *testing.T) {
	holder, users := harness(t)
	srv := NewGimmickServiceServer(users, users, holder)
	refs := masterdata.LoadGimmickOrnamentRefs()
	ctx := context.Background()
	for _, tc := range []struct {
		sequence int32
		kind     model.PossessionType
		id, qty  int32
	}{
		{196301, model.PossessionTypeConsumableItem, 1002, 1},
		{196401, model.PossessionTypeConsumableItem, 2001, 10},
		{196501, model.PossessionTypeMaterial, 311003, 10},
		{196601, model.PossessionTypeConsumableItem, 2001, 10},
		{196701, model.PossessionTypeMaterial, 312003, 1},
		{196801, model.PossessionTypeMaterial, 322002, 1},
		{196901, model.PossessionTypeConsumableItem, 2003, 10},
		{197001, model.PossessionTypeMaterial, 325001, 10},
		{197101, model.PossessionTypeConsumableItem, 2003, 10},
		{197201, model.PossessionTypeMaterial, 314001, 1},
	} {
		if len(refs[tc.sequence]) != 1 {
			t.Fatalf("sequence %d: expected one bird, got %v", tc.sequence, refs[tc.sequence])
		}
		ref := refs[tc.sequence][0]
		req := &pb.UpdateGimmickProgressRequest{
			GimmickSequenceScheduleId: tc.sequence, GimmickSequenceId: tc.sequence,
			GimmickId: ref.GimmickId, GimmickOrnamentIndex: ref.OrnamentIndex, ProgressValueBit: 1, FlowType: 2,
		}
		inventory := users.user.Materials
		if tc.kind == model.PossessionTypeConsumableItem {
			inventory = users.user.ConsumableItems
		}
		before := inventory[tc.id]
		first, err := srv.UpdateGimmickProgress(ctx, req)
		if err != nil || len(first.GetGimmickOrnamentReward()) != 1 {
			t.Fatalf("bird %d: %v, %v", ref.GimmickId, first, err)
		}
		got := first.GimmickOrnamentReward[0]
		if got.PossessionType != int32(tc.kind) || got.PossessionId != tc.id || got.Count != tc.qty || inventory[tc.id]-before != tc.qty {
			t.Errorf("bird %d: got %v, inventory change %d, want %+v", ref.GimmickId, got, inventory[tc.id]-before, tc)
		}
		again, err := srv.UpdateGimmickProgress(ctx, req)
		if err != nil || len(again.GetGimmickOrnamentReward()) != 0 || inventory[tc.id]-before != tc.qty {
			t.Errorf("bird %d: repeated tap gave %v, %v, total change %d", ref.GimmickId, again, err, inventory[tc.id]-before)
		}
	}
}

func TestAprilBlueBirdSharesLocationWithRegularBird(t *testing.T) {
	holder, users := harness(t)
	srv := NewGimmickServiceServer(users, users, holder)
	// The two birds in the first room of chapter 3 occupy the same spot.
	// A blue bird cannot pay under the regular bird's sequence.
	req := &pb.UpdateGimmickProgressRequest{
		GimmickSequenceScheduleId: 137947, GimmickSequenceId: 137947,
		GimmickId: 11031968, GimmickOrnamentIndex: 1, ProgressValueBit: 1, FlowType: 2,
	}
	ctx := context.Background()
	if res, err := srv.UpdateGimmickProgress(ctx, req); err != nil || len(res.GetGimmickOrnamentReward()) != 0 || len(users.user.Gimmick.OrnamentProgress) != 0 {
		t.Fatalf("wrong sequence claimed the blue bird: %v, %v", res, err)
	}
	req.GimmickId = 11031379
	if res, err := srv.UpdateGimmickProgress(ctx, req); err != nil || len(res.GetGimmickOrnamentReward()) != 1 {
		t.Fatalf("regular bird: %v, %v", res, err)
	}
}
