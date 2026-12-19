package masterdata

import (
	"log"
	"sort"
	"strings"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Japan's first limited summons (March to June 2021: gacha 8, 11, 30, 31,
// 34, 36, 38 and 40) ran before summons had medals. Their home banners are in
// the final Japanese master data with their dates, but LoadGachaCatalog offers
// a banner without a medal only as a special summon, so they were left out.
// Each starts with a catalog term of its own (the featured units
// BuildFeaturedFromTerms gives it), which tells a real summon from a
// placeholder row (22 and 32 open and close at the same moment). They cost
// the default premium prices, which Japanese guides give for that time (300
// gems a draw, 3,000 for ten with a 3-star weapon last); no notice gives a
// summon's own. Summon 11 adds its paid ten draws (summon_rules.json). They had no ceiling: Japan's began with the swimsuit summons
// of 30 June 2021, so none is offered, and their paid twins (35 to 41, which
// take their pair's) have none either. The summons before 31
// March 2021 have catalog terms but no banner row or gacha id in any master
// data file, so they cannot be offered.
func addJapaneseLaunchSummons(entries []store.GachaCatalogEntry) []store.GachaCatalogEntry {
	if !isJapaneseMaster() {
		return entries
	}
	banners, err := utils.ReadTable[EntityMMomBanner]("m_mom_banner")
	if err != nil {
		return entries
	}
	terms, err := utils.ReadTable[EntityMCatalogTerm]("m_catalog_term")
	if err != nil {
		return entries
	}
	// The calendar moves the banners' dates, never the catalog terms'.
	return japaneseLaunchSummons(entries, banners, terms, gametime.CalendarOffset())
}

func japaneseLaunchSummons(entries []store.GachaCatalogEntry, banners []EntityMMomBanner, terms []EntityMCatalogTerm, offset int64) []store.GachaCatalogEntry {
	termStarts := map[int64]bool{}
	for _, t := range terms {
		if t.CatalogTermId != StandardPoolTermId {
			termStarts[t.StartDatetime] = true
		}
	}
	have := make(map[int32]bool, len(entries))
	for _, e := range entries {
		have[e.GachaId] = true
	}
	banners = append([]EntityMMomBanner(nil), banners...)
	sort.SliceStable(banners, func(i, j int) bool { return banners[i].StartDatetime < banners[j].StartDatetime })
	added := 0
	for _, b := range banners {
		id := b.DestinationDomainId
		if b.DestinationDomainType != model.MomBannerDomainGacha || have[id] ||
			!strings.HasPrefix(b.BannerAssetName, model.BannerPrefixLimited) ||
			b.EndDatetime <= b.StartDatetime || b.StartDatetime >= parkedBannerStart || !termStarts[b.StartDatetime-offset] {
			continue
		}
		have[id] = true
		entries = append(entries, store.GachaCatalogEntry{
			GachaId:             id,
			GachaLabelType:      model.GachaLabelPremium,
			GachaModeType:       model.GachaModeBasic,
			GachaAutoResetType:  model.GachaAutoResetNone,
			IsUserGachaUnlock:   true,
			StartDatetime:       b.StartDatetime,
			EndDatetime:         b.EndDatetime,
			GachaDecorationType: model.GachaDecorationFestival,
			SortOrder:           b.SortOrderDesc,
			BannerAssetName:     b.BannerAssetName,
			GroupId:             id,
			UnlockConditionType: model.GachaUnlockNone,
			PricePhases:         buildPremiumBasicPricePhases(id),
		})
		added++
	}
	if added > 0 {
		log.Printf("summon rules: %d Japanese summons from before medals", added)
	}
	return entries
}
