package masterdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A repeat Dissenting costume pays its texts and its awakening stone, like the others.
// The texts come as the server derives them (EnrichDupExchange, as
// LoadRepeatExchange does): Dissenting Traveler has no row in either region,
// and Dissenting Captain has its texts only in Global's master data.
func TestDissentingRepeatsPayAwakeningStones(t *testing.T) {
	loadTestMaster(t)
	pool, err := LoadGachaPool()
	if err != nil {
		t.Fatal(err)
	}
	pool.PruneUnpairedCostumes()
	dup, err := LoadDupExchange()
	if err != nil {
		t.Fatal(err)
	}
	if _, err := EnrichDupExchange(dup, pool); err != nil {
		t.Fatal(err)
	}
	entry := func(id, n int32) model.DupExchangeEntry {
		return model.DupExchangeEntry{PossessionType: int32(model.PossessionTypeMaterial), PossessionId: id, Count: n}
	}
	aerie := append([]model.DupExchangeEntry(nil), dup[21001]...)
	added := AddDupAwakenStones(dup)
	for costume, want := range map[int32][]model.DupExchangeEntry{
		22001: {entry(311019, 10), entry(313022, 1)}, // Dissenting Traveler
		21000: {entry(311053, 10), entry(313016, 1)}, // Dissenting Captain: texts only, in Global's master data
		21001: aerie,                                 // The Aerie Warrior: already both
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

// A repeat costume from a gift, an exchange or a box pays what a summoned
// repeat does, without the summon's grade.
func TestRepeatsPayAsSummonsFromAnySource(t *testing.T) {
	loadTestMaster(t)
	repeat, err := LoadRepeatExchange()
	if err != nil {
		t.Fatal(err)
	}
	entry := func(id, n int32) store.DuplicateExchange {
		return store.DuplicateExchange{PossessionType: model.PossessionTypeMaterial, PossessionId: id, Count: n}
	}
	for costume, want := range map[int32][]store.DuplicateExchange{
		22001: {entry(311019, 10), entry(313022, 1)}, // Dissenting Traveler: no row
		21000: {entry(311053, 10), entry(313016, 1)}, // Dissenting Captain: texts only
	} {
		got := repeat[costume]
		if len(got) != len(want) {
			t.Fatalf("costume %d: %+v, want %+v", costume, got, want)
		}
		for i := range want {
			if got[i] != want[i] {
				t.Fatalf("costume %d: %+v, want %+v", costume, got, want)
			}
		}
	}
	// A story costume the game hands out once still has nothing.
	if got := repeat[10100]; len(got) != 0 {
		t.Fatalf("story costume: %+v", got)
	}
}
