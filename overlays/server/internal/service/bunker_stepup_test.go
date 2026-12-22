package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// shownStep checks the summon as the client lists it (one Gacha per step,
// each with its own price; the client shows the one whose StepNumber is
// CurrentStepNumber) and returns the step shown.
func shownStep(t *testing.T, srv *GachaServiceServer, entry store.GachaCatalogEntry) int32 {
	t.Helper()
	resp, err := srv.GetGachaList(context.Background(), &pb.GetGachaListRequest{GachaLabelType: []int32{entry.GachaLabelType}})
	if err != nil {
		t.Fatal(err)
	}
	var steps []*pb.Gacha
	for _, g := range resp.Gacha {
		if c := g.GetGachaModeStepupComposition(); c != nil && c.GachaStepGroupId == entry.GroupId {
			steps = append(steps, g)
		}
	}
	if len(steps) != int(entry.MaxStepNumber) {
		t.Fatalf("%d steps listed, summon has %d", len(steps), entry.MaxStepNumber)
	}
	current := steps[0].GetGachaModeStepupComposition().CurrentStepNumber
	var shown *pb.Gacha
	for i, g := range steps {
		c := g.GetGachaModeStepupComposition()
		if c.StepNumber != int32(i+1) || c.CurrentStepNumber != current {
			t.Fatalf("step %d listed as step %d of current %d", i+1, c.StepNumber, c.CurrentStepNumber)
		}
		if len(g.GachaPricePhase) != 1 || g.GachaPricePhase[0].GachaPricePhaseId != entry.PricePhases[i].PhaseId {
			t.Fatalf("step %d prices %v", i+1, g.GachaPricePhase)
		}
		if c.StepNumber == current {
			shown = g
		}
	}
	if shown == nil || !shown.GachaPricePhase[0].IsEnabled {
		t.Fatalf("no enabled Gacha for current step %d", current)
	}
	// The client asks for and draws the step by its own id.
	got, err := srv.GetGacha(context.Background(), &pb.GetGachaRequest{GachaId: []int32{shown.GachaId}})
	if err != nil || got.Gacha[shown.GachaId].GetGachaModeStepupComposition().GetStepNumber() != current {
		t.Fatalf("GetGacha %d: %v %v", shown.GachaId, got, err)
	}
	return current
}

func TestStepUpSummonMovesToNextStep(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	var entry store.GachaCatalogEntry
	for _, e := range cat.GachaEntries {
		if e.GachaModeType == model.GachaModeStepup && e.MaxStepNumber > 1 {
			entry = e
			break
		}
	}
	if entry.GachaId == 0 {
		t.Fatal("no step-up summon")
	}
	setClock(t, entry.StartDatetime+1)
	srv := NewGachaServiceServer(users, users, holder)
	u := &users.user
	u.Gem.FreeGem, u.Gem.PaidGem = 1_000_000, 1_000_000
	draw := func(step int32) (*pb.DrawResponse, error) {
		return srv.Draw(context.Background(), &pb.DrawRequest{
			GachaId: stepUpGachaId(entry, step), GachaPricePhaseId: entry.PricePhases[step-1].PhaseId, ExecCount: 1})
	}
	if got := shownStep(t, srv, entry); got != 1 {
		t.Fatalf("new summon shows step %d", got)
	}
	if _, err := draw(2); err == nil {
		t.Fatal("drew step 2 while on step 1")
	}
	for step := int32(1); step <= entry.MaxStepNumber; step++ {
		resp, err := draw(step)
		if err != nil {
			t.Fatalf("step %d: %v", step, err)
		}
		want := step%entry.MaxStepNumber + 1
		if next := resp.NextGacha.GetGachaModeStepupComposition(); next.StepNumber != want || next.CurrentStepNumber != want {
			t.Fatalf("after step %d the draw returns step %d (current %d)", step, next.StepNumber, next.CurrentStepNumber)
		}
		if got := shownStep(t, srv, entry); got != want {
			t.Fatalf("after step %d the summon shows step %d", step, got)
		}
	}
	if loops := u.Gacha.BannerStates[entry.GachaId].LoopCount; loops != 1 {
		t.Fatalf("loop count %d", loops)
	}
	// A save past the last step (summons once had more) starts again at 1.
	bs := u.Gacha.BannerStates[entry.GachaId]
	bs.StepNumber = entry.MaxStepNumber + 2
	u.Gacha.BannerStates[entry.GachaId] = bs
	if got := shownStep(t, srv, entry); got != 1 {
		t.Fatalf("a save past the last step shows step %d", got)
	}
	if _, err := draw(1); err != nil {
		t.Fatal(err)
	}
	if got := shownStep(t, srv, entry); got != 2 {
		t.Fatalf("after step 1 the summon shows step %d", got)
	}
}

func TestStepUpAppealWeapon(t *testing.T) {
	for asset, want := range map[string]int32{"step_up_530001": 1, "step_up_524001": 1, "step_up_532001": 2, "step_up_575001": 0, "unknown": 0} {
		e := store.GachaCatalogEntry{GachaId: 123, BannerAssetName: asset, GachaModeType: model.GachaModeStepup, MaxStepNumber: 5,
			PromotionItems: []store.GachaPromotionItem{{PossessionType: 2, PossessionId: 1234}}}
		for _, g := range protoGachas(e, nil, store.UserState{}) {
			m := g.GetGachaModeStepupComposition()
			if (len(m.PromotionGachaOddsItem) > 0) != (m.StepNumber == want) {
				t.Fatalf("%s step %d: wrong promotion, expected showcase on %d", asset, m.StepNumber, want)
			}
		}
		if len(e.PromotionItems) != 1 {
			t.Fatal("banner changed")
		}
	}
}

func TestStepPanelRewards(t *testing.T) {
	offers, _ := catalogById(t)
	if _, ok := offers[519001]; !ok {
		t.Skip("requires full catalog")
	}
	for id, step := range map[int32]int{553001: 1, 555001: 1, 604001: 2, 605001: 2, 606001: 2, 607001: 2, 610001: 2} {
		e := offers[id]
		if len(e.PricePhases) < step {
			t.Errorf("missing step for %d", id)
			continue
		}
		counts := map[int32]int32{}
		for _, item := range e.PricePhases[step-1].Bonuses {
			counts[item.PossessionId] += item.Count
		}
		if counts[300017] != 20 || counts[302024] != 20 || step == 1 && counts[2003] != 100 || step == 2 && (counts[314001] != 1 || counts[325001] != 10) {
			t.Errorf("partial step bonus %d: %v", id, counts)
		}
	}
	for id, expected := range map[int32][][]int32{
		519001:  {{321010, 50, 321011, 50, 200004, 1000}, {312003, 1, 200004, 1000}, {2003, 100, 200004, 1000}},
		515001:  {{501001, 2, 2003, 30}, {501001, 2, 2003, 50}, nil, nil, {501001, 2}},
		530001:  {{2003, 50}, {2003, 50}, {2003, 50}, {311003, 10, 2003, 50}, {312003, 1, 2003, 50}},
		590001:  {{312003, 1}, {312003, 1}, {312003, 1}, {312003, 1}},
		9000054: {nil, {402001, 250, 402002, 100}, nil, {2003, 50, 402001, 350, 402002, 150}},
	} {
		e, ok := offers[id]
		if !ok && id == 9000054 && japaneseMaster(t) {
			continue
		}
		if len(e.PricePhases) < len(expected) {
			t.Errorf("missing %d", id)
			continue
		}
		for index, items := range expected {
			if items == nil {
				continue
			}
			p := e.PricePhases[index]
			if len(p.Bonuses)*2 != len(items) {
				t.Errorf("%d step %d: %+v", id, index+1, p.Bonuses)
				continue
			}
			for j, b := range p.Bonuses {
				if b.PossessionId != items[j*2] || b.Count != items[j*2+1] || (b.PossessionType == 6) != (b.PossessionId == 2003) {
					t.Errorf("%d step %d: %+v", id, index+1, b)
				}
			}
			if id != 530001 && len(stepUpGacha(e, nil, store.UserState{}, p.StepNumber).GetGachaModeStepupComposition().PromotionGachaOddsItem) != 0 {
				t.Errorf("%d step %d overlays item art", id, index+1)
			}
		}
	}
}
