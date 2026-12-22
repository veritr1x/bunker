package gacha

import (
	"lunar-tear/server/internal/masterdata"
	"math/rand"
)

// Each slot is one independent, uniform pick from the same catalog displayed
// under Rates. No bonus weapons, rarity tiers, ownership rerolls or fixed slots.
func drawAllInOne(pool []masterdata.GachaPoolItem, count int) []DrawnItem {
	items := make([]DrawnItem, count)
	for i := range items {
		p := pool[rand.Intn(len(pool))]
		items[i] = DrawnItem{PossessionType: p.PossessionType, PossessionId: p.PossessionId,
			RarityType: p.RarityType, CharacterId: p.CharacterId}
	}
	return items
}
