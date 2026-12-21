package service

import (
	"context"
	"maps"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

func TestCostumeSkillPurchase(t *testing.T) {
	holder := loadMaster(t)
	const costume = "guardian-exile"
	const refiningAgent int32 = 301009
	gold := holder.Get().GameConfig.ConsumableItemIdForGold
	for _, test := range []struct {
		name                             string
		agents, coins, levels            int32
		wantAgents, wantCoins, wantLevel int32
		wantCode                         codes.Code
	}{
		{"one level", 4, 500, 1, 1, 300, 2, codes.OK},
		{"two levels", 7, 500, 2, 0, 0, 3, codes.OK},
		{"missing the last material", 6, 500, 2, 6, 500, 1, codes.FailedPrecondition},
		{"missing the last gold", 7, 499, 2, 7, 499, 1, codes.FailedPrecondition},
	} {
		t.Run(test.name, func(t *testing.T) {
			users := newMemUsers()
			u := &users.user
			u.Costumes[costume] = store.CostumeState{UserCostumeUuid: costume, CostumeId: 21003, Level: 60}
			u.CostumeActiveSkills[costume] = store.CostumeActiveSkillState{UserCostumeUuid: costume, Level: 1}
			u.Materials[refiningAgent] = test.agents
			u.ConsumableItems[gold] = test.coins
			s := NewCostumeServiceServer(users, users, holder)
			_, err := s.EnhanceActiveSkill(context.Background(), &pb.EnhanceActiveSkillRequest{UserCostumeUuid: costume, AddLevelCount: test.levels})
			if code := status.Code(err); code != test.wantCode {
				t.Errorf("status %v, want %v", code, test.wantCode)
			}
			if m, g, l := u.Materials[refiningAgent], u.ConsumableItems[gold], u.CostumeActiveSkills[costume].Level; m != test.wantAgents || g != test.wantCoins || l != test.wantLevel {
				t.Errorf("saved %d materials, %d gold and level %d, want %d, %d, %d", m, g, l, test.wantAgents, test.wantCoins, test.wantLevel)
			}
		})
	}
}

func TestCostumeAwakeningPurchase(t *testing.T) {
	holder := loadMaster(t)
	const uuid = "awakening-test"
	const rion, stone, generalStone int32 = 55001, 313165, 313202
	gold := holder.Get().GameConfig.ConsumableItemIdForGold
	for _, test := range []struct {
		name                   string
		costume, step, balance int32
		offer                  map[int32]int32
		valid                  bool
	}{
		{"first Rion awakening", rion, 0, 100000, map[int32]int32{stone: 1}, true},
		{"short on gold", rion, 0, 99999, map[int32]int32{stone: 1}, false},
		{"last step already complete", rion, 5, 100000, map[int32]int32{stone: 1}, false},
		{"no stone selected", rion, 0, 100000, nil, false},
		{"unavailable alternative", rion, 0, 100000, map[int32]int32{generalStone: 1}, false},
		{"wrong quantity", rion, 0, 100000, map[int32]int32{stone: 2}, false},
		{"two selections", 31001, 0, 100000, map[int32]int32{313048: 1, generalStone: 1}, false},
		{"eligible alternative stone", 31001, 0, 100000, map[int32]int32{generalStone: 1}, true},
	} {
		t.Run(test.name, func(t *testing.T) {
			users := newMemUsers()
			u := &users.user
			u.Costumes[uuid] = store.CostumeState{UserCostumeUuid: uuid, CostumeId: test.costume, AwakenCount: test.step}
			u.Materials[stone], u.Materials[generalStone], u.Materials[313048] = 1, 1, 1
			u.ConsumableItems[gold] = test.balance
			s := NewCostumeServiceServer(users, users, holder)
			req := &pb.AwakenRequest{UserCostumeUuid: uuid, Materials: test.offer}
			want := maps.Clone(u.Materials)
			if test.valid {
				if _, err := s.Awaken(context.Background(), req); err != nil {
					t.Fatal(err)
				}
				for id, count := range test.offer {
					if want[id] -= count; want[id] == 0 {
						delete(want, id) // upstream drops a material spent to zero
					}
				}
				if u.Costumes[uuid].AwakenCount != 1 || u.ConsumableItems[gold] != 0 || !maps.Equal(u.Materials, want) || len(u.CostumeAwakenStatusUps) == 0 {
					t.Fatalf("first awakening did not save the quoted price and effect: count %d gold %d mats %v want %v ups %d", u.Costumes[uuid].AwakenCount, u.ConsumableItems[gold], u.Materials, want, len(u.CostumeAwakenStatusUps))
				}
				// Retry the same menu confirmation after the last stone was spent.
				u.ConsumableItems[gold] = test.balance
			}
			before := store.CloneUserState(*u)
			_, err := s.Awaken(context.Background(), req)
			if status.Code(err) != codes.FailedPrecondition || u.Costumes[uuid] != before.Costumes[uuid] ||
				u.ConsumableItems[gold] != before.ConsumableItems[gold] || !maps.Equal(u.Materials, before.Materials) ||
				!maps.Equal(u.CostumeAwakenStatusUps, before.CostumeAwakenStatusUps) {
				t.Fatalf("refused confirmation changed the save or returned %v", err)
			}
		})
	}
}
