package service

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	md "lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

func TestFilterNameLocations(t *testing.T) {
	for _, tc := range []struct{ save, names, tools string }{
		{"server", "pods", ""},
		{"saves", "tools", ""},
		{"Documents/saves", "Library/LunarTools", "Library/LunarTools"},
		{"save", "save", ""},
	} {
		root := t.TempDir()
		folder := filepath.Join(root, tc.names, "names")
		if err := os.MkdirAll(folder, 0700); err != nil {
			t.Fatal(err)
		}
		data := []byte(`{"records":[{"id":42,"character_name":"Hero","name":"Traveler"}]}`)
		if err := os.WriteFile(filepath.Join(folder, "costumes.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
		tools := ""
		if tc.tools != "" {
			tools = filepath.Join(root, tc.tools)
		}
		names := readFilterNames(filepath.Join(root, tc.save), tools)
		if names[filterKey{1, 42}] != "Hero Traveler" {
			t.Errorf("missing costume name in %s", tc.names)
		}
	}
}

func TestFilterRequest(t *testing.T) {
	token, kind, rows := parseFilterRequest([]byte("137 2 2\n0 4\n102 1\n"))
	if token != 137 || kind != 2 || len(rows) != 2 || rows[0] != (filterRequest{0, 4}) || rows[1] != (filterRequest{102, 1}) {
		t.Fatal(token, kind, rows)
	}
	for _, in := range []string{"1 2 3\n0 3", "1 5 1\n1 2", "9 2 2049", "0 1 1\n123 4", "-1 4 0"} {
		if _, _, got := parseFilterRequest([]byte(in)); got != nil {
			t.Errorf("accepted %q", in)
		}
	}
}

func TestFilterPriceAndStockBands(t *testing.T) {
	f := filterSnapshot{u: &store.UserState{
		Gem:             store.UserGemState{FreeGem: 120, PaidGem: 30},
		ConsumableItems: map[int32]int32{42: 3},
	}}
	for _, tc := range []struct {
		kind, id, price int32
		ok              bool
	}{
		{model.PriceTypeGem, 0, 150, true}, {model.PriceTypeGem, 0, 151, false},
		{model.PriceTypePaidGem, 0, 30, true}, {model.PriceTypePaidGem, 0, 31, false},
		{model.PriceTypeConsumableItem, 42, 3, true}, {model.PriceTypeConsumableItem, 43, 1, false},
		{model.PriceTypePlatformPayment, 42, 0, false}, {0, 0, 0, true},
	} {
		if f.canPay(tc.kind, tc.id, tc.price) != tc.ok {
			t.Errorf("wrong affordability for %+v", tc)
		}
	}
	for v, want := range map[int32]uint32{0: 1, 1: 2, 10: 2, 11: 4, 20: 4, 21: 8} {
		if filterBand(v, 1, 11, 21) != want {
			t.Fatal(v)
		}
	}
	for v, want := range map[int32]uint32{1: 1, 999: 1, 1000: 2, 2999: 2, 3000: 4, 5999: 4, 6000: 8} {
		if filterBand(v, 1000, 3000, 6000) != want {
			t.Fatal(v)
		}
	}
}

func TestFilterRowContents(t *testing.T) {
	f := filterSnapshot{now: 100, names: filterNames{{1, 10}: "Hero\n  Outfit", {2, 11}: "Weapon\tName"}, weapons: map[int32]bool{11: true}}
	var flags uint32
	name := f.reward(1, 10, &flags)
	w := f.reward(2, 11, &flags)
	if flags != fCostumes|fMissingCostume|fWeapons {
		t.Fatalf("flags %x", flags)
	}
	f.add(2, 0, 101, name, w)
	f.add(3, 1, 100)
	f.add(4, 2, neverEnds)
	if s := f.out.String(); s != "2\t0\t101\thero outfit #10 weapon name #11\n3\t1\t0\t\n4\t2\t0\t\n" {
		t.Fatalf("%q", s)
	}
}

func TestFilterDrawOptions(t *testing.T) {
	e := store.GachaCatalogEntry{GachaId: 112233, GachaLabelType: model.GachaLabelPremium, GachaModeType: model.GachaModeBasic,
		MedalConsumableItemId: 20, CeilingCount: 100, EndDatetime: 500,
		PricePhases: []store.GachaPricePhaseEntry{
			{PhaseId: 1, DrawCount: 1, PriceType: model.PriceTypeGem, Price: 300, Bonuses: []store.GachaBonusEntry{{PossessionType: 6, PossessionId: 12}}},
			{PhaseId: 2, DrawCount: 10, PriceType: model.PriceTypeGem, Price: 3000},
			{PhaseId: 3, DrawCount: 1, PriceType: model.PriceTypeConsumableItem, PriceId: 11, Price: 1, FixedCount: 1, FixedRarityMin: int32(model.RaritySSRare), Bonuses: []store.GachaBonusEntry{{PossessionType: 6, PossessionId: 13}}},
		}}
	f := filterSnapshot{now: 100, names: filterNames{{6, 11}: "Ticket", {6, 12}: "Removed", {6, 13}: "Replacement"},
		cat: &runtime.Catalogs{GachaPool: &md.GachaCatalog{}, GachaEntries: []store.GachaCatalogEntry{e}},
		u:   &store.UserState{ConsumableItems: map[int32]int32{11: 1, 20: 100}},
	}
	f.summon(0, e.GachaId)
	rows := strings.Split(strings.TrimSuffix(f.out.String(), "\n"), "\n")
	if len(rows) != 2 || !strings.Contains(rows[0], "replacement #13 ticket #11") || strings.Contains(f.out.String(), "removed") {
		t.Fatalf("wrong ticket replacement: %q", rows)
	}
	var flags uint32
	if _, err := fmt.Sscanf(rows[0], "0\t%d\t500", &flags); err != nil || flags != fRemaining|fAffordable|fHasPity|fPity|fFour|fItems {
		t.Fatalf("wrong ticket flags: %q", rows)
	}
	if _, err := fmt.Sscanf(rows[1], "0\t%d\t500", &flags); err != nil || flags != fRemaining|fHasPity|fPity {
		t.Fatalf("wrong ten draw flags: %q", rows)
	}
}
