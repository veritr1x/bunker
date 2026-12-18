package gacha

import (
	"os"
	"testing"

	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
)

func TestRepeatGradeMultipliesTexts(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	m := int32(model.PossessionTypeMaterial)
	exchange := []model.DupExchangeEntry{{m, 311064, 10}, {m, 313017, 1}} // The Aerie Warrior's texts and stone
	for grade, texts := range map[int32]int32{0: 10, 1: 10, 2: 20, 5: 50} {
		got := gradedExchange(exchange, grade)
		if got[0].Count != texts || got[1].Count != 1 {
			t.Errorf("grade %d: %+v, want %d texts and 1 stone", grade, got, texts)
		}
	}
	if exchange[0].Count != 10 {
		t.Fatal("the costume's exchange itself changed")
	}
}
