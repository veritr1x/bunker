package masterdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func stepUpEntry(id int32, steps int) store.GachaCatalogEntry {
	e := store.GachaCatalogEntry{GachaId: id, GachaModeType: model.GachaModeStepup, MaxStepNumber: int32(steps)}
	for n := 1; n <= steps; n++ {
		e.PricePhases = append(e.PricePhases, store.GachaPricePhaseEntry{PhaseId: id*model.PhaseIdMultiplier + int32(n), StepNumber: int32(n)})
	}
	return e
}

func addedSteps(t *testing.T, file summonRulesFile, id int32) []ruleStep {
	t.Helper()
	for _, n := range file.New {
		if n.Id == id {
			return n.Steps
		}
	}
	t.Fatalf("summon %d not added", id)
	return nil
}

func hasItem(s ruleStep, id, n int32) bool {
	for _, it := range s.Items {
		if it.Id == id && it.Count == n {
			return true
		}
	}
	return false
}

// The paid multi-step summons give what their notices list.
func TestStepUpsFollowTheirNotices(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	// Notice 1115: a ★3 weapon on the 10th in steps 1-2; only steps 1-2 have the doubled rate.
	s := addedSteps(t, file, 563001)
	if s[0].Guar != "r3w" || s[1].Guar != "r3w" || s[2].Rate != 0 || s[2].Guar != "set10:feat" {
		t.Errorf("563001: %+v", s)
	}
	// Notice 1380: a ★3 on the 10th in step 1; step 2 also gives 20 of each weapon-skill material.
	for _, id := range []int32{586001, 587001} {
		s := addedSteps(t, file, id)
		if s[0].Guar != "r3" || !hasItem(s[1], 300017, 20) || !hasItem(s[1], 302024, 20) || len(s[1].Items) != 20 {
			t.Errorf("%d: %+v", id, s)
		}
	}
	// Notices 1336 and 1380: the same three steps, each week's character in step 3.
	for id, costume := range map[int32]int32{580001: 35032, 588001: 34044} {
		s := file.Rules[id].Steps
		if len(s) != 3 || s[0].Guar != "r3" || s[1].Guar != "set10:feat" || !hasItem(s[1], 314001, 1) || !hasItem(s[1], 302002, 20) ||
			s[2].Guar != "set10" || len(s[2].Set) != 1 || s[2].Set[0] != costume {
			t.Errorf("%d: %+v", id, s)
		}
	}
	if s := file.Rules[588001].Steps; !hasItem(s[1], 325001, 10) {
		t.Errorf("588001 step 2: no Adamant: %+v", s[1])
	}
	if s := file.Rules[580001].Steps; hasItem(s[1], 325001, 10) {
		t.Errorf("580001 step 2: notice 1336 gives no Adamant: %+v", s[1])
	}
}

// Notice 1166: a ★4 character drawn in steps 1, 3 and 5 is a featured one,
// and after twelve times through step 5 the summon closes.
func TestAgainIntoFantasyFeaturesAndStopsAfterTwelveLoops(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	defer SetPhaseRulesForTest(nil)
	defer SetLoopLimitsForTest(nil)
	loopLimits = map[int32]int32{}
	got := applySummonRules([]store.GachaCatalogEntry{stepUpEntry(567001, 5)}, map[int32]summonRule{567001: file.Rules[567001]})[0]
	prices := []int32{2000, 0, 3000, 0, 5000}
	for i, p := range got.PricePhases {
		rule, _ := PhaseRuleFor(p.PhaseId)
		if p.Price != prices[i] || rule.Feat4 != (i%2 == 0) {
			t.Errorf("step %d: %+v feat4 %v", i+1, p, rule.Feat4)
		}
		if i < 4 && p.FixedRarityMin != model.RaritySRare {
			t.Errorf("step %d: no ★3 guarantee: %+v", i+1, p)
		}
	}
	if StepLoopsDone(567001, 11) || !StepLoopsDone(567001, 12) || !StepLoopsDone(567001, 13) {
		t.Fatal("loop limit is not twelve")
	}
	if StepLoopsDone(557001, 100) {
		t.Fatal("a summon without a limit closed")
	}
}
