package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

func TestCharacterExaltationPayment(t *testing.T) {
	const rion, verse = 1008, 314001
	holder := loadMaster(t)
	gold := holder.Get().GameConfig.ConsumableItemIdForGold
	for _, test := range []struct {
		name                           string
		start, steps, verses, coins    int32
		wantStep, wantVerses, wantGold int32
		code                           codes.Code
	}{
		{"first step", 0, 1, 1, 50000, 1, 0, 0, codes.OK},
		{"three remaining steps", 2, 3, 4, 155000, 5, 1, 5000, codes.OK},
		{"short on last verse", 2, 3, 2, 150000, 2, 2, 150000, codes.FailedPrecondition},
		{"short on last payment", 2, 3, 3, 149999, 2, 3, 149999, codes.FailedPrecondition},
		{"selection crosses cap", 4, 2, 2, 100000, 4, 2, 100000, codes.FailedPrecondition},
		{"already at cap", 5, 1, 1, 50000, 5, 1, 50000, codes.FailedPrecondition},
		{"empty selection", 1, 0, 1, 50000, 1, 1, 50000, codes.FailedPrecondition},
	} {
		t.Run(test.name, func(t *testing.T) {
			users := newMemUsers()
			u := &users.user
			before := store.CharacterRebirthState{CharacterId: rion, RebirthCount: test.start, LatestVersion: 23}
			u.CharacterRebirths[rion] = before
			u.ConsumableItems[gold], u.Materials[verse] = test.coins, test.verses
			svc := NewCharacterServiceServer(users, users, holder)
			_, err := svc.Rebirth(context.Background(), &pb.RebirthRequest{CharacterId: rion, RebirthCount: test.steps})
			if status.Code(err) != test.code {
				t.Errorf("status %v, want %v", status.Code(err), test.code)
			}
			state := u.CharacterRebirths[rion]
			material, exists := u.Materials[verse]
			if state.RebirthCount != test.wantStep || material != test.wantVerses || u.ConsumableItems[gold] != test.wantGold ||
				(exists && test.wantVerses == 0) || (err != nil && state != before) {
				t.Errorf("saved step %d, verses %d, gold %d", state.RebirthCount, material, u.ConsumableItems[gold])
			}
		})
	}
}
