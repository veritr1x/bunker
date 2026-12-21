package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

const dailyRewardPlus = 200020 // "Daily Reward+"

// In the game data the one important item that targets Subjugation is Daily
// Reward+: +100% of every item (DROP_COUNT, no item group), quest type 4.
func TestDailyRewardPlusInTheGameData(t *testing.T) {
	holder, _ := harness(t)
	ie := holder.Get().QuestHandler.ImportantItemEffects
	var found []int32
	for _, e := range ie.DropCounts {
		for _, r := range ie.QuestGroups[e.QuestGroupId] {
			if r.ImportantItemEffectTargetQuestGroupType == masterdata.ImportantItemTargetQuestType && r.TargetValue == 4 {
				found = append(found, e.ImportantItemId)
				if e.CountPermil != 1000 || e.ItemGroupId != 0 {
					t.Fatalf("item %d: %+v", e.ImportantItemId, e)
				}
			}
		}
	}
	for _, e := range ie.DropRates {
		for _, r := range ie.QuestGroups[e.QuestGroupId] {
			if r.ImportantItemEffectTargetQuestGroupType == masterdata.ImportantItemTargetQuestType && r.TargetValue == 4 {
				found = append(found, e.ImportantItemId)
			}
		}
	}
	if len(found) != 1 || found[0] != dailyRewardPlus {
		t.Fatalf("items targeting Subjugation %v, want [%d]", found, dailyRewardPlus)
	}
}

func bigHuntSkipRewards(t *testing.T, ownDailyRewardPlus bool) (map[[2]int32]int32, map[int32]int32, map[int32]int32) {
	t.Helper()
	holder, users, bq, _ := bigHuntSetup(t)
	cat := holder.Get().BigHunt
	if ownDailyRewardPlus {
		users.user.ImportantItems[dailyRewardPlus] = 1
	}
	users.user.BigHuntScheduleMaxScores[store.BigHuntScheduleScoreKey{BigHuntScheduleId: cat.ScheduleAt(gametime.NowMillis()), BigHuntBossId: bq.BigHuntBossId}] = store.BigHuntScheduleMaxScore{MaxScore: 1_000_000_000_000}
	before := store.CloneUserState(users.user)
	resp, err := NewBigHuntServiceServer(users, users, holder).SkipBigHuntQuest(context.Background(), &pb.SkipBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, SkipCount: 1})
	if err != nil {
		t.Fatal(err)
	}
	if len(resp.ScoreReward) == 0 {
		t.Fatal("the skip paid nothing")
	}
	shown := map[[2]int32]int32{}
	for _, r := range resp.ScoreReward {
		shown[[2]int32{r.PossessionType, r.PossessionId}] += r.Count
	}
	return shown, before.ConsumableItems, users.user.ConsumableItems
}

// Daily Reward+ doubles the daily Subjugation reward a skip pays, in the
// response and in what is granted (Lunar Tear 7198d11).
func TestDailyRewardPlusDoublesTheSubjugationSkipReward(t *testing.T) {
	plain, _, _ := bigHuntSkipRewards(t, false)
	doubled, before, after := bigHuntSkipRewards(t, true)
	if len(plain) != len(doubled) {
		t.Fatalf("rewards %v, with Daily Reward+ %v", plain, doubled)
	}
	for k, n := range plain {
		if doubled[k] != 2*n {
			t.Fatalf("item %v: %d with Daily Reward+, want %d", k, doubled[k], 2*n)
		}
		if k[0] == 6 { // consumable items
			if got := after[k[1]] - before[k[1]]; got != 2*n {
				t.Fatalf("item %v granted %d, want %d", k, got, 2*n)
			}
		}
	}
}

// The day's first finished battle pays the doubled daily reward too.
func TestDailyRewardPlusDoublesTheSubjugationBattleReward(t *testing.T) {
	counts := func(own bool) map[[2]int32]int32 {
		holder, users, bq, questId := bigHuntSetup(t)
		if own {
			users.user.ImportantItems[dailyRewardPlus] = 1
		}
		resp := bigHuntRun(t, NewBigHuntServiceServer(users, users, holder), bq, questId, users, 1_000_000_000_000, false)
		out := map[[2]int32]int32{}
		for _, r := range resp.ScoreReward {
			out[[2]int32{r.PossessionType, r.PossessionId}] += r.Count
		}
		return out
	}
	plain, doubled := counts(false), counts(true)
	if len(plain) == 0 || len(plain) != len(doubled) {
		t.Fatalf("rewards %v, with Daily Reward+ %v", plain, doubled)
	}
	for k, n := range plain {
		if doubled[k] != 2*n {
			t.Fatalf("item %v: %d with Daily Reward+, want %d", k, doubled[k], 2*n)
		}
	}
}

// The game data has quests fought with a rental deck that carry a quest
// bonus, so the rental check (Lunar Tear 957739f) withholds real bonuses.
func TestRentalQuestsInTheGameData(t *testing.T) {
	holder, _ := harness(t)
	h := holder.Get().QuestHandler
	if len(h.RentalQuestIds) == 0 {
		t.Fatal("no rental-deck quests")
	}
	withBonus := 0
	for id := range h.RentalQuestIds {
		if h.QuestById[id].QuestBonusId != 0 {
			withBonus++
		}
	}
	if withBonus == 0 {
		t.Fatal("no rental-deck quest has a quest bonus")
	}
	t.Logf("%d rental-deck quests, %d of them with a quest bonus", len(h.RentalQuestIds), withBonus)
}

// Story choices are recorded strictly (Lunar Tear e8552be): only the row of
// the flow type the game names, the first time of each choice kept, and an
// unknown choice refused with nothing changed. Scene 1113 lists choices 1 and
// 2 (effects 1 and 2, grouping 1) for the main flow and both replay flows.
func TestSceneChoiceIsRecordedStrictly(t *testing.T) {
	holder, users := harness(t)
	srv := NewQuestServiceServer(users, users, holder)
	ctx := context.Background()
	choose := func(scene, flow, choice int32) error {
		_, err := srv.SetQuestSceneChoice(ctx, &pb.SetQuestSceneChoiceRequest{QuestSceneId: scene, QuestFlowType: flow, ChoiceNumber: choice})
		return err
	}

	setClock(t, 1_700_000_100_000)
	if err := choose(1113, 1, 1); err != nil {
		t.Fatal(err)
	}
	first := users.user.QuestSceneChoiceHistories[1].ChoiceDatetime
	if c := users.user.QuestSceneChoices[1]; c.QuestSceneChoiceEffectId != 1 || first == 0 {
		t.Fatalf("choice %+v, history %v", c, users.user.QuestSceneChoiceHistories)
	}

	// The same choice again, in a replay: the grouping is updated, the first time kept.
	setClock(t, 1_700_000_900_000)
	if err := choose(1113, 3, 1); err != nil {
		t.Fatal(err)
	}
	if got := users.user.QuestSceneChoiceHistories[1].ChoiceDatetime; got != first {
		t.Fatalf("history of choice 1 moved from %d to %d", first, got)
	}
	if err := choose(1113, 4, 2); err != nil {
		t.Fatal(err)
	}
	if c := users.user.QuestSceneChoices[1]; c.QuestSceneChoiceEffectId != 2 {
		t.Fatalf("grouping 1 holds %+v after choice 2", c)
	}
	if len(users.user.QuestSceneChoiceHistories) != 2 {
		t.Fatalf("history %v", users.user.QuestSceneChoiceHistories)
	}

	before := store.CloneUserState(users.user)
	for _, c := range []struct {
		name                string
		scene, flow, choice int32
	}{
		{"a choice the scene does not have", 1113, 1, 3},
		{"a scene without choices", 1, 1, 1},
		{"a flow type the scene does not list (no fallback)", 1113, 2, 1},
		{"no flow type", 1113, 0, 1},
	} {
		if err := choose(c.scene, c.flow, c.choice); err == nil {
			t.Fatalf("%s: accepted", c.name)
		}
	}
	if !before.Ext.Equal(users.user.Ext) {
		t.Fatal("a refused choice changed the save")
	}
}
