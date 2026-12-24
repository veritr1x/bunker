package service

import (
	"slices"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Full Content extends past schedules. Only the newest open daily offer
// belongs in the menu, even after it is spent (never fall back to an older one).
func currentDailySummon(catalog []store.GachaCatalogEntry, now int64) *store.GachaCatalogEntry {
	var daily *store.GachaCatalogEntry
	for i := range catalog {
		e := &catalog[i]
		if e.GachaLabelType != model.GachaLabelPortalCage || e.GachaAutoResetType != model.GachaAutoResetDaily ||
			len(e.PricePhases) != 1 || !gachaActiveAt(*e, now) {
			continue
		}
		p := e.PricePhases[0]
		if p.Price != 0 || p.DrawCount != model.DailyGachaDrawCount || p.LimitExecCount != 1 {
			continue
		}
		if daily == nil || e.StartDatetime > daily.StartDatetime || (e.StartDatetime == daily.StartDatetime && e.GachaId > daily.GachaId) {
			daily = e
		}
	}
	return daily
}

// Keep the door's ID and phase for Draw, GetGacha and the daily counter.
// Change only the list presentation, leaving the shared catalog intact.
func dailySummonList(list []*pb.Gacha, catalog []store.GachaCatalogEntry, labels []int32, user *store.UserState, now int64) []*pb.Gacha {
	if len(list) > 0 && list[0].GachaId == masterdata.AllInOneID {
		showAllInOneChoice(user)
	}
	if !matchesGachaLabel(labels, model.GachaLabelPremium) {
		return list
	}
	daily := currentDailySummon(catalog, now)
	if daily == nil || !gachaUnlockedFor(*daily, user) {
		return list
	}
	entry := *daily
	entry.GachaLabelType = model.GachaLabelPremium
	entry.SortOrder = -99999999
	bs := user.Gacha.BannerStates[entry.GachaId]
	offer := toProtoGachaFor(entry, &bs, *user)
	if !offer.GachaPricePhase[0].IsEnabled {
		return list
	}
	at := 0
	if len(list) > 0 && list[0].GachaId == masterdata.AllInOneID {
		at = 1
	}
	return slices.Insert(list, at, offer)
}
