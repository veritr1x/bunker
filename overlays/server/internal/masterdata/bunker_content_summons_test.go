package masterdata

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A day in 2026, the calendar off.
const contentNow int64 = 1796000000000

// contentCatalog is what the catalog holds with the calendar off once
// Content made the game data with Summons on None: home banner summons 34
// and 38 closed by the patcher, a weekly summon (10001) the game data has by
// its medal only, and every summon summon_rules.json adds (twin 35 runs on
// 34's dates, 39 on 38's; 59 and 123 are open from 1999 to 2099).
func contentCatalog(t *testing.T) ([]store.GachaCatalogEntry, summonRulesFile, map[int32]bool, map[int32]bool) {
	t.Helper()
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	home := func(id int32) store.GachaCatalogEntry {
		e := basicEntry(id)
		e.GachaLabelType, e.BannerAssetName = model.GachaLabelPremium, "limited_"+itoa(id)
		e.StartDatetime, e.EndDatetime = alwaysOpenStart, patcherExpiry
		return e
	}
	weekly := basicEntry(10001)
	weekly.GachaLabelType, weekly.BannerAssetName = model.GachaLabelPremium, "limited_10001"
	weekly.StartDatetime, weekly.EndDatetime = 1640000000000, alwaysOpenEnd
	entries := []store.GachaCatalogEntry{home(34), home(38), weekly}
	dataIds := map[int32]bool{34: true, 38: true, 10001: true}
	bannered := map[int32]bool{34: true, 38: true}
	entries = addNewSummonsFor(entries, file, 0, false)
	return entries, file, dataIds, bannered
}

func itoa(id int32) string { b, _ := json.Marshal(id); return string(b) }

func TestContentDetailsKeepLineupsSeparateFromSharedShops(t *testing.T) {
	old := onlyLineups
	onlyLineups = map[int32]bool{424: true, 425: true}
	t.Cleanup(func() { onlyLineups = old })
	paid := store.GachaPricePhaseEntry{PriceType: model.PriceTypePaidGem, Price: 3000, DrawCount: 10,
		LimitExecCount: 2, FixedRarityMin: 30, FixedCount: 1,
		Bonuses: []store.GachaBonusEntry{{PossessionType: 5, PossessionId: 501001, Count: 2}}}
	free := store.GachaPricePhaseEntry{StepNumber: 1, PriceType: model.PriceTypeGem, DrawCount: 10, LimitExecCount: 1}
	ticket := store.GachaPricePhaseEntry{PriceType: model.PriceTypeConsumableItem, Price: 1, PriceId: 12, DrawCount: 1}
	entries := []store.GachaCatalogEntry{
		{GachaId: 424, BannerAssetName: "limited_424", MedalConsumableItemId: 8109, GachaLabelType: model.GachaLabelPremium,
			GachaAutoResetType: model.GachaAutoResetDaily, PricePhases: []store.GachaPricePhaseEntry{paid, ticket}},
		{GachaId: 425, BannerAssetName: "limited_425", MedalConsumableItemId: 8109, GachaLabelType: model.GachaLabelPremium,
			GachaModeType: model.GachaModeStepup, PricePhases: []store.GachaPricePhaseEntry{free}},
		{GachaId: 426, GachaLabelType: model.GachaLabelPremium, PricePhases: []store.GachaPricePhaseEntry{ticket}},
		{GachaId: 427, PricePhases: []store.GachaPricePhaseEntry{paid}},
	}
	a := GachaPoolItem{PossessionId: 32020, RarityType: model.RaritySSRare}
	b := GachaPoolItem{PossessionId: 32019}
	banner := func() *BannerPool {
		return &BannerPool{CostumesByRarity: map[int32][]GachaPoolItem{model.RaritySSRare: {a, b}}}
	}
	pool := &GachaCatalog{
		FeaturedByGacha: map[int32]FeaturedSet{
			424: {Costumes: []GachaPoolItem{a, b}, Weapons: []GachaPoolItem{{PossessionId: 320401}}},
			425: {Costumes: []GachaPoolItem{b}},
		},
		BannerPools: map[int32]*BannerPool{424: banner(), 425: banner()},
	}
	pool.applyOnlyLineups()
	details := summonDetails(entries, pool)
	left, right := details[424], details[425]
	if len(details) != 2 || left.Medal != 8109 || right.Medal != left.Medal || left.Asset != "limited_424" ||
		!left.Only || right.Only || fmt.Sprint(left.Costumes, left.Weapons, right.Costumes) != "[32020] [320401] [32019]" {
		t.Fatalf("wrong lineup or included a ticket-only/non-premium summon: %+v", details)
	}
	if len(left.Draws) != 2 || len(right.Draws) != 1 {
		t.Fatalf("wrong number of options: %+v", details)
	}
	draw, step := left.Draws[0], right.Draws[0]
	if draw.Price != 3000 || draw.Currency != model.PriceTypePaidGem || draw.Draws != 10 || draw.Stars != 3 ||
		draw.Fixed != 1 || draw.Limit != 2 || !draw.Daily || len(draw.Bonuses) != 1 || draw.Bonuses[0].Count != 2 ||
		left.Draws[1].Item != 12 || step.Step != 1 || step.Price != 0 || step.Limit != 0 {
		t.Fatalf("wrong draw options: %+v", details)
	}
}

func TestContentPaidFilterUsesTheCostOfGemDraws(t *testing.T) {
	paid := store.GachaPricePhaseEntry{PriceType: model.PriceTypePaidGem, Price: 3000}
	bonus := store.GachaPricePhaseEntry{PriceType: model.PriceTypeGem}
	regular := store.GachaPricePhaseEntry{PriceType: model.PriceTypeGem, Price: 1500}
	ticket := store.GachaPricePhaseEntry{PriceType: model.PriceTypeConsumableItem, Price: 1}
	banner := func(id int32, phases ...store.GachaPricePhaseEntry) store.GachaCatalogEntry {
		return store.GachaCatalogEntry{GachaId: id, GachaLabelType: model.GachaLabelPremium, PricePhases: phases}
	}
	entries := []store.GachaCatalogEntry{banner(1, paid), banner(2, paid, bonus), banner(3, ticket, paid),
		banner(4, paid, regular), banner(5, ticket), banner(6, bonus), banner(7)}
	if result := fmt.Sprint(paidOnly(entries)); result != "[1 2 3]" {
		t.Errorf("wrong paid gem filter %s", result)
	}
}

// ticketSummons are the summons every draw of which takes a ticket
// (summon_rules.json: the guaranteed-summon ticket summons).
var ticketSummons = []int32{970001, 970002, 970003, 970004, 970005, 970006, 970007, 970008, 970009, 970010, 970011}

func ids(set map[int32]bool) []int32 {
	out := []int32{}
	for id := range set {
		out = append(out, id)
	}
	sort.Slice(out, func(a, b int) bool { return out[a] < out[b] })
	return out
}

func openPremium(entries []store.GachaCatalogEntry, now int64) map[int32]bool {
	out := map[int32]bool{}
	for _, e := range entries {
		if e.GachaLabelType == model.GachaLabelPremium && e.StartDatetime <= now && now < e.EndDatetime {
			out[e.GachaId] = true
		}
	}
	return out
}

func withContent(t *testing.T, choice string) string {
	t.Helper()
	dir := t.TempDir()
	if choice != "" {
		if err := os.WriteFile(filepath.Join(dir, contentFileName), []byte(choice), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	SetContentDir(dir)
	t.Cleanup(func() { SetContentDir("") })
	return dir
}

func withBanners(t *testing.T, bannered map[int32]bool, patched bool) {
	t.Helper()
	homeBanners = func() (map[int32]bool, bool) { return bannered, patched }
	t.Cleanup(func() { homeBanners = bannerState })
}

// Summons on None: the summons the server added and those the game data has
// by their medal only closed with the home banners' (a player saw the 1st
// Anniversary "Up to 220 Free Summons", Yuletide Wishes and more on the
// Summons screen with None). The event summons stay.
func TestContentNoneClosesEverySummonBeyondTheHomeBanners(t *testing.T) {
	entries, file, dataIds, bannered := contentCatalog(t)
	if open := openPremium(entries, contentNow); !open[59] || !open[123] || !open[10001] {
		t.Fatalf("the added and weekly summons should be open before Content: %v", open)
	}
	withContent(t, `{"summons": {"mode": "none", "open": [200003]}}`)
	withBanners(t, bannered, true)
	entries = applyContent(entries, file, dataIds, false, contentNow)
	// The ticket summons stay: the game's Summons screen opens on its Premium
	// tab and showed fog, no tabs and no list with no premium summon at all.
	open := openPremium(entries, contentNow)
	if fmt.Sprint(ids(open)) != fmt.Sprint(ticketSummons) {
		t.Fatalf("open with Summons on None: %v, want the ticket summons %v", ids(open), ticketSummons)
	}
	for _, e := range entries {
		if e.GachaId == 200003 && !(e.StartDatetime <= contentNow && contentNow < e.EndDatetime) {
			t.Fatalf("the event summon closed: %+v", e)
		}
	}
}

// Choose: only the chosen summons, also a paid-only twin of a home banner's
// summon the patcher closed (it runs on that summon's dates otherwise).
func TestContentChooseOpensOnlyTheChosenSummons(t *testing.T) {
	entries, file, dataIds, bannered := contentCatalog(t)
	withContent(t, `{"summons": {"mode": "choose", "open": [123, 35]}}`)
	withBanners(t, bannered, true)
	entries = applyContent(entries, file, dataIds, false, contentNow)
	open := openPremium(entries, contentNow)
	if len(open) != 2+len(ticketSummons) || !open[123] || !open[35] {
		t.Fatalf("open: %v", open)
	}
}

func TestContentAllKeepsOlderSummonsSelectable(t *testing.T) {
	entries, file, dataIds, bannered := contentCatalog(t)
	for id, asset := range map[int32]string{10094: "limited_10094", 10107: "limited_10094", 410: "limited_410", 433: "limited_410"} {
		entries = append(entries, store.GachaCatalogEntry{GachaId: id, GachaLabelType: model.GachaLabelPremium,
			BannerAssetName: asset, StartDatetime: alwaysOpenStart, EndDatetime: alwaysOpenEnd})
	}
	dir := withContent(t, `{"summons":{"mode":"all"}}`)
	withBanners(t, bannered, true)
	entries = applyContent(entries, file, dataIds, false, contentNow)
	open := openPremium(entries, contentNow)
	if open[10001] || open[59] || !open[123] || open[10094] || open[10107] || open[410] || !open[433] {
		t.Fatal("default must close earlier runs and their aliases while keeping the distinct latest run")
	}
	var list struct{ Summons []summonListItem }
	raw, err := os.ReadFile(filepath.Join(dir, summonListFileName))
	if err != nil || json.Unmarshal(raw, &list) != nil {
		t.Fatal("missing summon list")
	}
	listed := map[int32]bool{}
	for _, item := range list.Summons {
		listed[item.Id] = true
	}
	if !listed[10001] || !listed[59] {
		t.Fatal("older runs missing from picker")
	}
	var choice contentChoice
	choice.Summons.Mode, choice.Summons.Open = "choose", []int32{10001, 59}
	entries = applyContentSummons(entries, beyondHomeBanners(entries, dataIds, bannered), choice, false, contentNow)
	if open = openPremium(entries, contentNow); !open[10001] || !open[59] || open[123] {
		t.Fatal("explicit earlier runs did not reopen")
	}
}

// No choice (a preset, the calendar) and game data Content did not make
// leave the summons as they are.
func TestContentLeavesTheSummonsWithoutItsChoice(t *testing.T) {
	for name, c := range map[string]struct {
		choice  string
		patched bool
	}{
		"pristine all": {`{"summons": {"mode": "all", "open": []}}`, false},
		"no choice":    {"", true},
		"another data": {`{"summons": {"mode": "none", "open": []}}`, false},
	} {
		entries, file, dataIds, bannered := contentCatalog(t)
		before := openPremium(entries, contentNow)
		withContent(t, c.choice)
		withBanners(t, bannered, c.patched)
		after := openPremium(applyContent(entries, file, dataIds, false, contentNow), contentNow)
		if len(after) != len(before) {
			t.Errorf("%s: %d open, %d before", name, len(after), len(before))
		}
	}
}

// With the calendar on the notice windows move the summons; a summon Content
// closed is not opened by them: a home banner's the patcher closed, and one
// beyond the home banners (applyContent comes after them).
func TestContentClosedSummonStaysClosedUnderNoticeWindows(t *testing.T) {
	entries, file, dataIds, bannered := contentCatalog(t)
	// 900: a home banner's summon the patcher closed; 10002: a weekly summon.
	entries = append(entries,
		store.GachaCatalogEntry{GachaId: 900, GachaLabelType: model.GachaLabelPremium, BannerAssetName: "limited_900",
			StartDatetime: alwaysOpenStart, EndDatetime: patcherExpiry},
		store.GachaCatalogEntry{GachaId: 10002, GachaLabelType: model.GachaLabelPremium, BannerAssetName: "limited_10002",
			StartDatetime: alwaysOpenStart, EndDatetime: alwaysOpenEnd})
	dataIds[900], bannered[900], dataIds[10002] = true, true, true
	window := summonRule{Start: 1700000000000, End: 1701000000000}
	entries = applyNoticeWindows(entries, map[int32]summonRule{900: window, 10002: window}, 0, true)
	withContent(t, `{"summons": {"mode": "none", "open": []}}`)
	withBanners(t, bannered, true)
	entries = applyContent(entries, file, dataIds, true, window.Start+1)
	if open := openPremium(entries, window.Start+1); open[900] || open[10002] {
		t.Fatalf("open in their notice window with Summons on None: %v", open)
	}
}

// The list Content shows: one summon per playable run beyond the home
// banners, a twin naming the home banner summon it runs with, when each first
// ran (an added summon's own window, not its calendar-off 1999) and which
// summons take paid gems only, so Content tells apart summons of one name.
func TestContentListsTheSummonsBeyondTheHomeBanners(t *testing.T) {
	entries, file, dataIds, bannered := contentCatalog(t)
	// 159: a home banner's summon whose only rows are parked in 2099.
	entries = append(entries, store.GachaCatalogEntry{GachaId: 159, GachaLabelType: model.GachaLabelPremium, BannerAssetName: "limited_159",
		StartDatetime: 4090788000000, EndDatetime: 4093228799000})
	dataIds[159], bannered[159] = true, true
	dir := withContent(t, "")
	withBanners(t, bannered, true)
	applyContent(entries, file, dataIds, false, contentNow)
	raw, err := os.ReadFile(filepath.Join(dir, summonListFileName))
	if err != nil {
		t.Fatal(err)
	}
	var list struct {
		Summons []summonListItem
		Homes   []int32
		Paid    []int32
	}
	if err := json.Unmarshal(raw, &list); err != nil {
		t.Fatal(err)
	}
	if fmt.Sprint(list.Homes) != "[34 38]" {
		t.Errorf("home banners' summons the server shows: %v", list.Homes)
	}
	byId, arts := map[int32]summonListItem{}, map[string]bool{}
	for _, s := range list.Summons {
		key := SummonRunKey(s.Id, s.Asset)
		if arts[key] {
			t.Errorf("run %s listed twice", key)
		}
		byId[s.Id], arts[key] = s, true
	}
	if _, ok := byId[34]; ok {
		t.Error("a home banner summon is listed")
	}
	for _, id := range []int32{506, 507, 9505061, 9505062, 9505071, 9505072} {
		if byId[id].Id != id || byId[id].Start == 0 {
			t.Errorf("missing Healer/Support run %d: %+v", id, byId[id])
		}
	}
	if byId[10001].Asset != "limited_10001" || byId[123].Id != 123 || byId[35].Follows != 34 || byId[59].Follows != 0 {
		t.Errorf("list: 10001 %+v, 123 %+v, 35 %+v, 59 %+v", byId[10001], byId[123], byId[35], byId[59])
	}
	if byId[123].Start != 1640311200000 || byId[10001].Start != 1640000000000 || byId[35].Start != 0 {
		t.Errorf("first runs: 123 %d, 10001 %d, 35 %d (it runs on 34's dates)", byId[123].Start, byId[10001].Start, byId[35].Start)
	}
	paid := map[int32]bool{}
	for _, id := range list.Paid {
		paid[id] = true
	}
	if !paid[35] || paid[34] || paid[123] || paid[10001] {
		t.Errorf("paid-only summons: %v", list.Paid)
	}
	if _, ok := byId[200003]; ok {
		t.Error("an event summon is listed")
	}
	if _, ok := byId[970001]; ok {
		t.Error("a ticket summon is listed")
	}
}

func TestContentSeparatesHealerSupportRuns(t *testing.T) {
	for _, chosen := range []int32{506, 9505061, 9505062, 507, 9505071, 9505072} {
		entries, _, dataIds, bannered := contentCatalog(t)
		var choice contentChoice
		choice.Summons.Mode = "choose"
		choice.Summons.Open = []int32{chosen}
		governed := beyondHomeBanners(entries, dataIds, bannered)
		for _, e := range applyContentSummons(entries, governed, choice, false, contentNow) {
			if e.BannerAssetName == "limited_506" || e.BannerAssetName == "limited_507" {
				if (e.EndDatetime > contentNow) != (e.GachaId == chosen) {
					t.Errorf("selected %d, wrong availability for %d", chosen, e.GachaId)
				}
			}
		}
	}
}

func TestFilterCostumesByRun(t *testing.T) {
	dir := t.TempDir()
	SetContentDir(dir)
	t.Cleanup(func() { SetContentDir("") })
	entries := []store.GachaCatalogEntry{
		{GachaId: 1, BannerAssetName: "shared", PromotionItems: []store.GachaPromotionItem{{PossessionType: 1, PossessionId: 99}}},
		{GachaId: 2, BannerAssetName: "shared"},
	}
	hero := GachaPoolItem{PossessionType: 1, PossessionId: 44}
	pool := &GachaCatalog{
		FeaturedByGacha: map[int32]FeaturedSet{2: {Costumes: []GachaPoolItem{hero}}},
		BannerPools:     map[int32]*BannerPool{2: {Featured: []GachaPoolItem{hero, {PossessionType: 2, PossessionId: 33}}}},
	}
	writeFilterCostumes(entries, pool)
	raw, err := os.ReadFile(filepath.Join(dir, "summon-filter.json"))
	if err != nil {
		t.Fatal(err)
	}
	var index map[string][]int32
	if json.Unmarshal(raw, &index) != nil || index["1:shared"] == nil || len(index["1:shared"]) != 0 || len(index["2:shared"]) != 1 || index["2:shared"][0] != 44 {
		t.Fatal(string(raw))
	}
}
