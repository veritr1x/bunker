package service

import (
	"context"
	"encoding/json"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestHiddenStoryClaimAndLibraryMod(t *testing.T) {
	h, u := harness(t)
	ctx := context.Background()
	srv := NewGimmickServiceServer(u, u, h)
	data := NewDataServiceServer(u, u, h)
	library := func() map[int32]int32 {
		r, err := data.GetUserData(ctx, &pb.UserDataGetRequest{TableName: []string{"IUserImportantItem"}})
		if err != nil {
			t.Fatal(err)
		}
		var rows []struct{ ImportantItemId, Count int32 }
		if err := json.Unmarshal([]byte(r.UserDataJson["IUserImportantItem"]), &rows); err != nil {
			t.Fatal(err)
		}
		ids := map[int32]int32{}
		for _, r := range rows {
			ids[r.ImportantItemId] = r.Count
		}
		return ids
	}
	u.user.Quests[11] = store.UserQuestState{QuestId: 11, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 1}
	key := &pb.GimmickKey{GimmickSequenceScheduleId: 900101, GimmickSequenceId: 900101, GimmickId: 91011001}
	_, err := srv.Unlock(ctx, &pb.UnlockRequest{GimmickKey: []*pb.GimmickKey{key}})
	if err != nil {
		t.Fatal(err)
	}
	req := &pb.UpdateGimmickProgressRequest{GimmickSequenceScheduleId: 900101, GimmickSequenceId: 900101, GimmickId: 91011001, GimmickOrnamentIndex: 1, ProgressValueBit: 1, FlowType: 2}
	claim := func(want bool) {
		t.Helper()
		r, err := srv.UpdateGimmickProgress(ctx, req)
		if err != nil || r.IsSequenceCleared != want || (len(r.GimmickSequenceClearReward) > 0) != want {
			t.Fatalf("want clear %t, got %v %v", want, r, err)
		}
	}
	mission := store.UserMissionState{MissionId: 500005, MissionProgressStatusType: missions.StatusClear}
	q := store.QuestMissionKey{QuestId: 20004, QuestMissionId: 50002}
	claim(false)
	u.user.Missions[500005] = mission
	claim(false)
	delete(u.user.Missions, 500005)
	u.user.QuestMissions[q] = store.UserQuestMissionState{QuestId: q.QuestId, QuestMissionId: q.QuestMissionId, IsClear: true}
	claim(false)
	if len(u.user.Gimmick.Progress) != 0 || len(u.user.Gimmick.OrnamentProgress) != 0 || library()[510101] != 0 {
		t.Fatal("early tap changed save")
	}
	// A completed mission cannot bypass a chapter prerequisite.
	saved := u.user.Quests[11]
	delete(u.user.Quests, 11)
	u.user.Missions[500005] = mission
	claim(false)
	u.user.Quests[11] = saved
	mission.MissionProgressStatusType = missions.StatusRewardReceived
	u.user.Missions[500005] = mission
	req.GimmickId = 91012002
	claim(false)
	req.GimmickId = 91011001
	claim(true)
	claim(false)
	before := library()
	if before[510101] != 1 || before[510102] != 0 {
		t.Fatal("unexpected story ownership", before)
	}
	useServiceMods(t, `{"freeHiddenStories":true}`)
	shown := library()
	n := 0
	for _, item := range table[masterdata.EntityMImportantItem]("m_important_item") {
		if item.ReportId != 0 {
			n++
			if shown[item.ImportantItemId] != 1 {
				t.Fatal("missing story", item.ImportantItemId)
			}
		}
	}
	if n != 210 || len(shown) != len(before)+209 || len(u.user.ImportantItems) != len(before) {
		t.Fatalf("reports=%d library=%d", n, len(shown))
	}
	useServiceMods(t, `{}`)
	if after := library(); len(after) != len(before) || after[510101] != 1 || after[510102] != 0 || u.user.Missions[500005] != mission {
		t.Fatal("mod changed earned progress")
	}
}

func TestPremiumPassPurchaseAndRewards(t *testing.T) {
	h, u := harness(t)
	now := gametime.NowMillis()
	var active int
	for _, p := range table[masterdata.EntityMMissionPass]("m_mission_pass") {
		if p.StartDatetime <= now && now < p.EndDatetime {
			active++
			if p.MissionPassId != 10012 || p.PremiumItemId != 10009 || p.MissionPassRewardGroupId != 10005 {
				t.Fatal("pass", p)
			}
		}
	}
	if active == 0 {
		t.Skip("uses extended content dates")
	}
	if active != 1 {
		t.Fatal("active passes", active)
	}
	open := false
	for _, shop := range table[masterdata.EntityMShop]("m_shop") {
		if shop.ShopId == 13009 && shop.StartDatetime <= now && now < shop.EndDatetime {
			open = true
		}
	}
	if !open {
		t.Fatal("premium pass shop closed")
	}
	oldHolder := bunkerHolder
	oldMissions, oldLabel := missions.RunningHolder(), missions.GachaLabel
	InitBunker(h)
	defer func() { bunkerHolder = oldHolder; missions.SetHolder(oldMissions); missions.GachaLabel = oldLabel }()
	u.user.Ext.EnsureMaps()
	u.user.Ext.MissionPass[10012] = store.MissionPassPointState{MissionPassId: 10012, Point: 1500, NoPremiumRewardReceivedLevel: 4, LatestVersion: now}
	ctx := context.Background()
	rewards := NewMissionServiceServer(u, u, h)
	claim := func(want int) {
		t.Helper()
		result, err := rewards.ReceiveMissionPassRewards(ctx, &pb.ReceiveMissionPassRewardsRequest{MissionPassId: 10012})
		if err != nil || len(result.ReceivedPossession) != want {
			t.Fatalf("expected %d rewards, got %v %v", want, result, err)
		}
	}
	claim(11)
	claim(0)
	shop := NewShopServiceServer(u, u, h)
	if _, err := shop.CreatePurchaseTransaction(ctx, &pb.CreatePurchaseTransactionRequest{ShopId: 13009, ShopItemId: 1300009}); err != nil || u.user.PremiumItems[10009] == 0 {
		t.Fatal("premium pass missing", err)
	}
	claim(27)
	claim(0)
	if p := u.user.Ext.MissionPass[10012]; p.Point != 1500 || p.PremiumRewardReceivedLevel != 15 || p.NoPremiumRewardReceivedLevel != 15 {
		t.Fatal("pass progress", p)
	}
}

func TestPremiumTicketEligibility(t *testing.T) {
	h, u := harness(t)
	u.user.ConsumableItems[1002] = 100
	u.user.ConsumableItems[1003] = 100
	u.user.Gem.FreeGem, u.user.Gem.PaidGem = 0, 0
	ctx := context.Background()
	srv := NewGachaServiceServer(u, u, h)
	out, err := srv.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
	if err != nil {
		t.Fatal(err)
	}
	banners := map[int32]*pb.Gacha{}
	for _, g := range out.Gacha {
		banners[g.GachaId] = g
	}
	if banners[416] == nil && banners[483] == nil {
		t.Skip("uses extended content dates")
	}
	for _, e := range h.Get().GachaEntries {
		if e.GachaModeType != model.GachaModeBasic || e.GachaLabelType != model.GachaLabelPremium {
			continue
		}
		var paid, regular, single, ten bool
		ids := map[int32]bool{}
		for _, p := range e.PricePhases {
			if ids[p.PhaseId] {
				t.Fatal("duplicate phase", e.GachaId, p.PhaseId)
			}
			ids[p.PhaseId] = true
			switch p.PriceType {
			case model.PriceTypePaidGem:
				paid = paid || p.Price > 0
			case model.PriceTypeGem:
				regular = regular || p.Price > 0
			case model.PriceTypeConsumableItem:
				single = single || p.PriceId == model.ConsumableIdPremiumTicket
				ten = ten || p.PriceId == model.ConsumableIdPremiumTicketTen
			}
		}
		if single != ten || (paid && !regular && single) {
			t.Fatalf("invalid premium tickets on %d", e.GachaId)
		}
	}
	for _, id := range []int32{401, 483, 558, 559, 560, 570, 571, 573, 578, 579, 599} {
		g := banners[id]
		if g == nil || len(g.GachaPricePhase) != 1 || g.GachaPricePhase[0].PriceType != model.PriceTypePaidGem {
			t.Fatalf("paid-only %d: %v", id, g)
		}
		for _, suffix := range []int32{2, 3} {
			if _, err := srv.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: id*model.PhaseIdMultiplier + suffix, ExecCount: 1}); err == nil {
				t.Fatal("stale ticket draw", id)
			}
		}
	}
	if u.user.ConsumableItems[1002] != 100 || u.user.ConsumableItems[1003] != 100 {
		t.Fatal("charged a rejected ticket")
	}
	for _, id := range []int32{416, 443, 444, 445, 467, 471, 475, 476} {
		g := banners[id]
		if g == nil || len(g.GachaPricePhase) != 2 {
			t.Fatal("missing pair", id)
		}
		for i, item := range []int32{1002, 1003} {
			p := g.GachaPricePhase[i]
			before := u.user.ConsumableItems[item]
			if p.PriceId != item || p.PriceType != model.PriceTypeConsumableItem || !p.IsEnabled {
				t.Fatal("wrong ticket", id, p)
			}
			result, err := srv.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: p.GachaPricePhaseId, ExecCount: 1})
			if err != nil || len(result.GetGachaResult()) != []int{1, 10}[i] || u.user.ConsumableItems[item] != before-1 {
				t.Fatal("draw failed", id, item, err)
			}
			if id == 444 || id == 445 {
				rule, ok := masterdata.PhaseRuleFor(p.GachaPricePhaseId)
				if !ok || rule.Rate != 2.5 || !rule.Feat4 {
					t.Fatal("lost festival rule", id, item, rule)
				}
			}
		}
	}
}
