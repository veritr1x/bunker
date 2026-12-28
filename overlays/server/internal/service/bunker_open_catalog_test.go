package service

import (
	"context"
	"fmt"
	"os"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// Run against either region after applying Everything in Pod Programs.
// Each latest run has all its ticket tiers and no earlier boxes.
func TestOpenEventTickets(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_OPEN_MASTER")
	if path == "" {
		t.Skip("requires an Everything master")
	}
	useServiceMods(t, "{}")
	masterdata.SetContentDir(t.TempDir())
	defer masterdata.SetContentDir("")
	h := loadMasterFile(t, path)
	ctx := context.Background()
	users := newMemUsers()
	list, err := NewGachaServiceServer(users, users, h).GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelEvent}})
	if err != nil {
		t.Fatal(err)
	}
	visible := map[int32]int{}
	for _, entry := range list.Gacha {
		visible[entry.GachaId]++
	}
	// The wire response includes a row per level, while the client
	// groups these under the base ID on the Event tab.
	boxes := 0
	for _, e := range h.Get().GachaEntries {
		if e.GachaLabelType != model.GachaLabelEvent {
			continue
		}
		boxes++
		if visible[e.GachaId] != 1 {
			t.Fatalf("Event box %d listed %d times", e.GachaId, visible[e.GachaId])
		}
		if box, _, ok := masterdata.EventSummonFor(e.GachaId); ok {
			for level := range box.Levels {
				if id := box.Base + int32(level); visible[id] != 1 {
					t.Fatalf("Event level %d listed %d times", id, visible[id])
				}
			}
		}
	}
	if boxes != 71 {
		t.Fatalf("listed %d Event boxes, want 68 ticket boxes and three Dream boxes", boxes)
	}
	for _, id := range []int32{300001, 301001, 317001, 317011, 317021, 319001, 319011, 319021} {
		if visible[id] != 0 {
			t.Fatalf("first-run box %d is still visible", id)
		}
	}
	for _, x := range []struct{ id, chapter, quest, ticket int32 }{
		{329001, 300, 220256, 6055}, {329011, 300, 220256, 6056}, {329021, 300, 220256, 6057},
		{324001, 317, 220191, 6042}, {324011, 317, 220191, 6043}, {324021, 317, 220191, 6044},
	} {
		t.Run(fmt.Sprint(x.id), func(t *testing.T) {
			ch, open, _ := masterdata.EventSummonRunAt(x.id, gametime.NowMillis())
			if ch != x.chapter || !open || visible[x.id] != 1 {
				t.Fatalf("listed %d times, linked chapter %d, active %t", visible[x.id], ch, open)
			}
			player := newMemUsers()
			quests := NewQuestServiceServer(player, player, h)
			gacha := NewGachaServiceServer(player, player, h)
			entry := findCatalogEntry(h.Get().GachaEntries, x.id)
			if entry == nil || len(entry.PricePhases) != 2 || entry.PricePhases[0].PriceId != x.ticket {
				t.Fatal("incorrect ticket or phase count")
			}
			phase := entry.PricePhases[0]
			for n := 0; n < 12 && player.user.ConsumableItems[x.ticket] < phase.Price; n++ {
				if _, err := quests.StartEventQuest(ctx, &pb.StartEventQuestRequest{EventQuestChapterId: ch, QuestId: x.quest, UserDeckNumber: 1}); err != nil {
					t.Fatal(err)
				}
				if _, err := quests.FinishEventQuest(ctx, &pb.FinishEventQuestRequest{EventQuestChapterId: ch, QuestId: x.quest}); err != nil {
					t.Fatal(err)
				}
			}
			before := player.user.ConsumableItems[x.ticket]
			if before < phase.Price {
				t.Fatalf("quest %d earned %d of ticket %d", x.quest, before, x.ticket)
			}
			_, err := gacha.Draw(ctx, &pb.DrawRequest{GachaId: x.id, GachaPricePhaseId: phase.PhaseId, ExecCount: 1})
			if err != nil || player.user.ConsumableItems[x.ticket] != before-phase.Price {
				t.Fatalf("incorrect ticket debit: %v", err)
			}
		})
	}
}

func TestOpenJPExchangeAndDrawLimits(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_OPEN_JP")
	if path == "" {
		t.Skip("requires a JP Everything master")
	}
	useServiceMods(t, "{}")
	masterdata.SetContentDir(t.TempDir())
	defer masterdata.SetContentDir("")
	h := loadMasterFile(t, path)
	u := newMemUsers()
	ctx := context.Background()
	// JP keeps the original Record medals for these reruns. The Global
	// conversion to medals 22 and 29 would make both shops unusable.
	for _, x := range []struct{ shop, chapter, quest, medal, item, cost int32 }{
		{6025, 508, 200654, 53, 602514, 2},
		{6025, 508, 200654, 54, 602508, 3},
		{6030, 513, 200737, 63, 603021, 2},
		{6030, 513, 200737, 64, 603014, 2},
		{6030, 513, 200737, 65, 603009, 2},
	} {
		t.Run(fmt.Sprintf("exchange-%d-medal-%d", x.shop, x.medal), func(t *testing.T) {
			player := newMemUsers()
			quests := NewQuestServiceServer(player, player, h)
			if _, err := quests.StartEventQuest(ctx, &pb.StartEventQuestRequest{EventQuestChapterId: x.chapter, QuestId: x.quest, UserDeckNumber: 1}); err != nil {
				t.Fatal(err)
			}
			if _, err := quests.FinishEventQuest(ctx, &pb.FinishEventQuestRequest{EventQuestChapterId: x.chapter, QuestId: x.quest}); err != nil {
				t.Fatal(err)
			}
			before := player.user.ConsumableItems[x.medal]
			if before < x.cost {
				t.Fatalf("quest %d yielded only %d medals", x.quest, before)
			}
			shop := NewShopServiceServer(player, player, h)
			_, err := shop.Buy(ctx, &pb.BuyRequest{ShopId: x.shop, ShopItems: map[int32]int32{x.item: 1}})
			if err != nil || player.user.ConsumableItems[x.medal] != before-x.cost || player.user.ShopItems[x.item].BoughtCount != 1 {
				t.Fatalf("wrong medal debit or stock count for item %d: %v", x.item, err)
			}
		})
	}
	u.user.Gem.PaidGem = 50000
	u.user.Gem.FreeGem = 90000
	gacha := NewGachaServiceServer(u, u, h)
	for _, x := range []struct{ id, phase, uses int32 }{{136, 0, 1}, {12, 0, 3}, {9100016, 0, 1}, {10016, 1, 15}} {
		e := findCatalogEntry(h.Get().GachaEntries, x.id)
		if e == nil || len(e.PricePhases) <= int(x.phase) {
			t.Fatal("missing draw", x.id)
		}
		// With the panel as its only page, the arrows leave the stage empty.
		if len(e.PromotionItems) == 0 && x.id != 10016 {
			t.Fatal("no second page", x.id)
		}
		p := e.PricePhases[x.phase]
		if p.DrawCount != 10 {
			t.Fatal("expected ten draws", x.id)
		}
		if x.id == 136 {
			rule, _ := masterdata.PhaseRuleFor(p.PhaseId)
			if rule.Guar != "r4w:water" || p.PriceType != model.PriceTypePaidGem || p.Price != 3000 {
				t.Fatal("lost Water guarantee or paid-only pricing")
			}
		}
		req := &pb.DrawRequest{GachaId: x.id, GachaPricePhaseId: p.PhaseId, ExecCount: 1}
		for i := int32(0); i < x.uses; i++ {
			if _, err := gacha.Draw(ctx, req); err != nil {
				t.Fatal(x.id, i, err)
			}
		}
		if x.id != 10016 {
			if _, err := gacha.Draw(ctx, req); err == nil {
				t.Fatal("exceeded allowance", x.id)
			}
		}
	}
	if u.user.Gem.PaidGem != 38000 || u.user.Gem.FreeGem != 45000 || u.user.ConsumableItems[8063] != 150 {
		t.Fatal("incorrect currency or shard balance")
	}
	shop := NewShopServiceServer(u, u, h)
	_, err := shop.Buy(ctx, &pb.BuyRequest{ShopId: 8064, ShopItems: map[int32]int32{806401: 1}})
	if err != nil || u.user.ConsumableItems[8063] != 0 || u.user.ShopItems[806401].BoughtCount != 1 {
		t.Fatal("Weekly D exchange", err)
	}
}
