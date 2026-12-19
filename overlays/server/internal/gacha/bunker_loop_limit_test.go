package gacha

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A multi-step summon with a loop limit closes once the save has gone
// through it that many times, also for a save already past the limit.
func TestStepUpLoopLimit(t *testing.T) {
	masterdata.SetLoopLimitsForTest(map[int32]int32{567001: 12})
	defer masterdata.SetLoopLimitsForTest(nil)
	entry := store.GachaCatalogEntry{GachaId: 567001, GachaModeType: model.GachaModeStepup, MaxStepNumber: 1,
		PricePhases: []store.GachaPricePhaseEntry{{PhaseId: 5670011, StepNumber: 1, PriceType: model.PriceTypeGem, DrawCount: 1}}}
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	user.Gacha.BannerStates[567001] = store.GachaBannerState{GachaId: 567001, StepNumber: 1, LoopCount: 11}
	if _, err := testHandler().HandleDraw(user, entry, 5670011, 1); err != nil {
		t.Fatalf("twelfth loop: %v", err)
	}
	if got := user.Gacha.BannerStates[567001].LoopCount; got != 12 {
		t.Fatalf("loops %d", got)
	}
	if _, err := testHandler().HandleDraw(user, entry, 5670011, 1); err == nil {
		t.Fatal("a thirteenth loop went through")
	}
	user.Gacha.BannerStates[567001] = store.GachaBannerState{GachaId: 567001, StepNumber: 1, LoopCount: 20}
	if _, err := testHandler().HandleDraw(user, entry, 5670011, 1); err == nil {
		t.Fatal("a save past the limit drew")
	}
}
