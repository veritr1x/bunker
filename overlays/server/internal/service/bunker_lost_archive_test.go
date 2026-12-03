package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
)

// A Lost Archive the game offers is granted, even when this server reads its
// release condition (another Lost Archive found first) as not met. Refusing it
// left Lost Archives in the Cage that could not be claimed.
func TestLostArchiveClaimIsGrantedWhenTheGameOffersIt(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	const gimmick = 101001001 // released by finding one of four later Lost Archives
	if cat.Gimmick.GimmickType(gimmick) != model.GimmickTypeCageMemory {
		t.Fatalf("gimmick %d is not a Lost Archive", gimmick)
	}
	if cat.Gimmick.GimmickReleased(users.user, gimmick) {
		t.Fatal("a new player already meets the release condition; the test needs one who does not")
	}
	item, ok := cat.Gimmick.CageMemoryImportantItem(gimmick)
	if !ok {
		t.Fatalf("no important item for Lost Archive %d", gimmick)
	}
	srv := NewGimmickServiceServer(users, users, holder)
	if _, err := srv.UpdateGimmickProgress(context.Background(), &pb.UpdateGimmickProgressRequest{
		GimmickSequenceScheduleId: 1000101, GimmickSequenceId: 1000101, GimmickId: gimmick,
		GimmickOrnamentIndex: 1, ProgressValueBit: 1, FlowType: 2,
	}); err != nil {
		t.Fatal(err)
	}
	if _, owned := users.user.ImportantItems[item]; !owned {
		t.Fatalf("Lost Archive %d did not give its important item %d", gimmick, item)
	}
}
