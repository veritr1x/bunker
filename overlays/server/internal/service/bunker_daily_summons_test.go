package service

import (
	"context"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestDailySummonSchedules(t *testing.T) {
	early := store.GachaCatalogEntry{
		GachaId: 999, GachaLabelType: model.GachaLabelPortalCage, GachaAutoResetType: model.GachaAutoResetDaily,
		StartDatetime: 100, EndDatetime: 500, IsUserGachaUnlock: true,
		PricePhases: []store.GachaPricePhaseEntry{{PhaseId: 301, LimitExecCount: 1, DrawCount: 5}},
	}
	late := early
	late.GachaId, late.StartDatetime = 10, 200
	late.PricePhases = []store.GachaPricePhaseEntry{{PhaseId: 308, LimitExecCount: 1, DrawCount: 5}}
	entries := []store.GachaCatalogEntry{late, early}
	for now, want := range map[int64]int32{99: 0, 100: 999, 200: 10, 499: 10, 500: 0} {
		got := currentDailySummon(entries, now)
		if (got == nil) != (want == 0) || (got != nil && got.GachaId != want) {
			t.Fatalf("wrong daily schedule at %d", now)
		}
	}
}

func TestDailySummonMenuAndRoom(t *testing.T) {
	useServiceMods(t, "{}")
	holder, users := harness(t)
	const now = 1709000000000
	setClock(t, now)
	srv := NewGachaServiceServer(users, users, holder)
	ctx := context.Background()
	catalog := holder.Get().GachaEntries
	active := currentDailySummon(catalog, now)
	if active == nil || active.GachaId != 50030 {
		t.Fatal("missing February 2024 renewal")
	}
	id := active.GachaId
	list := func(labels ...int32) []*pb.Gacha {
		t.Helper()
		out, err := srv.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: labels})
		if err != nil {
			t.Fatal(err)
		}
		return out.Gacha
	}
	check := func(want int) {
		t.Helper()
		count := 0
		for i, offer := range list(model.GachaLabelPremium) {
			if entry := findCatalogEntry(catalog, offer.GachaId); entry == nil || entry.GachaLabelType != model.GachaLabelPortalCage {
				continue
			}
			count++
			if i != want || offer.GachaId != id || offer.GachaLabelType != model.GachaLabelPremium ||
				offer.GetGachaModeBasic().GetGachaAssetName() != "daily_3" || len(offer.GachaPricePhase) != 1 {
				t.Fatalf("unexpected daily summon %d at %d, want position %d", offer.GachaId, i, want)
			}
			p := offer.GachaPricePhase[0]
			if p.Price != 0 || p.DrawCount != 5 || p.LimitExecCount != 1 || !p.IsEnabled || p.GachaPricePhaseId != 308 {
				t.Fatalf("daily draw terms: %v", p)
			}
		}
		if (want >= 0 && count != 1) || (want < 0 && count != 0) {
			t.Fatalf("found %d daily summons, expected position %d", count, want)
		}
		room, err := srv.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{id}})
		if err != nil || room.Gacha[id] == nil || room.Gacha[id].GachaLabelType != model.GachaLabelPortalCage ||
			room.Gacha[id].GachaPricePhase[0].IsEnabled != (want >= 0) {
			t.Fatalf("daily door and menu disagree: %v", err)
		}
	}
	check(0)
	for _, g := range list(model.GachaLabelEvent, model.GachaLabelChapter) {
		if g.GachaId == id {
			t.Fatal("daily summon leaked into Chapter or Event")
		}
	}
	useServiceMods(t, `{"allInOne":true}`)
	if all := list(); len(all) < 2 || all[0].GachaId != masterdata.AllInOneID || all[1].GachaId != id || all[0].SortOrder >= all[1].SortOrder {
		t.Fatal("all-in-one must stay first when enabled")
	}
	check(1)
	req := &pb.DrawRequest{GachaId: id, GachaPricePhaseId: 308, ExecCount: 1}
	out, err := srv.Draw(ctx, req)
	if err != nil || len(out.GachaResult) != 5 || len(out.GachaBonus) != 3 {
		t.Fatalf("daily draw: %v, %d results, %d bonuses", err, len(out.GetGachaResult()), len(out.GetGachaBonus()))
	}
	for i, item := range []int32{501001, 501002, 311003} {
		b := out.GachaBonus[i]
		if b.PossessionType != int32(model.PossessionTypeMaterial) || b.PossessionId != item || b.Count != 1 {
			t.Fatalf("wrong bonus %v", b)
		}
	}
	check(-1)
	if _, err := srv.Draw(ctx, req); err == nil {
		t.Fatal("second daily draw succeeded")
	}
	var doors []store.GachaCatalogEntry
	for _, e := range catalog {
		if e.GachaLabelType == model.GachaLabelPortalCage {
			doors = append(doors, e)
		}
	}
	badges := freeSummonBadges(doors, &users.user, gametime.NowMillis())
	if len(badges) != 1 || badges[0].DisplayStartDatetime.AsTime().UnixMilli() <= now {
		t.Fatal("older schedules kept FREE lit")
	}
	setClock(t, now+(24*time.Hour).Milliseconds())
	check(1)
}
