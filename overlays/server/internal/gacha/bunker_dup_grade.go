package gacha

import (
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// A repeat character turns into its texts (limit-break material) at a prize
// rank the result screen shows, 1 to 5: 1st prize pays 20, 2nd 16, 3rd 14,
// 4th 12 and 5th 10 (gamepedia.jp, "ガチャで被ったキャラと武器について";
// nierrein.guide notices 724 and 906). The rank is drawn at the notices'
// rates: regular summons 3, 8, 14, 30 and 45%; weekly summons 10, 20, 30 and
// 40%, with no 5th prize. Lunar Tear showed a rank of 2 to 5 and paid 10.
var repeatTexts = [...]int32{1: 20, 2: 16, 3: 14, 4: 12, 5: 10}

var (
	regularRankOdds = []int{3, 8, 14, 30, 45}
	weeklyRankOdds  = []int{10, 20, 30, 40}
)

// weeklySummon is whether a summon is one of Global's weekly summons
// (gacha 10001 onwards, from March 2022).
func weeklySummon(gachaId int32) bool {
	return gachaId >= 10000 && gachaId < 20000
}

// repeatGrade draws a repeat's prize rank for a summon.
func repeatGrade(gachaId int32, intn func(int) int) int32 {
	odds := regularRankOdds
	if weeklySummon(gachaId) {
		odds = weeklyRankOdds
	}
	total := 0
	for _, p := range odds {
		total += p
	}
	roll := intn(total)
	for i, p := range odds {
		if roll < p {
			return int32(i + 1)
		}
		roll -= p
	}
	return int32(len(odds))
}

// gradedExchange is what a repeat costume pays at its prize rank: its texts
// scale from the exchange's count, the 5th prize's (10 of 10, 20 of 10 at
// the 1st prize). Its awakening stone stays one. A rank outside 1 to 5 pays
// the exchange as it is.
func gradedExchange(exchange []model.DupExchangeEntry, grade int32) []model.DupExchangeEntry {
	out := make([]model.DupExchangeEntry, len(exchange))
	copy(out, exchange)
	if grade < 1 || int(grade) >= len(repeatTexts) {
		return out
	}
	for i, e := range out {
		if model.PossessionType(e.PossessionType) == model.PossessionTypeMaterial && masterdata.IsCostumeLimitBreakMaterial(e.PossessionId) {
			out[i].Count = e.Count * repeatTexts[grade] / repeatTexts[5]
		}
	}
	return out
}
