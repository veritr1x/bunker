package service

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/mods"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/userdata"
)

func TestAllInOneLabels(t *testing.T) {
	if stars(model.RarityLegend) != "★5" {
		t.Fatal("wrong legendary rate label")
	}
	offer := masterdata.WithAllInOne(nil, &masterdata.GachaCatalog{AllInOne: []masterdata.GachaPoolItem{{PossessionId: 1}}})[0]
	if offer.GachaDecorationType != model.GachaDecorationFestival {
		t.Fatal("missing summon stage decoration")
	}
	if periodHTML(nil, offer, false) != "" {
		t.Fatal("permanent offer has a date")
	}
	n := &Notices{loaded: true}
	images := n.SummonImages([]store.GachaCatalogEntry{offer})
	if len(images) != 5 || images[masterdata.AllInOneAsset+")ch031001_gacha"] == "" {
		t.Fatal("missing banner pieces")
	}
}

func TestAllInOneMod(t *testing.T) {
	for _, mode := range []string{"all", "choose", "none", "calendar"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			if mode == "calendar" {
				setClock(t, 1665000000000)
			} else {
				selection := `{"mode":"` + mode + `"}`
				if mode == "choose" {
					selection = `{"mode":"choose","open":[144]}`
				}
				if err := os.WriteFile(filepath.Join(dir, "content.json"), []byte(`{"summons":`+selection+`}`), 0600); err != nil {
					t.Fatal(err)
				}
			}
			masterdata.SetContentDir(dir)
			t.Cleanup(func() { masterdata.SetContentDir("") })
			mods.SetPath(filepath.Join(dir, "mods.json"))
			t.Cleanup(func() { mods.SetPath("") })
			holder, users := harness(t)
			srv := NewGachaServiceServer(users, users, holder)
			ctx := context.Background()
			id := masterdata.AllInOneID
			check := func(on bool) {
				t.Helper()
				list, err := srv.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
				if err != nil {
					t.Fatal(err)
				}
				found := false
				for i, g := range list.Gacha {
					if g.GachaId == id {
						if i != 0 {
							t.Fatalf("unexpected banner at index %d", i)
						}
						found = true
					}
				}
				one, err := srv.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{id}})
				if err != nil || found != on || (one.Gacha[id] != nil) != on {
					t.Fatalf("enabled=%t, listed=%t, lookup error=%v", on, found, err)
				}
			}
			check(false)
			useServiceMods(t, `{"allInOne":true}`)
			check(true)
			phase := findCatalogEntry(holder.Get().GachaEntries, id).PricePhases[0]
			useServiceMods(t, `{}`)
			check(false)
			if _, err := srv.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: phase.PhaseId, ExecCount: 1}); err == nil {
				t.Fatal("cached draw succeeded after the mod was disabled")
			}
		})
	}
}

func TestAllInOneLiveCatalog(t *testing.T) {
	useServiceMods(t, `{"allInOne":true}`)
	holder, users := harness(t)
	cat := holder.Get()
	srv := NewGachaServiceServer(users, users, holder)
	ctx := context.Background()
	list, err := srv.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
	if err != nil || len(list.Gacha) == 0 || list.Gacha[0].GachaId != masterdata.AllInOneID {
		t.Fatalf("first offer: %v", err)
	}
	offer := list.Gacha[0]
	pool := cat.GachaPool.AllInOne
	if weaponAssets()[410031] != "wp003504.11" {
		t.Fatalf("wrong evolution name %s", weaponAssets()[410031])
	}
	seen := map[[2]int32]bool{}
	counts := map[int32]int{}
	for _, p := range pool {
		key := [2]int32{p.PossessionType, p.PossessionId}
		if seen[key] {
			t.Fatalf("duplicate: %v", key)
		}
		seen[key] = true
		counts[p.PossessionType]++
	}
	if counts[int32(model.PossessionTypeWeapon)] != 528 || counts[int32(model.PossessionTypeCostume)] != 280 {
		t.Fatalf("wrong catalog: %v", counts)
	}
	for _, item := range pool {
		if item.PossessionType != int32(model.PossessionTypeWeapon) {
			continue
		}
		id := item.PossessionId
		if id < 110000 || (410000 <= id && id < 460000) {
			t.Fatalf("story weapon in All in One: %d", id)
		}
	}
	for _, id := range []int32{10100, 24008, 31033, 44004, 55003} {
		if !seen[[2]int32{int32(model.PossessionTypeCostume), id}] {
			t.Fatalf("missing costume %d", id)
		}
	}
	cards := offer.GetGachaModeBasic().GetPromotionGachaOddsItem()
	wantCards := []int32{22004, 24008, 21002}
	if len(cards) != len(wantCards) {
		t.Fatalf("unexpected carousel: %d cards", len(cards))
	}
	listed := map[int32]bool{}
	for i, card := range cards {
		it := card.GachaItem
		if it.PossessionType != int32(model.PossessionTypeCostume) || !seen[[2]int32{it.PossessionType, it.PossessionId}] ||
			listed[it.PossessionId] || card.IsTarget || it.PossessionId != wantCards[i] || it.PromotionOrder != int32(i+1) ||
			card.GachaItemBonus.GetPossessionId() != cat.GachaPool.AllInOneDisplayWeapon(it.PossessionId) || card.GachaItemBonus.GetPossessionId() == 0 {
			t.Fatalf("invalid preview %d: %v", i, card)
		}
		listed[it.PossessionId] = true
	}
	if len(offer.GachaPricePhase) != 2 {
		t.Fatal("missing draw options")
	}
	for i, p := range offer.GachaPricePhase {
		if !p.IsEnabled || p.DrawCount != []int32{1, 10}[i] || p.Price != 0 {
			t.Fatalf("option: %v", p)
		}
		for n := 0; n < 12; n++ {
			res, err := srv.Draw(ctx, &pb.DrawRequest{GachaId: offer.GachaId, GachaPricePhaseId: p.GachaPricePhaseId, ExecCount: 1})
			if err != nil || len(res.GachaResult) != int(p.DrawCount) {
				t.Fatalf("draw: %v", err)
			}
			for _, got := range res.GachaResult {
				it := got.GachaItem
				if !seen[[2]int32{it.PossessionType, it.PossessionId}] || got.GachaItemBonus.GetCount() != 0 ||
					(it.PossessionType == int32(model.PossessionTypeCostume) && got.GachaItemBonus.GetPossessionId() != cat.GachaPool.AllInOneDisplayWeapon(it.PossessionId)) {
					t.Fatalf("unexpected outcome: %v", got)
				}
			}
		}
	}
}

// Exercise the reveal and actual inventory separately for every costume,
// including story costumes whose weapon cannot be rolled.
func TestAllInOneCostumeReveals(t *testing.T) {
	useServiceMods(t, `{"allInOne":true}`)
	holder, users := harness(t)
	cat := holder.Get()
	srv := NewGachaServiceServer(users, users, holder)
	offer := findCatalogEntry(cat.GachaEntries, masterdata.AllInOneID)
	if offer == nil {
		t.Fatal("missing All in One")
	}
	items := cat.GachaPool.AllInOne
	defer func() { cat.GachaPool.AllInOne = items }()
	for _, item := range items {
		if item.PossessionType != int32(model.PossessionTypeCostume) {
			continue
		}
		users.user = newMemUsers().user
		before := len(users.user.Weapons)
		cat.GachaPool.AllInOne = []masterdata.GachaPoolItem{item}
		res, err := srv.Draw(context.Background(), &pb.DrawRequest{
			GachaId: offer.GachaId, GachaPricePhaseId: offer.PricePhases[0].PhaseId, ExecCount: 1,
		})
		if err != nil || len(res.GachaResult) != 1 {
			t.Fatalf("costume %d draw: %v", item.PossessionId, err)
		}
		got := res.GachaResult[0]
		ref := got.GetGachaItemBonus()
		if got.GachaItem.PossessionId != item.PossessionId || ref.GetPossessionType() != int32(model.PossessionTypeWeapon) ||
			ref.GetPossessionId() == 0 || cat.Quest.WeaponById[ref.GetPossessionId()].RarityType != item.RarityType ||
			weaponAssets()[ref.GetPossessionId()] == "" || ref.GetCount() != 0 || len(users.user.Weapons) != before {
			t.Fatalf("costume %d: invalid reveal or unexpected bonus weapon: %v", item.PossessionId, got)
		}
	}
}

func TestRoomDropRoutes(t *testing.T) {
	holder, users := harness(t)
	ctx := context.Background()
	setClock(t, users.user.RegisterDatetime+90000000)
	room := NewPortalCageServiceServer(users, users, holder)
	world := NewGimmickServiceServer(users, users, holder)
	first, err := room.GetDropItem(ctx, nil)
	if err != nil || len(first.PortalCageDropItem) != 3 {
		t.Fatalf("first: %v %v", first, err)
	}
	k := masterdata.RoomDropKey
	base := users.user.Gimmick.OrnamentProgress[k].BaseDatetime
	if base == 0 || users.user.PortalCageStatus.DropItemStartDatetime != base {
		t.Fatal("map time did not reset")
	}
	req := &pb.UpdateGimmickProgressRequest{GimmickId: k.GimmickId, GimmickSequenceId: k.GimmickSequenceId, GimmickSequenceScheduleId: k.GimmickSequenceScheduleId, GimmickOrnamentIndex: k.GimmickOrnamentIndex}
	setClock(t, base+3600000)
	if _, err := world.UpdateGimmickProgress(ctx, req); err != nil || users.user.Gimmick.OrnamentProgress[k].BaseDatetime != base {
		t.Fatal("empty collection reset timer")
	}
	setClock(t, base+28801000)
	if _, err := world.UpdateGimmickProgress(ctx, req); err != nil || users.user.PortalCageStatus.DropItemStartDatetime <= base {
		t.Fatal("map collection did not reset room")
	}
	after, err := room.GetDropItem(ctx, nil)
	if err != nil || len(after.PortalCageDropItem) != 0 {
		t.Fatal("duplicate award")
	}
}

// With the real game data: while there is story to play, the game is told of
// no pile, as its map would report one that the room does not show. At the
// story's last scene it is told of all three items, or of one light until the first pickup.
func TestRoomPileOnTheGameData(t *testing.T) {
	_, users := harness(t)
	setClock(t, users.user.RegisterDatetime+90000000)
	const table = "IUserPortalCageStatus"
	for _, c := range []struct {
		scene, tutorial, count int32
		start                  int64
	}{{611, 0, 3, 0}, {2480, 0, 1, users.user.RegisterDatetime}, {2480, 10, 3, users.user.RegisterDatetime}} {
		users.user.MainQuest.CurrentQuestSceneId, users.user.MainQuest.HeadQuestSceneId = c.scene, c.scene
		users.user.Tutorials = map[int32]store.TutorialProgressState{int32(model.TutorialTypePortalCageDropItem): {ProgressPhase: c.tutorial}}
		row := userdata.ProjectTables(users.user, []string{table})[table]
		if !strings.Contains(row, fmt.Sprintf(`"dropItemStartDatetime":%d,`, c.start)) || !strings.Contains(row, fmt.Sprintf(`"currentDropItemCount":%d,`, c.count)) {
			t.Errorf("scene %d, tutorial at %d: %s, want a pile of %d begun at %d", c.scene, c.tutorial, row, c.count, c.start)
		}
	}
}
