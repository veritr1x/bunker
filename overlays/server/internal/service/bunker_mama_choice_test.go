package service

import (
	"context"
	"fmt"
	"math"
	"strings"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

var choiceRuns = []struct {
	id, ticket, other int32
	start, end        int64
	weapons           int
	name              string
}{
	{970010, 1201, 1202, 1660788000000, 1662861599000, 31, "Happy Home"},
	{970011, 1202, 1201, 1666058400000, 1668736799000, 37, "The Sun and the Moon"},
}

func TestMamaChoiceTicketDraws(t *testing.T) {
	holder, users := harness(t)
	users.user.EnsureMaps()
	old := bunkerHolder
	bunkerHolder = holder
	defer func() { bunkerHolder = old }()
	srv := NewGachaServiceServer(users, users, holder)
	cat := holder.Get()
	for _, run := range choiceRuns {
		e := findCatalogEntry(cat.GachaEntries, run.id)
		if e == nil || e.BannerAssetName != "confirm_weapon" || len(e.PricePhases) != 1 || e.PoolThrough != run.start {
			t.Fatalf("missing or incorrect run %d", run.id)
		}
		p := e.PricePhases[0]
		if p.PriceType != model.PriceTypeConsumableItem || p.PriceId != run.ticket || p.Price != 1 || p.DrawCount != 1 {
			t.Fatalf("run %d price %+v", run.id, p)
		}
		bp := cat.GachaPool.BannerPools[run.id]
		rates, fixed := guaranteedSlot(e, bp, cat.GachaPool)
		if !fixed || len(rates) != run.weapons || len(e.PromotionItems) == 0 {
			t.Fatalf("run %d: %d weapons, fixed %v, %d cards", run.id, len(rates), fixed, len(e.PromotionItems))
		}
		allowed := ratesById(rates)
		for _, r := range rates {
			if r.item.PossessionType != 2 || r.item.RarityType != model.RaritySSRare || r.item.Since > run.start ||
				math.Abs(r.percent-100/float64(run.weapons)) > 1e-8 {
				t.Fatalf("run %d invalid rate %+v", run.id, r)
			}
		}
		for _, card := range e.PromotionItems {
			if allowed[card.PossessionId] == 0 {
				t.Fatalf("run %d promotes an unavailable weapon %d", run.id, card.PossessionId)
			}
		}
		page := boxPage(t, fmt.Sprintf("/web/en/gacha-details?gachaId=%d", run.id))
		if !strings.Contains(page, run.name) || !strings.Contains(page, "Blaze") || strings.Count(page, ">Weapon</span>") != run.weapons {
			t.Errorf("run %d details missing its title, guarantee or rate list", run.id)
		}
		req := &pb.DrawRequest{GachaId: run.id, GachaPricePhaseId: p.PhaseId, ExecCount: 1}
		balance := users.user.ConsumableItems
		balance[run.ticket], balance[run.other] = 0, 1
		if _, err := srv.Draw(context.Background(), req); err == nil {
			t.Fatalf("run %d took the other ticket", run.id)
		}
		balance[run.ticket] = 2
		detail, err := srv.GetGacha(context.Background(), &pb.GetGachaRequest{GachaId: []int32{run.id}})
		if err != nil {
			t.Fatal(err)
		}
		g := detail.Gacha[run.id]
		if g.GetGachaModeBasic().GetGachaAssetName() != "confirm_weapon" || len(g.GachaPricePhase) != 1 {
			t.Fatalf("run %d missing its banner or ticket button", run.id)
		}
		button := g.GachaPricePhase[0]
		if !button.IsEnabled || button.PriceId != run.ticket || button.EachMaxExecCount != 1 || button.GachaPricePhaseId != p.PhaseId {
			t.Fatalf("run %d sent the wrong button %v", run.id, button)
		}
		for _, bad := range []*pb.DrawRequest{
			{GachaId: run.id, GachaPricePhaseId: p.PhaseId, ExecCount: 2},
			{GachaId: run.id, GachaPricePhaseId: p.PhaseId + 1, ExecCount: 1},
		} {
			if _, err := srv.Draw(context.Background(), bad); err == nil || balance[run.ticket] != 2 {
				t.Fatal("invalid request spent a ticket")
			}
		}
		res, err := srv.Draw(context.Background(), req)
		if err != nil || len(res.GetGachaResult()) != 1 || balance[run.ticket] != 1 || balance[run.other] != 1 {
			t.Fatalf("run %d draw: %v, balances %d/%d", run.id, err, balance[run.ticket], balance[run.other])
		}
		w := res.GachaResult[0].GetGachaItem()
		if w.GetPossessionType() != 2 || allowed[w.GetPossessionId()] == 0 {
			t.Fatalf("run %d gave %v", run.id, w)
		}
	}
}

func TestMamaChoiceCalendar(t *testing.T) {
	const shift = 260 * 7 * 86400000
	launch := int64(gametime.Launch)
	clock := func(at int64) {
		gametime.SetCalendar(&gametime.Calendar{Loop: 2, LaunchMillis: launch, LoopStart: launch + shift, Speed: 1,
			JumpMillis: at + shift - time.Now().UnixMilli()})
	}
	defer gametime.SetCalendar(nil)
	clock(choiceRuns[0].start)
	holder, users := harness(t)
	users.user.EnsureMaps()
	srv := NewGachaServiceServer(users, users, holder)
	for _, run := range choiceRuns {
		e := findCatalogEntry(holder.Get().GachaEntries, run.id)
		if e == nil || e.StartDatetime != run.start+shift || e.EndDatetime != run.end+shift || e.PoolThrough != run.start {
			t.Fatalf("run %d shifted the wrong dates", run.id)
		}
		req := &pb.DrawRequest{GachaId: run.id, GachaPricePhaseId: e.PricePhases[0].PhaseId, ExecCount: 1}
		users.user.ConsumableItems[run.ticket] = 3 // keep one ticket to test a stale button after closing
		for _, at := range []int64{run.start - 60000, run.start, run.end - 60000, run.end} {
			clock(at)
			list, err := srv.GetGachaList(context.Background(), &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
			if err != nil {
				t.Fatal(err)
			}
			open := at >= run.start && at < run.end
			seen := 0
			for _, g := range list.Gacha {
				if masterdata.IsMamaChoice(g.GachaId) {
					seen++
					if g.GachaId != run.id {
						t.Fatalf("wrong run %d at %d", g.GachaId, at)
					}
				}
			}
			if (seen == 1) != open || seen > 1 {
				t.Fatalf("at %d got %d runs, want open %v", at, seen, open)
			}
			before := users.user.ConsumableItems[run.ticket]
			_, err = srv.Draw(context.Background(), req)
			if open {
				before--
			}
			if (err == nil) != open || users.user.ConsumableItems[run.ticket] != before {
				t.Fatalf("run %d at %d: %v", run.id, at, err)
			}
		}
	}
}
