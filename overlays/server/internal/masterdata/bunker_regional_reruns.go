package masterdata

import "lunar-tear/server/internal/store"

// Keep the dates that Content wrote, including a closed home whose original
// start is parked in 2099. Only the two medal-dated reruns use this path.
// Original data and calendar replay still follow medal conversion.
func rerunWindow(start, end, convert, lead int64, calendar bool) (int64, int64) {
	if !calendar && (end == patcherExpiry || end == alwaysOpenEnd) {
		return start, end
	}
	return convert - lead, convert - rerunEndBeforeConvert
}

// Only these explicit Content windows need an extra check for stale buttons.
// In particular, leave the original replay handler in charge of calendar data.
func RegionalSummonWindow(e store.GachaCatalogEntry) bool {
	_, rerun := parkedReruns[e.GachaId]
	return e.JapaneseCampaign || rerun && (e.EndDatetime == patcherExpiry || e.EndDatetime == alwaysOpenEnd)
}

// The home and the exchange have separate switches. Keep the original
// pairing in the master and withhold the payout on a reopened rerun when
// Content has closed the shop. Re-enabling the shop restores it on reload.
func checkRerunExchanges(entries []store.GachaCatalogEntry, now int64) {
	if medalShopOpen == nil {
		return
	}
	for i := range entries {
		e := &entries[i]
		if _, ok := parkedReruns[e.GachaId]; ok && e.EndDatetime == alwaysOpenEnd &&
			e.MedalConsumableItemId != 0 && !medalShopOpen(e.MedalConsumableItemId, now, now) {
			e.GachaMedalId, e.MedalConsumableItemId, e.CeilingCount = 0, 0, 0
		}
	}
}
