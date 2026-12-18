package gacha

import (
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// gradedExchange is what a repeat costume pays at its bonus grade: the result
// screen shows the grade as the texts' multiplier, so the costume's texts
// (its limit-break material) are paid grade times over. Its awakening stone
// stays one. A grade below 1 pays the exchange as it is.
func gradedExchange(exchange []model.DupExchangeEntry, grade int32) []model.DupExchangeEntry {
	out := make([]model.DupExchangeEntry, len(exchange))
	copy(out, exchange)
	if grade <= 1 {
		return out
	}
	for i, e := range out {
		if model.PossessionType(e.PossessionType) == model.PossessionTypeMaterial && masterdata.IsCostumeLimitBreakMaterial(e.PossessionId) {
			out[i].Count = e.Count * grade
		}
	}
	return out
}
