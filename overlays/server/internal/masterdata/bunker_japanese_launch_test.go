package masterdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Japan's summons from before medals are offered when a catalog term of
// their own starts with their banner; placeholder rows and banners already
// in the catalog are not.
func TestJapaneseLaunchSummons(t *testing.T) {
	const start, end = int64(1617159600000), int64(1620439199000) // 2021-03-31 03:00 to 05-08 01:59
	banner := func(row, gacha int32, asset string, start, end int64) EntityMMomBanner {
		return EntityMMomBanner{MomBannerId: row, DestinationDomainType: model.MomBannerDomainGacha, DestinationDomainId: gacha,
			BannerAssetName: asset, StartDatetime: start, EndDatetime: end, SortOrderDesc: 750}
	}
	banners := []EntityMMomBanner{
		banner(6, 8, "limited_08", start, end),
		banner(12, 22, "limited_22", start+12*3600000, start+12*3600000), // placeholder: no time open
		banner(7, 9, "limited_09", start+3600000, end),                   // no catalog term starts then
		banner(5, 45, "limited_45", start, end),                          // already in the catalog
		{MomBannerId: 2, DestinationDomainType: 23, DestinationDomainId: 94, BannerAssetName: "event_mom_banner_301", StartDatetime: start, EndDatetime: end},
	}
	terms := []EntityMCatalogTerm{{CatalogTermId: StandardPoolTermId, StartDatetime: start + 3600000}, {CatalogTermId: 3010, StartDatetime: start}}
	got := japaneseLaunchSummons([]store.GachaCatalogEntry{{GachaId: 45}}, banners, terms, 0)
	if len(got) != 2 {
		t.Fatalf("entries %+v", got)
	}
	e := got[1]
	if e.GachaId != 8 || e.BannerAssetName != "limited_08" || e.StartDatetime != start || e.EndDatetime != end ||
		e.GachaLabelType != model.GachaLabelPremium || e.MedalConsumableItemId != 0 || e.CeilingCount != 0 || len(e.PricePhases) == 0 {
		t.Fatalf("summon 8: %+v", e)
	}
	// A default build expires older runs. They must remain available for
	// manual selection without making an expired placeholder selectable.
	closed := []EntityMMomBanner{
		banner(6, 8, "limited_08", start, patcherExpiry),
		banner(20, 31, "limited_31", start, patcherExpiry),
		banner(12, 22, "limited_22", start, patcherExpiry),
		banner(3, 11, "limited_11", start, patcherExpiry),
		banner(18, 30, "limited_30", start, patcherExpiry),
	}
	listed := japaneseLaunchSummons(nil, closed, terms, 0)
	if len(listed) != 2 || listed[0].GachaId != 8 || listed[1].GachaId != 31 ||
		listed[0].EndDatetime != patcherExpiry || listed[1].EndDatetime != patcherExpiry {
		t.Fatalf("closed JP homes: %+v", listed)
	}
	// In a calendar loop the banners' dates are moved, the terms' are not.
	const offset = 300 * 7 * 24 * 3600000
	for i := range banners {
		banners[i].StartDatetime += offset
		banners[i].EndDatetime += offset
	}
	moved := japaneseLaunchSummons(nil, banners, terms, offset)
	if len(moved) != 2 || moved[0].GachaId != 8 || moved[0].StartDatetime != start+offset {
		t.Fatalf("in a loop: %+v", moved)
	}
}

// Japan's launch-period summons (no master data row) open on Japan's loop at
// their own dates moved by the loop's offset; an id the catalog has stays.
func TestJapaneseLaunchPeriodSummons(t *testing.T) {
	const offset = int64(167) * 7 * 24 * 3600 * 1000
	existing := store.GachaCatalogEntry{GachaId: 9100004, BannerAssetName: "kept"}
	got := japaneseLaunchPeriodSummons([]store.GachaCatalogEntry{existing}, offset)
	if len(got) != len(japaneseLaunchPeriod) {
		t.Fatalf("%d entries, want %d", len(got), len(japaneseLaunchPeriod))
	}
	byId := map[int32]store.GachaCatalogEntry{}
	for _, e := range got {
		byId[e.GachaId] = e
	}
	if byId[9100004].BannerAssetName != "kept" {
		t.Fatalf("summon 9100004 was replaced: %+v", byId[9100004])
	}
	captive := byId[9100003]
	if captive.BannerAssetName != "limited_03" || captive.StartDatetime != 1614481200000+offset ||
		captive.EndDatetime != 1615604399000+offset || len(captive.PricePhases) == 0 || captive.CeilingCount != 0 {
		t.Fatalf("summon 9100003: %+v", captive)
	}
}

// The free ten-draw summons take only their rules' draw: no ticket draw.
func TestJapaneseFreeLaunchSummonHasNoDefaultDraws(t *testing.T) {
	free := map[int32]bool{}
	for _, s := range japaneseLaunchPeriod {
		free[s.Id] = s.Free
	}
	if !free[9100014] || !free[9100016] {
		t.Fatalf("free summons: %v", free)
	}
	for _, e := range japaneseLaunchPeriodSummons(nil, 0) {
		if free[e.GachaId] != (len(e.PricePhases) == 0) {
			t.Fatalf("summon %d: %+v", e.GachaId, e.PricePhases)
		}
	}
}

// Summon 11's banner row names limited_11, which the client lacks: it shows
// limited_05's Fio art and the rebuilt panel, with her card. Its paid-only twin 12
// runs with it: ten draws for 3,000 paid gems, every 4-star featured.
func TestJapaneseAbstractGirlSummons(t *testing.T) {
	t.Cleanup(func() {
		for _, id := range []int32{11, 12} {
			delete(plainSummons, id)
			delete(bannerCards, id)
		}
	})
	const start, end = int64(1618884000000), int64(1619747999000) // 2021-04-20 11:00 to 04-30 10:59 JST
	banners := []EntityMMomBanner{{MomBannerId: 9, DestinationDomainType: model.MomBannerDomainGacha, DestinationDomainId: 11,
		BannerAssetName: "limited_11", StartDatetime: start, EndDatetime: end, SortOrderDesc: 700}}
	terms := []EntityMCatalogTerm{{CatalogTermId: 3030, StartDatetime: start}}
	got := japaneseLaunchSummons(nil, banners, terms, 0)
	if len(got) != 1 || got[0].BannerAssetName != "limited_05" || got[0].GachaDecorationType != model.GachaDecorationFestival ||
		!plainSummons[11] || len(bannerCards[11]) != 1 || bannerCards[11][0] != 32003 {
		t.Fatalf("summon 11: %+v", got)
	}
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	if r, ok := file.Rules[11]; ok && len(r.Steps) > 0 {
		t.Fatalf("summon 11 has rule steps: %+v", r.Steps)
	}
	var twin []newSummon
	for _, n := range file.New {
		if n.Id == 12 {
			twin = append(twin, n)
		}
	}
	if len(twin) != 1 || twin[0].Pair != 11 {
		t.Fatalf("summon 12: %+v", twin)
	}
	all := addNewSummonsFor(got, summonRulesFile{New: twin}, 0, true)
	if len(all) != 2 {
		t.Fatalf("entries %+v", all)
	}
	e := all[1]
	if e.GachaId != 12 || e.BannerAssetName != "limited_12" || e.StartDatetime != start || e.EndDatetime != end ||
		e.GachaDecorationType != model.GachaDecorationFestival || e.SortOrder != 700 || !plainSummons[12] || len(e.PricePhases) != 1 {
		t.Fatalf("summon 12: %+v", e)
	}
	p := e.PricePhases[0]
	if p.PriceType != model.PriceTypePaidGem || p.Price != 3000 || p.DrawCount != 10 {
		t.Fatalf("summon 12's draw: %+v", p)
	}
	if r, _ := PhaseRuleFor(p.PhaseId); !r.Feat4 || r.Guar != "r3w" {
		t.Fatalf("summon 12's rule: %+v", r)
	}
}
