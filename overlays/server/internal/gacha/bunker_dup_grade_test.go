package gacha

import (
	"os"
	"testing"

	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
)

func TestRepeatRankPaysTheOriginalTexts(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	m := int32(model.PossessionTypeMaterial)
	// The Aerie Warrior's texts and stone.
	exchange := []model.DupExchangeEntry{
		{PossessionType: m, PossessionId: 311064, Count: 10},
		{PossessionType: m, PossessionId: 313017, Count: 1},
	}
	for grade, texts := range map[int32]int32{0: 10, 1: 20, 2: 16, 3: 14, 4: 12, 5: 10, 6: 10} {
		got := gradedExchange(exchange, grade)
		if got[0].Count != texts || got[1].Count != 1 {
			t.Errorf("grade %d: %+v, want %d texts and 1 stone", grade, got, texts)
		}
	}
	if exchange[0].Count != 10 {
		t.Fatal("the costume's exchange itself changed")
	}
}

func TestRepeatRanksFollowTheNoticesRates(t *testing.T) {
	count := func(gachaId int32) map[int32]int {
		got := map[int32]int{}
		for roll := range 100 {
			got[repeatGrade(gachaId, func(n int) int {
				if n != 100 {
					t.Fatalf("rolled out of %d, want 100", n)
				}
				return roll
			})]++
		}
		return got
	}
	regular := count(616)
	for rank, want := range map[int32]int{1: 3, 2: 8, 3: 14, 4: 30, 5: 45} {
		if regular[rank] != want {
			t.Errorf("regular rank %d: %d%%, want %d%%", rank, regular[rank], want)
		}
	}
	weekly := count(10107)
	for rank, want := range map[int32]int{1: 10, 2: 20, 3: 30, 4: 40, 5: 0} {
		if weekly[rank] != want {
			t.Errorf("weekly rank %d: %d%%, want %d%%", rank, weekly[rank], want)
		}
	}
}
