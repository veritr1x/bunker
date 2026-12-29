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
		events := []byte(`{"records":[{"id":510,"name":"Crossover","matched_text_key":"quest.event.chapter_title.500"}]}`)
		if err := os.WriteFile(filepath.Join(folder, "event_quests.json"), events, 0600); err != nil {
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
		f := filterSnapshot{names: names}
		f.questSource(md.EntityMEventQuestChapter{EventQuestChapterId: 10000510, NameEventQuestTextId: 500, EventQuestType: 1})
		if got := f.out.String(); got != "-2\t2\t10000510\t1\tCrossover\n" {
			t.Errorf("missing rerun title in %s: %q", tc.names, got)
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

func TestFilterExchangeSources(t *testing.T) {
	premium := func(id int32, art string, end int64) store.GachaCatalogEntry {
		return store.GachaCatalogEntry{GachaId: id, BannerAssetName: art, GachaLabelType: model.GachaLabelPremium,
			IsUserGachaUnlock: true, MedalConsumableItemId: 70, EndDatetime: end}
	}
	f := filterSnapshot{now: 100, u: &store.UserState{}, cat: &runtime.Catalogs{
		GachaEntries: []store.GachaCatalogEntry{premium(4, "one", 100), premium(5, "one", 110), premium(6, "one", 120), premium(7, "two", 120)},
		Shop: &md.ShopCatalog{
			Items: map[int32]md.EntityMShopItem{
				1: {PriceType: model.PriceTypeConsumableItem, PriceId: 70},
				2: {PriceType: model.PriceTypeGem, PriceId: 70},
			},
			ExchangeShopCells: map[int32][]md.ExchangeShopCell{80: {{ShopItemId: 1}, {ShopItemId: 1}}, 81: {{ShopItemId: 2}}},
		},
	}}
	rows := []filterRequest{{81, 0}, {80, 0}, {82, 0}, {83, 0}}
	f.exchangeSources(rows, []md.EntityMEventQuestChapter{
		{EventQuestChapterId: 510, EventQuestLinkId: 2, EndDatetime: 100},
		{EventQuestChapterId: 10000510, EventQuestLinkId: 2, EndDatetime: 101},
		{EventQuestChapterId: 302, EventQuestLinkId: 3, EndDatetime: 101},
	}, []md.EntityMEventQuestLink{
		{EventQuestLinkId: 2, DestinationDomainType: 3, DestinationDomainId: 82},
		{EventQuestLinkId: 3, DestinationDomainType: 1, DestinationDomainId: 83},
	})
	if got := f.out.String(); got != "-1\t1\t1\t5\n-1\t1\t1\t7\n-1\t2\t2\t10000510\n" {
		t.Fatalf("incorrect source links: %q", got)
	}
	f.out.Reset()
	f.text = &gameText{}
	rows[0].category = restoreQuests | restorePremium | 256
	f.exchangeSources(rows, []md.EntityMEventQuestChapter{
		{EventQuestChapterId: 510, EventQuestType: 1, EndDatetime: 100},
		{EventQuestChapterId: 511, EventQuestType: 1, EndDatetime: 110},
	}, nil)
	// A matching unlinked row matters when deciding whether the entire
	// choice would be empty. Duplicates and expired rows don't count.
	if got := f.out.String(); got != "-2\t1\t5\t0\tone\n-2\t1\t7\t0\ttwo\n-2\t2\t511\t1\t\n-4\t0\t0\t\n-1\t1\t1\t5\n-1\t1\t1\t7\n" {
		t.Fatalf("incorrect startup rows: %q", got)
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
	f.out.Reset()
	f.drawOptions(sourceDetail, e.GachaId, &e)
	want := "-2\t1\t112233\t384\t\n-3" + rows[0][1:] + "\n-3" + rows[1][1:] + "\n"
	if got := f.out.String(); got != want {
		t.Fatalf("restored price options differ from Summons: %q", got)
	}
}
