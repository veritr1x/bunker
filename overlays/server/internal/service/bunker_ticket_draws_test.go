package service

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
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

func TestShowcaseTicketEligibility(t *testing.T) {
	e := store.GachaCatalogEntry{GachaId: 101, BannerAssetName: "limited_101", JapaneseCampaign: true, GachaLabelType: model.GachaLabelPremium, GachaModeType: model.GachaModeBasic}
	if !masterdata.UsesPremiumTickets(&e) {
		t.Fatal("missing Daily Showcase ticket options")
	}
	e.BannerAssetName = "unrelated"
	if masterdata.UsesPremiumTickets(&e) {
		t.Fatal("reused ID accepted tickets")
	}
	e.GachaId, e.BannerAssetName = 93, "limited_93"
	if masterdata.UsesPremiumTickets(&e) {
		t.Fatal("free JP offer accepted tickets")
	}
}

// Use the same patched masters as the Calendar and Content integration tests.
// Exercise the actual wire order before and after each ticket is spent.
func TestJPDailyShowcaseTickets(t *testing.T) {
	for _, tc := range []struct{ name, env string }{
		{"Calendar", "BUNKER_TEST_JP_CALENDAR"},
		{"Content", "BUNKER_TEST_JP_CHOICE"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := os.Getenv(tc.env)
			if path == "" {
				t.Skip("requires " + tc.env)
			}
			useServiceMods(t, "{}")
			dir := t.TempDir()
			masterdata.SetContentDir(dir)
			defer masterdata.SetContentDir("")
			defer gametime.SetCalendar(nil)
			clock := func(at int64) {
				c := gametime.Calendar{Loop: 1, LoopStart: gametime.JapanLaunch + 260*7*86400000, Speed: 1, LaunchMillis: gametime.JapanLaunch, LoopWeekCount: gametime.JapanLoopWeeks, JumpMillis: at - time.Now().UnixMilli()}
				gametime.SetCalendar(&c)
			}
			if tc.name == "Calendar" {
				clock(gametime.JapanLaunch + 260*7*86400000 + 2*86400000)
			} else {
				gametime.SetCalendar(nil)
				const choices = `{"summons":{"mode":"choose","open":[101,102,103,104,105],"japanese":[101,102,103,104,105]}}`
				if err := os.WriteFile(filepath.Join(dir, "content.json"), []byte(choices), 0600); err != nil {
					t.Fatal(err)
				}
			}
			h := loadMasterFile(t, path)
			ctx := context.Background()
			for id := int32(101); id <= 105; id++ {
				t.Run(fmt.Sprint(id), func(t *testing.T) {
					e := findCatalogEntry(h.Get().GachaEntries, id)
					if e == nil || !e.JapaneseCampaign || len(e.PricePhases) != 4 {
						t.Fatal("missing Daily Showcase prices")
					}
					if tc.name == "Calendar" {
						clock(e.StartDatetime + 60000)
					}
					u := newMemUsers()
					u.user.EnsureMaps()
					u.user.Gem.FreeGem = 6000
					api := NewGachaServiceServer(u, u, h)
					const single, ten = model.ConsumableIdPremiumTicket, model.ConsumableIdPremiumTicketTen
					buttons := func(want1, want10 int32) []*pb.GachaPricePhase {
						t.Helper()
						res, err := api.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{id}})
						if err != nil || res.Gacha[id] == nil {
							t.Fatalf("missing offer: %v", err)
						}
						ps := res.Gacha[id].GachaPricePhase
						if len(ps) < 2 {
							t.Fatal("missing buttons")
						}
						for i, item := range []int32{want1, want10} {
							p := ps[i]
							count := []int32{1, 10}[i]
							kind, price := int32(model.PriceTypeGem), 300*count
							if item != 0 {
								kind, price = model.PriceTypeConsumableItem, 1
							}
							if !p.IsEnabled || p.PriceType != kind || p.PriceId != item || p.Price != price || p.DrawCount != count {
								t.Fatalf("button %d: %v", i, p)
							}
							if i == 1 && (p.GachaOddsFixedRarity.GetFixedCount() != 1 || p.GachaOddsFixedRarity.GetFixedRarityTypeLowerLimit() != int32(model.RaritySRare)) {
								t.Fatal("lost 3-star guarantee")
							}
						}
						return ps
					}
					buttons(0, 0)
					u.user.ConsumableItems[single] = 1
					buttons(single, 0)
					u.user.ConsumableItems[ten] = 1
					both := buttons(single, ten)
					spend := func(p *pb.GachaPricePhase) {
						t.Helper()
						if _, err := api.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: p.GachaPricePhaseId, ExecCount: 1}); err != nil {
							t.Fatal(err)
						}
						if u.user.ConsumableItems[p.PriceId] != 0 || u.user.Gem.FreeGem != 6000 || u.user.Gem.PaidGem != 0 {
							t.Fatal("wrong ticket or gem debit")
						}
					}
					spend(both[0])
					spend(buttons(0, ten)[1])
					buttons(0, 0)
				})
			}
		})
	}
}
