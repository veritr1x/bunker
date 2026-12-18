package masterdata

import (
	"testing"

	"lunar-tear/server/internal/model"
)

// A repeat Dissenting costume pays its texts and its awakening stone, like the others.
func TestDissentingRepeatsPayAwakeningStones(t *testing.T) {
	loadTestMaster(t)
	dup, err := LoadDupExchange()
	if err != nil {
		t.Fatal(err)
	}
	m := int32(model.PossessionTypeMaterial)
	// Dissenting Traveler has no row: its texts as EnrichDupExchange derives them.
	dup[22001] = []model.DupExchangeEntry{{m, 311019, 10}}
	aerie := append([]model.DupExchangeEntry(nil), dup[21001]...)
	added := AddDupAwakenStones(dup)
	for costume, want := range map[int32][]model.DupExchangeEntry{
		22001: {{m, 311019, 10}, {m, 313022, 1}}, // Dissenting Traveler
		21000: {{m, 311053, 10}, {m, 313016, 1}}, // Dissenting Captain: texts only in the master data
		21001: aerie,                             // The Aerie Warrior: already both
	} {
		got := dup[costume]
		if len(got) != len(want) {
			t.Fatalf("costume %d: %+v, want %+v", costume, got, want)
		}
		for i := range want {
			if got[i] != want[i] {
				t.Fatalf("costume %d: %+v, want %+v", costume, got, want)
			}
		}
	}
	if added < 2 {
		t.Fatalf("added %d stones", added)
	}
	if !IsCostumeLimitBreakMaterial(311019) || IsCostumeLimitBreakMaterial(313022) {
		t.Fatal("texts and stones told apart wrongly")
	}
}
