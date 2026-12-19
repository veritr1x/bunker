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
