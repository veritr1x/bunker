package store

import (
	"testing"

	"lunar-tear/server/internal/model"
)

// A new memoir's main status is rolled within its main lottery group, so it
// varies, and always names one of m_parts_status_main's 36 rows of the group's tier.
func TestNewMemoirMainStatusVaries(t *testing.T) {
	g := &PossessionGranter{PartsById: map[int32]PartsRef{
		1: {PartsGroupId: 1, RarityType: 30, PartsInitialLotteryId: 3, PartsStatusMainLotteryGroupId: 32, PartsStatusSubLotteryGroupId: 3},
	}}
	u := SeedUserState(1, "u", 0, model.DefaultPlatform)
	for range 300 {
		g.GrantParts(u, 1, 1000)
	}
	seen := map[int32]bool{}
	for _, p := range u.Parts {
		id := p.PartsStatusMainId
		if id < 1 || id > 36 || (id-1)%4+1 != 3 {
			t.Fatalf("main status %d is not a tier-3 row of the 36", id)
		}
		seen[id] = true
	}
	if len(seen) < 2 {
		t.Fatalf("300 memoirs of group 32 all rolled main status %v", seen)
	}
}

// The initial sub-status count follows the row's PartsInitialLotteryId
// (partslottery), at least one; no stat kind and calculation twice.
func TestNewMemoirSubStatusesByLotteryId(t *testing.T) {
	want := map[int32]map[int]bool{
		1: {1: true},
		2: {1: true}, // rolls none; the client needs one
		3: {1: true, 2: true, 3: true, 4: true},
		4: {3: true, 4: true},
		5: {4: true},
	}
	g := &PossessionGranter{PartsById: map[int32]PartsRef{}}
	for lottery := int32(1); lottery <= 5; lottery++ {
		g.PartsById[lottery] = PartsRef{PartsGroupId: 1, RarityType: 40, PartsInitialLotteryId: lottery, PartsStatusMainLotteryGroupId: 46, PartsStatusSubLotteryGroupId: 4}
	}
	for lottery, counts := range want {
		u := SeedUserState(1, "u", 0, model.DefaultPlatform)
		for range 200 {
			g.GrantParts(u, lottery, 1000)
		}
		seen := map[int]bool{}
		for uuid := range u.Parts {
			type stat struct{ kind, calc int32 }
			kinds := map[stat]bool{}
			n := 0
			for k, sub := range u.PartsStatusSubs {
				if k.UserPartsUuid != uuid {
					continue
				}
				n++
				s := stat{sub.StatusKindType, sub.StatusCalculationType}
				if kinds[s] {
					t.Fatalf("lottery %d: stat %v twice", lottery, s)
				}
				kinds[s] = true
				if sub.PartsStatusSubLotteryId < 28 || sub.PartsStatusSubLotteryId > 36 {
					t.Fatalf("lottery %d: sub lottery id %d outside band 4", lottery, sub.PartsStatusSubLotteryId)
				}
			}
			for i := int32(1); i <= int32(n); i++ {
				if _, ok := u.PartsStatusSubs[PartsStatusSubKey{UserPartsUuid: uuid, StatusIndex: i}]; !ok {
					t.Fatalf("lottery %d: slots not 1..%d", lottery, n)
				}
			}
			if !counts[n] {
				t.Fatalf("lottery %d: %d sub-statuses, want one of %v", lottery, n, counts)
			}
			seen[n] = true
		}
		if len(seen) != len(counts) {
			t.Errorf("lottery %d: 200 memoirs rolled counts %v, want all of %v", lottery, seen, counts)
		}
	}
}

// Auto-sale reads the rolled sub-status count (rank - 1): ranks 2 and 3 are
// sub-counts 1 and 2.
func TestPartsDropSaleByRolledRank(t *testing.T) {
	g := &PossessionGranter{
		PartsById: map[int32]PartsRef{
			1: {PartsGroupId: 1, RarityType: 20, PartsInitialLotteryId: 3, PartsStatusMainLotteryGroupId: 21, PartsStatusSubLotteryGroupId: 2},
		},
		PartsSellPriceL1ByRarity: map[int32]int32{20: 100},
		GoldConsumableItemId:     1,
	}
	u := SeedUserState(1, "u", 0, model.DefaultPlatform)
	gold := u.ConsumableItems[1]
	sold := 0
	for range 300 {
		if g.GrantOrSellPartsDrop(u, model.PossessionTypeParts, 1, map[int32]bool{20: true}, map[int32]bool{1: true, 2: true}, 1000) {
			sold++
		}
	}
	if sold == 0 || sold == 300 || len(u.Parts) != 300-sold || u.ConsumableItems[1]-gold != int32(sold)*100 {
		t.Fatalf("sold %d, kept %d, gold +%d", sold, len(u.Parts), u.ConsumableItems[1]-gold)
	}
	for uuid := range u.Parts {
		if n := subStatuses(u, uuid); n < 3 {
			t.Fatalf("kept a rank-%d memoir chosen for sale", n+1)
		}
	}
}
