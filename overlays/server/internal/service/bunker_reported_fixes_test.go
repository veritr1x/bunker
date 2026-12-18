package service

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

func TestHardExplorePaysTenTimesStamina(t *testing.T) {
	normal := masterdata.EntityMExplore{ExploreId: 1, ConsumeItemCount: 1, RewardLotteryCount: 1}
	hard := masterdata.EntityMExplore{ExploreId: 11, ConsumeItemCount: 10, RewardLotteryCount: 11}
	for rank := range 6 {
		if n, h := exploreRunStamina(normal, rank), exploreRunStamina(hard, rank); h != 10*n || n != exploreStamina(rank) {
			t.Fatalf("grade %d: normal %d, hard %d", rank, n, h)
		}
	}
}

func TestLostItemPileCountsItsItems(t *testing.T) {
	const minute = 60_000
	pile := masterdata.EntityMGimmickInterval{GimmickId: 21012002, InitialValue: 2, MaxValue: 5, IntervalValue: 1680}
	now := int64(1_700_000_000_000)
	last := store.GimmickOrnamentProgressState{BaseDatetime: now - 3*1680*minute - 1}
	for _, c := range []struct {
		name   string
		before store.GimmickOrnamentProgressState
		tapped bool
		want   int32
	}{
		{"first tap", store.GimmickOrnamentProgressState{}, false, 2},
		{"three intervals since", last, true, 3},
		{"a week since", store.GimmickOrnamentProgressState{BaseDatetime: now - 7*24*60*minute}, true, 5},
		{"just tapped", store.GimmickOrnamentProgressState{BaseDatetime: now - minute}, true, 1},
	} {
		if got := lostItemPile(pile, true, c.before, c.tapped, now); got != c.want {
			t.Errorf("%s: %d items, want %d", c.name, got, c.want)
		}
	}
	if got := lostItemPile(masterdata.EntityMGimmickInterval{}, false, last, true, now); got != 1 {
		t.Errorf("no interval row: %d", got)
	}
}
