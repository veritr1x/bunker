package masterdata

import (
	"slices"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func weeklySummon(id int32) bool { return id >= 10001 && id <= 10108 }

// Some notices name a selection without giving its members a pickup bonus.
// Keep those items in the pool. Only BannerPool.Featured affects the odds.
func (pool *GachaCatalog) applyNoticeLineups(entries []store.GachaCatalogEntry) {
	for _, e := range entries {
		bp := pool.BannerPools[e.GachaId]
		if bp == nil {
			continue
		}
		switch e.GachaId {
		case 452, 456, 457, 463, 464, 465, 466, 528, 529, 530, 531, 536, 537, 538:
			// Notices 903, 960 and 1239 restrict only the costume series.
			bp.Featured = nil
		case 501, 502, 519, 580:
			// Notices 1126, 1125, 1217 and 1452 list eligible characters.
			bp.Featured = nil
			if e.GachaId == 580 {
				bp.CostumesOnlyFour = true
			}
		case 483, 493, 503, 573, 557001, 558001, 568001, 571001:
			// The named characters are guaranteed only in a specific slot.
			bp.Featured = nil
		default:
			if weeklySummon(e.GachaId) {
				bp.Featured = nil
			}
			for _, p := range e.PricePhases {
				if rule, _ := PhaseRuleFor(p.PhaseId); rule.Guar == "set10:resonant" {
					// Frozen-Heart notices list both the Resonant characters
					// and their barrier weapons, with no individual rate-up.
					bp.Featured = nil
				}
			}
		}
	}
}

// A promotion can illustrate a limited costume the actual draw excludes.
// Keep the panel usable with examples from the final pool. A single-slot
// guarantee (including an unowned draw) can replace that pool completely.
func (pool *GachaCatalog) checkPanelItems(entries []store.GachaCatalogEntry) {
	for i := range entries {
		e := &entries[i]
		bp := pool.BannerPools[e.GachaId]
		if bp == nil || e.GachaLabelType != model.GachaLabelPremium || e.GachaId == AllInOneID || len(e.PricePhases) == 0 {
			continue
		}
		cards := e.PromotionItems
		if len(cards) == 0 && e.GachaId != 401 && e.GachaId != 410 && e.GachaId != 433 && e.GachaId != 514 {
			continue
		}
		available := map[int32]bool{}
		var examples []GachaPoolItem
		add := func(items []GachaPoolItem) {
			for _, it := range items {
				if !available[it.PossessionId] && it.RarityType == model.RaritySSRare {
					examples = append(examples, it)
				}
				available[it.PossessionId] = true
				if it.PossessionType == int32(model.PossessionTypeCostume) {
					available[pool.CostumeWeaponMap[it.PossessionId]] = true
				}
			}
		}
		regular := false
		for _, p := range e.PricePhases {
			rule, _ := PhaseRuleFor(p.PhaseId)
			if p.FixedCount > 0 {
				allowed := pool.GuaranteeCandidates(bp.ForPhase(rule), rule)
				add(allowed)
				regular = regular || len(allowed) == 0
			}
			regular = regular || p.DrawCount > p.FixedCount
		}
		if regular {
			for _, rarity := range []int32{model.RaritySSRare, model.RaritySRare} {
				add(bp.CostumesByRarity[rarity])
				add(bp.WeaponsByRarity[rarity])
			}
		}
		e.PromotionItems = slices.DeleteFunc(cards, func(c store.GachaPromotionItem) bool {
			return !available[c.PossessionId]
		})
		for j := range e.PromotionItems {
			c := &e.PromotionItems[j]
			c.IsTarget = c.IsTarget && slices.ContainsFunc(bp.Featured, func(it GachaPoolItem) bool {
				return it.PossessionId == c.PossessionId
			})
		}
		if len(cards) > 0 && len(e.PromotionItems) == len(cards) {
			continue
		}
		for _, it := range examples {
			if len(e.PromotionItems) >= min(3, max(2, len(cards))) {
				break
			}
			if !slices.ContainsFunc(e.PromotionItems, func(c store.GachaPromotionItem) bool { return c.PossessionId == it.PossessionId }) {
				card := toPromoItemWithBonus(it, pool)
				card.IsTarget = false
				e.PromotionItems = append(e.PromotionItems, card)
			}
		}
	}
}
