package service

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"
)

func TestChapterBoxButtonLimits(t *testing.T) {
	for _, tc := range []struct {
		left, tickets int32
		hide          bool
	}{
		{356, 400, false}, {100, 124, false}, {99, 124, true},
		{56, 174, true}, {56, 55, false}, {10, 124, true}, {6, 124, true},
		{1, 124, true}, {0, 124, true},
	} {
		one := &pb.GachaPricePhase{PriceId: 2002, DrawCount: 1, IsEnabled: true}
		ten := &pb.GachaPricePhase{PriceId: 2002, DrawCount: 10, IsEnabled: true}
		hide := chapterDrawOptions([]*pb.GachaPricePhase{one, ten}, tc.left, map[int32]int32{2002: tc.tickets})
		if hide != tc.hide || one.EachMaxExecCount != min(tc.left, 100) || ten.EachMaxExecCount != min(tc.left/10, 10) ||
			one.IsEnabled != (tc.left > 0) || ten.IsEnabled != (tc.left >= 10) {
			t.Errorf("%d prizes, %d tickets: hide=%t, single=%v, ten=%v", tc.left, tc.tickets, hide, one, ten)
		}
	}
}

// The client sends a 100-pull as successive calls on the single-ticket phase.
// With 56 prizes and 174 tickets it can finish five tens and one six.
func TestDarkMemoryContinuousDraws(t *testing.T) {
	holder, users := harness(t)
	const id = model.ChapterGachaIdBase
	entry := findCatalogEntry(holder.Get().GachaEntries, id)
	if entry == nil || entry.UnlockConditionType != model.GachaUnlockDarkMemories {
		t.Fatal("missing Dark Memory box")
	}
	setClock(t, 1_800_000_000_000)
	u := &users.user
	u.EnsureMaps()
	u.Tutorials[int32(model.TutorialTypeEndContents)] = store.TutorialProgressState{ProgressPhase: model.TutorialPhaseEndContentsFirst}
	one := entry.PricePhases[0]
	total := gacha.Box(u, *entry, gametime.NowMillis()).Left
	u.ConsumableItems[one.PriceId] = total - 56 + 174
	handler := holder.Get().GachaHandler
	if _, err := handler.HandleDraw(u, *entry, one.PhaseId, total-56); err != nil {
		t.Fatal(err)
	}
	svc := NewGachaServiceServer(users, users, holder)
	ctx := context.Background()
	resp, err := svc.GetGacha(ctx, &pb.GetGachaRequest{GachaId: []int32{id}})
	if err != nil {
		t.Fatal(err)
	}
	g := resp.Gacha[id]
	for left := int32(56); ; {
		if g == nil || !g.GetGachaModeBoxComposition().IsHideMultipleDrawButton ||
			g.GachaPricePhase[0].EachMaxExecCount != left || g.GachaPricePhase[0].IsEnabled != (left > 0) ||
			u.ConsumableItems[one.PriceId] != 118+left {
			t.Fatalf("%d left, %d tickets, next summon %v", left, u.ConsumableItems[one.PriceId], g)
		}
		if left == 0 {
			break
		}
		if left == 6 {
			if _, err := handler.HandleDraw(u, *entry, one.PhaseId, 10); err == nil || u.ConsumableItems[one.PriceId] != 124 {
				t.Fatal("a stale ten-draw should fail before charging")
			}
		}
		n := min(left, 10)
		draw, err := svc.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: one.PhaseId, ExecCount: n})
		if err != nil || len(draw.GachaResult) != int(n) {
			t.Fatalf("draw %d with %d left: %v, %v", n, left, draw, err)
		}
		left -= n
		g = draw.NextGacha
	}
	reset, err := svc.ResetBoxGacha(ctx, &pb.ResetBoxGachaRequest{GachaId: id})
	if err != nil || reset.Gacha.GetGachaModeBoxComposition().IsHideMultipleDrawButton ||
		reset.Gacha.GachaPricePhase[0].EachMaxExecCount != 100 || !reset.Gacha.GachaPricePhase[0].IsEnabled {
		t.Fatalf("after refill: %v, %v", reset, err)
	}
}

func TestChapterSummonBox(t *testing.T) {
	holder, users := harness(t)
	cat := holder.Get()
	var entry store.GachaCatalogEntry
	for _, e := range cat.GachaEntries {
		if e.GachaLabelType == model.GachaLabelChapter && len(e.BoxContents) > 0 {
			entry = e
			break
		}
	}
	if entry.GachaId == 0 {
		t.Fatal("no chapter summon with a box")
	}
	total, targets := int32(0), 0
	for _, c := range entry.BoxContents {
		total += c.Count
		if c.IsTarget {
			targets++
		}
	}
	if targets == 0 || total < 10 {
		t.Fatalf("box %+v", entry.BoxContents)
	}
	one := entry.PricePhases[0]
	u := &users.user
	u.ConsumableItems[one.PriceId] = total + 5
	now := int64(1_800_000_000_000)
	setClock(t, now)

	if err := cat.GachaHandler.HandleResetBox(u, entry); err == nil {
		t.Fatal("a full box was reset")
	}
	got := map[int32]int32{}
	for i := int32(0); i < total; i++ {
		res, err := cat.GachaHandler.HandleDraw(u, entry, one.PhaseId, 1)
		if err != nil {
			t.Fatalf("draw %d of %d: %v", i+1, total, err)
		}
		for _, it := range res.Items {
			got[it.PossessionId]++
		}
	}
	for _, c := range entry.BoxContents {
		if got[c.PossessionId] != c.Count {
			t.Fatalf("drew %d of material %d, box has %d", got[c.PossessionId], c.PossessionId, c.Count)
		}
	}
	if _, err := cat.GachaHandler.HandleDraw(u, entry, one.PhaseId, 1); err == nil {
		t.Fatal("drew from an empty box")
	}
	if u.ConsumableItems[one.PriceId] != 5 {
		t.Fatalf("tickets left %d, want 5 (a refused draw is free)", u.ConsumableItems[one.PriceId])
	}
	if !gacha.Box(u, entry, now).TargetsDrawn {
		t.Fatal("targets not drawn")
	}
	if err := cat.GachaHandler.HandleResetBox(u, entry); err != nil {
		t.Fatal(err)
	}
	if left := gacha.Box(u, entry, now).Left; left != total {
		t.Fatalf("after reset %d left, want %d", left, total)
	}
	// A new month refills the box.
	cat.GachaHandler.HandleDraw(u, entry, one.PhaseId, 1)
	if left := gacha.Box(u, entry, now+40*86400000).Left; left != total {
		t.Fatalf("next month %d left, want %d", left, total)
	}
}

// What was drawn from a box stays drawn in the save: the month the box was
// refilled is kept with it, or every draw would come from a full box.
func TestChapterSummonBoxIsSaved(t *testing.T) {
	holder, _ := harness(t)
	cat := holder.Get()
	var entry store.GachaCatalogEntry
	for _, e := range cat.GachaEntries {
		if e.GachaLabelType == model.GachaLabelChapter && len(e.BoxContents) > 0 {
			entry = e
			break
		}
	}
	if entry.GachaId == 0 {
		t.Fatal("no chapter summon with a box")
	}
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	users := sqlite.New(db, time.Now)
	uid, err := users.CreateUser("box", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	one := entry.PricePhases[0]
	if _, err := users.UpdateUser(uid, func(u *store.UserState) { u.ConsumableItems[one.PriceId] = 3 }); err != nil {
		t.Fatal(err)
	}
	for i := int32(1); i <= 3; i++ {
		var drawErr error
		if _, err := users.UpdateUser(uid, func(u *store.UserState) {
			_, drawErr = cat.GachaHandler.HandleDraw(u, entry, one.PhaseId, 1)
		}); err != nil || drawErr != nil {
			t.Fatal(err, drawErr)
		}
		saved, err := users.LoadUser(uid)
		if err != nil {
			t.Fatal(err)
		}
		if got := gacha.Box(&saved, entry, gametime.NowMillis()).Drawn; got != i {
			t.Fatalf("after %d draws the saved box has %d drawn", i, got)
		}
	}
}
