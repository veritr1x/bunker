package masterdata

import (
	"slices"
	"testing"
)

func TestPartsRunsAndVariants(t *testing.T) {
	parts := &PartsCatalog{PartsById: map[int32]EntityMParts{}, PartsSeriesByGroupId: map[int32]int32{1: 7, 2: 7, 3: 7, 4: 8}}
	for group := int32(1); group <= 4; group++ {
		for rarity := int32(30); rarity <= 40; rarity += 10 {
			for rank := int32(1); rank <= 5; rank++ {
				id := group*100 + rarity + rank
				parts.PartsById[id] = EntityMParts{PartsId: id, RarityType: rarity, PartsGroupId: group, PartsInitialLotteryId: rank}
			}
		}
	}
	parts.IndexVariants()
	drop := func(id, partsId int32) EntityMBattleDropReward {
		return EntityMBattleDropReward{BattleDropRewardId: id, PossessionType: 4, PossessionId: partsId, Count: 1}
	}
	rewards := []EntityMBattleDropReward{
		drop(3, 344), drop(1, 144), drop(2, 244), // one run, out of order
		drop(4, 444),               // another series
		drop(5, 145), drop(6, 245), // another rank
		drop(8, 335), // a gap
		{BattleDropRewardId: 9, PossessionType: 6, PossessionId: 1},
	}
	runs := buildPartsRuns(rewards, parts)
	want := map[int32][]int32{1: {144, 244, 344}, 2: {144, 244, 344}, 3: {144, 244, 344}, 4: {444}, 5: {145, 245}, 6: {145, 245}, 8: {335}}
	if len(runs) != len(want) {
		t.Fatalf("runs %v, want %v", runs, want)
	}
	for id, w := range want {
		if !slices.Equal(runs[id], w) {
			t.Errorf("row %d: run %v, want %v", id, runs[id], w)
		}
	}

	lotteries := buildDropInitialLotteries(rewards, parts)
	if w := []PartsLotteryWeight{{4, 4}, {5, 2}}; !slices.Equal(lotteries[40], w) {
		t.Errorf("SS-rare drop ranks %v, want %v", lotteries[40], w)
	}
	if w := []PartsLotteryWeight{{5, 1}}; !slices.Equal(lotteries[30], w) {
		t.Errorf("S-rare drop ranks %v, want %v", lotteries[30], w)
	}

	if got := parts.PartsIdAtRarity(244, 30); got != 234 {
		t.Errorf("PartsIdAtRarity(244, S-rare) = %d, want 234", got)
	}
	if got := parts.PartsIdAtLottery(241, 5); got != 245 {
		t.Errorf("PartsIdAtLottery(241, 5) = %d, want 245", got)
	}
	if got := parts.PartsIdAtRarity(244, 20); got != 0 {
		t.Errorf("PartsIdAtRarity with no row = %d, want 0", got)
	}
}
