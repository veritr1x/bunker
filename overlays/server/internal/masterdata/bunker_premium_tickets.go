package masterdata

import (
	"slices"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// UsesPremiumTickets controls both catalog pricing and the client's two
// draw buttons. The five Daily Showcase offers use standard gem and
// ticket options in both JP Calendar and Content Select. Keep all other
// regional offers on their explicit prices, including reused IDs.
func UsesPremiumTickets(e *store.GachaCatalogEntry) bool {
	if e.GachaLabelType != model.GachaLabelPremium || e.GachaModeType != model.GachaModeBasic {
		return false
	}
	if !e.JapaneseCampaign {
		return true
	}
	r, ok := japaneseById[e.GachaId]
	return ok && e.GachaId >= 101 && e.GachaId <= 105 && r.Asset == e.BannerAssetName
}

// Price the completed catalog, after both the original banners and the
// reconstructed ones have received their notice prices. The original basic
// template always has tickets, while a reconstructed banner starts empty.
func applyPremiumTickets(e *store.GachaCatalogEntry) {
	if !UsesPremiumTickets(e) {
		return
	}
	const single, ten = model.ConsumableIdPremiumTicket, model.ConsumableIdPremiumTicketTen
	var one, multi store.GachaPricePhaseEntry
	var paid, regular bool
	for _, p := range e.PricePhases {
		if p.Price <= 0 {
			continue
		}
		switch p.PriceType {
		case model.PriceTypePaidGem:
			paid = true
		case model.PriceTypeGem:
			regular = true
			if p.LimitExecCount != 0 {
				continue
			}
			if p.DrawCount == 1 && p.Price == model.PremiumSinglePullPrice {
				one = p
			}
			if p.DrawCount == model.PremiumMultiPullCount && p.Price == model.PremiumMultiPullPrice {
				multi = p
			}
		}
	}
	// Leave bespoke item currencies and ticket-only banners alone. A paid
	// banner must reject a cached ticket phase at execution time as well.
	ticketIDs := map[int32]int32{}
	e.PricePhases = slices.DeleteFunc(e.PricePhases, func(p store.GachaPricePhaseEntry) bool {
		if p.PriceType != model.PriceTypeConsumableItem || (p.PriceId != single && p.PriceId != ten) {
			return false
		}
		if (paid && !regular) || ticketIDs[p.PriceId] != 0 {
			delete(phaseRules, p.PhaseId)
			return true
		}
		ticketIDs[p.PriceId] = p.PhaseId
		return false
	})
	// A ten-only discount, limited offer or step-up isn't a standard pair.
	if multi.PhaseId == 0 || (one.PhaseId == 0 && ticketIDs[single] == 0) {
		return
	}
	// The last decimal digit identifies the option within this summon.
	// Keep existing phase IDs stable even after removing a duplicate.
	base := e.GachaId * model.PhaseIdMultiplier
	next := base + 1
	for _, p := range e.PricePhases {
		next = max(next, p.PhaseId+1)
	}
	if next+int32(2-len(ticketIDs)) > base+model.PhaseIdMultiplier {
		return
	}
	for _, pair := range []struct {
		item int32
		gem  store.GachaPricePhaseEntry
	}{{single, one}, {ten, multi}} {
		if pair.gem.PhaseId == 0 {
			continue
		}
		rule, hasRule := phaseRules[pair.gem.PhaseId]
		id := ticketIDs[pair.item]
		if id == 0 {
			p := pair.gem
			id = next
			next++
			p.PhaseId, p.PriceType, p.PriceId, p.Price, p.RegularPrice = id, model.PriceTypeConsumableItem, pair.item, 1, 1
			e.PricePhases = append(e.PricePhases, p)
		}
		// Inherit rate-ups and guaranteed slots, including the festival's
		// featured-only rule. Keep any explicit ticket-specific rules.
		if _, explicit := phaseRules[id]; hasRule && !explicit {
			phaseRules[id] = rule
		}
	}
}
