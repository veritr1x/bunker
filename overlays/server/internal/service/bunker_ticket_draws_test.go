package service

import (
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// The game shows a summon's options by position, so a Premium Summon Ticket
// draw listed third was never shown (bug report, re[in]comp 1.4).
func TestTicketDrawTakesTheSingleDrawButton(t *testing.T) {
	const gem1, gem10, ticket1 = 4891, 4892, 4893
	entry := store.GachaCatalogEntry{GachaId: 489, GachaLabelType: model.GachaLabelPremium, GachaModeType: model.GachaModeBasic,
		PricePhases: []store.GachaPricePhaseEntry{
			{PhaseId: gem1, PriceType: model.PriceTypeGem, Price: 300, DrawCount: 1},
			{PhaseId: gem10, PriceType: model.PriceTypeGem, Price: 3000, DrawCount: 10, FixedRarityMin: model.RaritySRare, FixedCount: 1},
			{PhaseId: ticket1, PriceType: model.PriceTypeConsumableItem, PriceId: model.ConsumableIdPremiumTicket, Price: 1, DrawCount: 1},
		}}
	shown := func(e store.GachaCatalogEntry, tickets int32) []*pb.GachaPricePhase {
		u := store.SeedUserState(1, "tickets", 0, model.DefaultPlatform)
		u.ConsumableItems[model.ConsumableIdPremiumTicket] = tickets
		return buildProtoPricePhases(e, &store.GachaBannerState{}, u)
	}
	ids := func(phases []*pb.GachaPricePhase) (out []int32) {
		for _, p := range phases {
			out = append(out, p.GachaPricePhaseId)
		}
		return out
	}
	same := func(got []*pb.GachaPricePhase, want ...int32) bool {
		have := ids(got)
		if len(have) != len(want) {
			return false
		}
		for i := range want {
			if have[i] != want[i] {
				return false
			}
		}
		return true
	}

	// No ticket: the gem options, as before.
	if got := shown(entry, 0); !same(got, gem1, gem10, ticket1) {
		t.Fatalf("without a ticket: %v", ids(got))
	}
	// With one: the ticket draw is the one-draw button, gems still buy ten.
	got := shown(entry, 3)
	if !same(got, ticket1, gem10) {
		t.Fatalf("with tickets: %v, want the ticket draw then the ten-draw", ids(got))
	}
	// The dialog's ×5 and ×10 need EachMaxExecCount; gem options keep theirs.
	if got[0].EachMaxExecCount != 10 || got[1].EachMaxExecCount != 10 || got[1].PriceType != model.PriceTypeGem {
		t.Fatalf("batch sizes: ticket %d, ten-draw %d", got[0].EachMaxExecCount, got[1].EachMaxExecCount)
	}
	// The catalog itself is not reordered: a draw still finds each option.
	if entry.PricePhases[0].PhaseId != gem1 || entry.PricePhases[2].PhaseId != ticket1 {
		t.Fatal("the catalog entry changed")
	}

	// A summon with ten-draws only gets the ticket as its one-draw button.
	tens := entry
	tens.PricePhases = []store.GachaPricePhaseEntry{entry.PricePhases[1], entry.PricePhases[2]}
	if got := shown(tens, 1); !same(got, ticket1, gem10) {
		t.Fatalf("ten-draws only: %v", ids(got))
	}

	// A ticket summon's guaranteed draw is one per ticket, never a batch that
	// would share one guaranteed slot.
	guaranteed := store.GachaCatalogEntry{GachaId: 970005, GachaLabelType: model.GachaLabelPremium, GachaModeType: model.GachaModeBasic,
		PricePhases: []store.GachaPricePhaseEntry{{PhaseId: 9700051, PriceType: model.PriceTypeConsumableItem, PriceId: 1207,
			Price: 1, DrawCount: 1, FixedRarityMin: model.RaritySSRare, FixedCount: 1}}}
	u := store.SeedUserState(1, "wind", 0, model.DefaultPlatform)
	u.ConsumableItems[1207] = 20
	if got := buildProtoPricePhases(guaranteed, &store.GachaBannerState{}, u); len(got) != 1 || got[0].EachMaxExecCount != 1 {
		t.Fatalf("guaranteed ticket summon: %+v", got)
	}

	// Step-ups and other tabs are left alone.
	steps := entry
	steps.GachaModeType = model.GachaModeStepup
	chapter := entry
	chapter.GachaLabelType = model.GachaLabelChapter
	for name, e := range map[string]store.GachaCatalogEntry{"step-up": steps, "chapter": chapter} {
		if got := shown(e, 3); !same(got, gem1, gem10, ticket1) || got[2].EachMaxExecCount != 1 {
			t.Fatalf("%s: %v", name, ids(got))
		}
	}
}

// A Premium Summon Ticket x10 buys a ten-draw on the same summons: while the
// player holds one, it is the ten-draw button (tester report, re[in]comp 1.6).
func TestTenTicketTakesTheTenDrawButton(t *testing.T) {
	const gem1, gem10, ticket1, ticket10 = 4891, 4892, 4893, 4894
	entry := store.GachaCatalogEntry{GachaId: 489, GachaLabelType: model.GachaLabelPremium, GachaModeType: model.GachaModeBasic,
		PricePhases: []store.GachaPricePhaseEntry{
			{PhaseId: gem1, PriceType: model.PriceTypeGem, Price: 300, DrawCount: 1},
			{PhaseId: gem10, PriceType: model.PriceTypeGem, Price: 3000, DrawCount: 10, FixedRarityMin: model.RaritySRare, FixedCount: 1},
			{PhaseId: ticket1, PriceType: model.PriceTypeConsumableItem, PriceId: model.ConsumableIdPremiumTicket, Price: 1, DrawCount: 1},
			{PhaseId: ticket10, PriceType: model.PriceTypeConsumableItem, PriceId: model.ConsumableIdPremiumTicketTen, Price: 1, DrawCount: 10,
				FixedRarityMin: model.RaritySRare, FixedCount: 1},
		}}
	shown := func(singles, tens int32) (ids []int32) {
		u := store.SeedUserState(1, "tens", 0, model.DefaultPlatform)
		u.ConsumableItems[model.ConsumableIdPremiumTicket] = singles
		u.ConsumableItems[model.ConsumableIdPremiumTicketTen] = tens
		for _, p := range buildProtoPricePhases(entry, &store.GachaBannerState{}, u) {
			ids = append(ids, p.GachaPricePhaseId)
		}
		return ids
	}
	for _, c := range []struct {
		singles, tens int32
		want          []int32
	}{
		{0, 0, []int32{gem1, gem10, ticket1, ticket10}},
		{0, 2, []int32{gem1, ticket10, ticket1}},
		{5, 2, []int32{ticket1, ticket10}},
		{5, 0, []int32{ticket1, gem10, ticket10}},
	} {
		got := shown(c.singles, c.tens)
		if len(got) != len(c.want) {
			t.Fatalf("%d singles, %d tens: %v, want %v", c.singles, c.tens, got, c.want)
		}
		for i := range got {
			if got[i] != c.want[i] {
				t.Fatalf("%d singles, %d tens: %v, want %v", c.singles, c.tens, got, c.want)
			}
		}
	}
}
