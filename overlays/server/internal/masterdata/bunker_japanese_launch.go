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
// summon's own. They had no ceiling: Japan's began with the swimsuit summons
// of 30 June 2021, so none is offered, and their paid twins (12 and 35 to 41,
// which take their pair's) have none either. The summons before 31 March 2021
// have no banner row in any master data file: japaneseLaunchPeriod lists
// them.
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
	entries = japaneseLaunchSummons(entries, banners, terms, gametime.CalendarOffset())
	if japaneseTimeline() {
		entries = japaneseLaunchPeriodSummons(entries, gametime.CalendarOffset())
	}
	return entries
}

// japaneseLaunchPeriod lists Japan's summons from launch to 31 March 2021,
// and Lars' and Golden Week's of April.
// No master data file has a row for them: until late April 2021 Japan's
// master data had no m_mom_banner or summon tables at all, so their gacha ids
// are unknown. Each has its art in the client (ui/gacha/ja/limited_01 to
// limited_04 and limited_14, the Japanese logos naming them) and its dates
// from guides and notices; the ids are the ones the Japanese campaigns give
// the same art (japanese_campaigns.json), or follow them. 03 and 04 start
// with their own catalog terms (1020 and 2030), which give their featured
// units; 01 and 02 start with launch's, so summon_rules.json names theirs.
// With the calendar off the Japanese campaigns offer this art instead.
var japaneseLaunchPeriod = []struct {
	id         int32
	asset      string
	start, end int64
	sortOrder  int32
	free       bool // its only draw is summon_rules.json's: no gem or ticket draws
}{
	// Release Commemoration Summons: Mechanical Girl Fio and Mechanical Exile
	// Rion, 18 February to 31 March (Gamerch's gacha guide).
	{9100001, "limited_01", 1613617200000, 1617159599000, 400, false},
	// NieR:Automata Crossover Summons: 2B, 9S and A2, the same weeks.
	{9100002, "limited_02", 1613617200000, 1617159599000, 450, false},
	// 形而上の女囚 (Abstract Captive) Summons: F66x, 28 February to 13 March
	// (GameWith, 3 March 2021), catalog term 1020.
	{9100003, "limited_03", 1614481200000, 1615604399000, 500, false},
	// 形而上の男囚 (Abstract Prisoner) Summons: 063y, 13 to 31 March
	// (gamepedia.jp, 13 March 2021), catalog term 2030.
	{9100004, "limited_04", 1615604400000, 1617159599000, 500, false},
	// 10 Million Downloads Commemorative Free Summons: one free ten-draw,
	// 20 to 31 March (Famitsu, 17 March 2021); its draw is summon_rules.json's.
	{9100014, "limited_14", 1616209200000, 1617159599000, 350, true},
	// 形而上の兵士 (Abstract Soldier) Summons: Lars, 10 to 23 April (GameWith
	// 269103, Altema), catalog term 3020; summon_rules.json names its units
	// as the Japanese campaign does (the term also lists an Argo costume).
	// It ended before any master had banner rows (the first, 26 April).
	{9100010, "limited_10", 1618020000000, 1619143199000, 500, false},
	// NieR Day: Golden Week Special! Free 10 Summons (28の日 GW特別版 無料ガチャ):
	// one free ten-draw, a ★3 or better weapon guaranteed, 28 April to 9 May
	// (the official notice of 28 April 2021). The client lost its art; the
	// limited_16 bundles are rebuilt from Dengeki Online's notice card and a
	// player's video and ship in a separate asset overlay.
	{9100016, "limited_16", 1619575200000, 1620525599000, 350, true},
}

// japaneseBannerArt stands in for home banner art the client lacks: the
// client has no limited_11, and summon 11 (形而上の少女, Fio, 20 to 30 April
// 2021) showed limited_05's art, as a player's video of 29 April 2021 shows
// (YouTube qGiS62FtyKA). limited_05 has no appeal panels, so the summon is
// drawn plain, with Fio's card.
var japaneseBannerArt = map[string]struct {
	asset string
	cards []int32
}{
	"limited_11": {"limited_05", []int32{32003}},
}

// japaneseLaunchPeriodSummons adds japaneseLaunchPeriod on Japan's timeline,
// its dates moved by offset to the calendar's loop.
func japaneseLaunchPeriodSummons(entries []store.GachaCatalogEntry, offset int64) []store.GachaCatalogEntry {
	have := make(map[int32]bool, len(entries))
	for _, e := range entries {
		have[e.GachaId] = true
	}
	for _, s := range japaneseLaunchPeriod {
		if have[s.id] {
			continue
		}
		phases := buildPremiumBasicPricePhases(s.id)
		if s.free {
			phases = nil
		}
		entries = append(entries, store.GachaCatalogEntry{
			GachaId:             s.id,
			GachaLabelType:      model.GachaLabelPremium,
			GachaModeType:       model.GachaModeBasic,
			GachaAutoResetType:  model.GachaAutoResetNone,
			IsUserGachaUnlock:   true,
			StartDatetime:       s.start + offset,
			EndDatetime:         s.end + offset,
			GachaDecorationType: model.GachaDecorationFestival,
			SortOrder:           s.sortOrder,
			BannerAssetName:     s.asset,
			GroupId:             s.id,
			UnlockConditionType: model.GachaUnlockNone,
			PricePhases:         phases,
		})
	}
	return entries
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
		e := store.GachaCatalogEntry{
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
		}
		if art, ok := japaneseBannerArt[b.BannerAssetName]; ok {
			e.BannerAssetName, e.GachaDecorationType = art.asset, model.GachaDecorationNormal
			plainSummons[id], bannerCards[id] = true, art.cards
		}
		entries = append(entries, e)
		added++
	}
	if added > 0 {
		log.Printf("summon rules: %d Japanese summons from before medals", added)
	}
	return entries
}
