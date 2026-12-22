package masterdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Summon 199's 22 free x10 draws are for the whole run (notice 643: "22 times
// for a total of 220 free summons"), not each day as other free banners.
func TestSummon199LimitIsForTheWholeRun(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	entry := store.GachaCatalogEntry{GachaId: 199, GachaModeType: model.GachaModeBasic,
		GachaAutoResetType: model.GachaAutoResetDaily, GachaAutoResetPeriod: 1,
		PricePhases: []store.GachaPricePhaseEntry{{PhaseId: 1991, PriceType: model.PriceTypeGem, DrawCount: 10, LimitExecCount: 1}}}
	defer SetPhaseRulesForTest(nil)
	got := applySummonRules([]store.GachaCatalogEntry{entry}, map[int32]summonRule{199: file.Rules[199]})[0]
	if got.GachaAutoResetType != model.GachaAutoResetNone || got.GachaAutoResetPeriod != 0 {
		t.Fatalf("reset %d/%d, want none", got.GachaAutoResetType, got.GachaAutoResetPeriod)
	}
	free := got.PricePhases[0]
	if free.Price != 0 || free.DrawCount != 10 || free.LimitExecCount != 22 || !TotalLimit(free.PhaseId) {
		t.Fatalf("free phase %+v, total %v", free, TotalLimit(free.PhaseId))
	}
}

// These catalog offers count the free option over the whole run.
func TestCatalogTotalLimits(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	for id, rule := range file.Rules {
		for _, s := range rule.Steps {
			if s.Total && id != 199 && id != 139 && id != 9000082 {
				t.Errorf("summon %d: total limit", id)
			}
		}
	}
}
