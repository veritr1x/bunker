package service

import (
	"context"
	"os"
	"path/filepath"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// Use the Full preset, since historical masters intentionally close earlier runs.
func TestContentReruns(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_RERUN_MASTER")
	if path == "" {
		t.Skip("requires a Full master with the Record editions")
	}
	dir := t.TempDir()
	masterdata.SetContentDir(dir)
	defer masterdata.SetContentDir("")
	h := loadMasterFile(t, path)
	ctx := context.Background()
	u := newMemUsers()
	u.user.EnsureMaps()
	u.user.Gem.FreeGem = 90000
	srv := NewGachaServiceServer(u, u, h)
	list, err := srv.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
	if err != nil {
		t.Fatal(err)
	}
	count := map[int32]int{}
	for _, g := range list.Gacha {
		count[g.GachaId]++
	}
	t.Logf("Premium IDs: %d", len(count))
	for _, id := range []int32{410, 506, 507, 433, 9505061, 9505062, 9505071, 9505072} {
		if count[id] != 1 {
			t.Fatalf("summon %d listed %d times", id, count[id])
		}
		e := findCatalogEntry(h.Get().GachaEntries, id)
		p := e.PricePhases[0]
		if id == 410 || id == 506 || id == 507 {
			continue
		}
		price, draws := int32(3000), int32(10)
		if id == 433 {
			price, draws = 0, 1
		} else if e.MedalConsumableItemId != 8170 || e.GachaAutoResetType != model.GachaAutoResetDaily {
			t.Fatalf("%d lost its exchange or daily limit", id)
		}
		if p.Price != price || p.DrawCount != draws || p.LimitExecCount != 1 {
			t.Fatalf("unexpected terms for %d: %+v", id, p)
		}
		before := u.user.Gem.FreeGem
		req := &pb.DrawRequest{GachaId: id, GachaPricePhaseId: p.PhaseId, ExecCount: 1}
		if _, err := srv.Draw(ctx, req); err != nil {
			t.Fatal(id, err)
		}
		if _, err := srv.Draw(ctx, req); err == nil || u.user.Gem.FreeGem != before-price {
			t.Fatalf("incorrect draw limit or charge on %d", id)
		}
		t.Logf("Summon %d, %s, %d draws for %d, second use refused", id, e.BannerAssetName, draws, price)
	}
	if _, err := os.Stat(filepath.Join(dir, "summon-list.json")); err != nil {
		t.Fatal(err)
	}
	chapters := map[int32]int32{}
	now := gametime.NowMillis()
	for _, ch := range table[masterdata.EntityMEventQuestChapter]("m_event_quest_chapter") {
		if ch.StartDatetime <= now && now < ch.EndDatetime {
			chapters[ch.EventQuestChapterId] = ch.EventQuestLinkId
		}
	}
	links := map[int32]masterdata.EntityMEventQuestLink{}
	for _, link := range table[masterdata.EntityMEventQuestLink]("m_event_quest_link") {
		links[link.EventQuestLinkId] = link
	}
	type run struct{ chapter, quest, shop, medal, item, cost int32 }
	runs := []run{
		{512, 200331, 6037, 83, 603717, 2}, {522, 200551, 6038, 86, 603818, 2},
		{542, 200825, 6058, 134, 605824, 2}, {549, 201012, 6049, 114, 604925, 2},
		{556, 201129, 6060, 138, 606032, 2}, {572, 201360, 6083, 196, 608326, 2},
		{573, 201395, 6084, 200, 608437, 2},
	}
	// These original quest IDs belong to the final edition after expansion.
	for i := range runs {
		for chapters[runs[i].chapter+10000000] != 0 {
			runs[i].chapter += 10000000
		}
	}
	if chapters[500] != 0 {
		runs = append(runs, run{500, 200001, 6001, 7, 600053, 30})
	}
	if chapters[20000510] != 0 {
		runs = append(runs, run{510, 1000200271, 6008, 25, 600836, 2},
			run{10000510, 1010200271, 6020, 46, 602037, 2}, run{20000510, 200271, 6064, 149, 606451, 2})
	} else {
		runs = append(runs, run{510, 200271, 6064, 149, 606451, 2})
	}
	for _, r := range runs {
		link := links[chapters[r.chapter]]
		if link.DestinationDomainId != r.shop || link.PossessionId != r.medal {
			t.Fatalf("wrong exchange link for %d: %+v", r.chapter, link)
		}
		player := newMemUsers()
		quests := NewQuestServiceServer(player, player, h)
		for n := 0; n < 30 && player.user.ConsumableItems[r.medal] < r.cost; n++ {
			before := player.user.ConsumableItems[r.medal]
			_, err := quests.StartEventQuest(ctx, &pb.StartEventQuestRequest{EventQuestChapterId: r.chapter, QuestId: r.quest, UserDeckNumber: 1})
			if err != nil {
				t.Fatal(r.chapter, err)
			}
			_, err = quests.FinishEventQuest(ctx, &pb.FinishEventQuestRequest{EventQuestChapterId: r.chapter, QuestId: r.quest})
			if err != nil || player.user.ConsumableItems[r.medal] <= before {
				t.Fatal("medal drop", r.chapter, r.medal, err)
			}
		}
		earned := player.user.ConsumableItems[r.medal]
		shop := NewShopServiceServer(player, player, h)
		_, err := shop.Buy(ctx, &pb.BuyRequest{ShopId: r.shop, ShopItems: map[int32]int32{r.item: 1}})
		if err != nil || player.user.ConsumableItems[r.medal] != earned-r.cost || player.user.ShopItems[r.item].BoughtCount != 1 {
			t.Fatal("exchange", r.chapter, r.item, earned, err)
		}
		t.Logf("Record %d, quest %d, medal %d earned %d, spent %d in shop %d", r.chapter, r.quest, r.medal, earned, r.cost, r.shop)
	}
}
