package service

import (
	"slices"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// ticketDrawBatch is the most ticket draws one confirmation makes: the
// game's dialog offers ×1, ×5 and ×10 for a draw paid with an item, when its
// EachMaxExecCount and the tickets held allow
// (GachaConfirmationDialogPresenter.SetExecuteCountToggle).
const ticketDrawBatch int32 = 10

// The box screen uses the one-ticket phase for all three buttons. It sends
// up to ten requests of ten, even when fewer than ten prizes remain. Tell
// the native UI how many executions fit in one confirmation. Older clients
// can only hide both continuous buttons, so don't offer an unsafe sequence.
func chapterDrawOptions(phases []*pb.GachaPricePhase, left int32, items map[int32]int32) (hideMultiple bool) {
	const maxSequence = 100
	hideMultiple = left < 2
	for _, p := range phases {
		if p.DrawCount <= 0 || p.DrawCount > left {
			p.IsEnabled = false
			p.EachMaxExecCount = 0
			continue
		}
		p.EachMaxExecCount = min(maxSequence, left) / p.DrawCount
		if p.DrawCount == 1 && items[p.PriceId] > p.EachMaxExecCount && left < maxSequence {
			hideMultiple = true // The game caps by tickets alone. Native UI supplies the smaller buttons.
		}
	}
	return hideMultiple
}

// ticketDraws shows a regular premium summon's Premium Summon Ticket draw.
// The game fills its draw buttons by position (GachaTopScreenPresenter.
// SetupGachaButtons): a daily summon's first option, then the next option if
// it draws one, then the option after it. It never shows a later one, which
// is where the ticket draw is listed, after the one-draw and ten-draw gem
// options. So while the player holds a ticket, the ticket draw takes the
// place of the one-draw gem option; the ten-draw gem option stays, and ten
// tickets at once are the dialog's ×10.
//
// A guaranteed slot is per execution of the whole option, so only a plain
// ticket draw is offered in batches.
//
// The same goes for the Premium Summon Ticket x10: while the player holds
// one, its ten-draw takes the place of the ten-draw gem option.
func ticketDraws(entry store.GachaCatalogEntry, phases []*pb.GachaPricePhase, user *store.UserState) []*pb.GachaPricePhase {
	if !masterdata.UsesPremiumTickets(&entry) {
		return phases
	}
	ticket, tenTicket, single, multi, freeTen := -1, -1, -1, -1, -1
	held := func(p *pb.GachaPricePhase) bool {
		return p.IsEnabled && user != nil && user.ConsumableItems[p.PriceId] >= p.Price
	}
	for i, p := range phases {
		switch {
		case p.Price == 0 && p.DrawCount == model.PremiumMultiPullCount && freeTen < 0:
			freeTen = i
		case p.PriceType == model.PriceTypeConsumableItem:
			if p.DrawCount > 1 && p.Price > 0 && tenTicket < 0 && held(p) {
				tenTicket = i
			}
			if p.DrawCount != 1 || p.Price <= 0 {
				continue
			}
			if p.GachaOddsFixedRarity.GetFixedCount() == 0 {
				p.EachMaxExecCount = min(ticketDrawBatch, max(1, p.LimitExecCount-p.UserExecCount))
			}
			if ticket < 0 && held(p) {
				ticket = i
			}
		case p.Price > 0 && p.DrawCount == 1 && single < 0:
			single = i
		case p.Price > 0 && p.DrawCount > 1 && multi < 0:
			multi = i
		}
	}
	// A leading free ten becomes a separate "Once per day" button under
	// Exchange. For mixed offers send only the single and the best ten in
	// the normal slots. Keep the original phase IDs for pricing and limits.
	if freeTen >= 0 && single >= 0 && multi >= 0 && phases[multi].DrawCount == model.PremiumMultiPullCount {
		if ticket >= 0 {
			single = ticket
		}
		if phases[freeTen].IsEnabled {
			multi = freeTen
		} else if tenTicket >= 0 {
			multi = tenTicket
		}
		return []*pb.GachaPricePhase{phases[single], phases[multi]}
	}
	if tenTicket >= 0 && multi >= 0 && multi < tenTicket {
		// In place of the ten-draw gem option.
		out := slices.Clone(phases)
		out[multi] = phases[tenTicket]
		phases = slices.Delete(out, tenTicket, tenTicket+1)
		if ticket > tenTicket {
			ticket--
		}
	}
	switch {
	case ticket < 0:
		return phases
	case single >= 0 && single < ticket:
		// In place of the one-draw gem option.
		out := slices.Clone(phases)
		out[single] = phases[ticket]
		return slices.Delete(out, ticket, ticket+1)
	case single < 0 && multi >= 0 && multi < ticket:
		// A summon with ten-draws only: before them, as its one-draw option.
		out := slices.Delete(slices.Clone(phases), ticket, ticket+1)
		return slices.Insert(out, multi, phases[ticket])
	}
	return phases
}
