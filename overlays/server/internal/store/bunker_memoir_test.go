package store

import (
	"testing"

	"lunar-tear/server/internal/model"
)

func memoirGranter() *PossessionGranter {
	g := &PossessionGranter{PartsById: map[int32]PartsRef{}}
	for lottery := int32(1); lottery <= 5; lottery++ {
		g.PartsById[lottery] = PartsRef{PartsGroupId: 1, RarityType: 10, PartsInitialLotteryId: lottery, PartsStatusMainLotteryGroupId: 11, PartsStatusSubLotteryGroupId: 1}
	}
	return g
}

func subStatuses(u *UserState, uuid string) int {
	n := 0
	for k := range u.PartsStatusSubs {
		if k.UserPartsUuid == uuid {
			n++
		}
	}
	return n
}

// The game opens a memoir's menu only when it has a sub-status. Rank 1 rolls
// one; rank 2 rolls none (partslottery) and gets one anyway.
func TestNewMemoirHasASubStatus(t *testing.T) {
	g := memoirGranter()
	for _, partsId := range []int32{1, 2} {
		for range 50 {
			u := SeedUserState(1, "u", 0, model.DefaultPlatform)
			g.GrantParts(u, partsId, 1000)
			for uuid := range u.Parts {
				if n := subStatuses(u, uuid); n != 1 {
					t.Fatalf("parts %d: memoir has %d sub-statuses, want 1", partsId, n)
				}
			}
		}
	}
}

func TestMemoirWithoutSubStatusIsRepaired(t *testing.T) {
	g := memoirGranter()
	u := SeedUserState(1, "u", 0, model.DefaultPlatform)
	u.Parts["bare"] = PartsState{UserPartsUuid: "bare", PartsId: 1, Level: 1}
	u.Parts["fine"] = PartsState{UserPartsUuid: "fine", PartsId: 1, Level: 1}
	u.PartsStatusSubs[PartsStatusSubKey{UserPartsUuid: "fine", StatusIndex: 1}] = PartsStatusSubState{UserPartsUuid: "fine", StatusIndex: 1, PartsStatusSubLotteryId: 9}
	if n := g.RepairMemoirSubStatuses(u, 1000); n != 1 {
		t.Fatalf("repaired %d, want 1", n)
	}
	if subStatuses(u, "bare") != 1 || subStatuses(u, "fine") != 1 {
		t.Fatalf("sub-statuses bare=%d fine=%d, want 1 each", subStatuses(u, "bare"), subStatuses(u, "fine"))
	}
	if sub := u.PartsStatusSubs[PartsStatusSubKey{UserPartsUuid: "bare", StatusIndex: 1}]; sub.PartsStatusSubLotteryId < 1 || sub.PartsStatusSubLotteryId > 9 || sub.StatusChangeValue <= 0 {
		t.Fatalf("repaired sub-status %+v is not a band-1 roll", sub)
	}
	if n := g.RepairMemoirSubStatuses(u, 2000); n != 0 {
		t.Fatalf("repaired %d on the second start", n)
	}
}
