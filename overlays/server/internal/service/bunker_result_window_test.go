package service

import (
	"context"
	"slices"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

type rewardItem struct{ kind, id int32 }

// iconsOf counts a reply's rewards as the game's small window draws them.
func iconsOf(r *pb.FinishMainQuestResponse) int {
	icons := len(r.FirstClearReward) + len(r.ReplayFlowFirstClearReward) + len(r.MissionClearReward) + len(r.MissionClearCompleteReward) + len(r.UserStatusCampaignReward)
	seen := map[rewardItem]bool{}
	for _, d := range r.DropReward {
		if d.PossessionType == int32(model.PossessionTypeParts) || d.PossessionType == int32(model.PossessionTypePartsEnhanced) {
			icons++
		} else {
			seen[rewardItem{d.PossessionType, d.PossessionId}] = true
		}
	}
	return icons + len(seen)
}

// On the game data: the first clear of every quest that ends in the small
// "Rewards" window, all missions included, for a new player whose campaign
// adds materials. The window never gets more than its twelve icons, and what
// it lists is what the player received. Only quests 78, 81 and 528 leave
// materials out, never a rarer one than those they list.
func TestFieldRewardsFitTheirWindow(t *testing.T) {
	holder, users := harness(t)
	setClock(t, time.Date(2023, 6, 5, 12, 0, 0, 0, time.UTC).UnixMilli()) // Slab Fragments from a campaign as well
	quests := NewQuestServiceServer(users, users, holder)
	cat := holder.Get()
	ctx := context.Background()

	var field []int32
	for id, scenes := range cat.Quest.SceneIdsByQuestId {
		if slices.ContainsFunc(scenes, func(s int32) bool {
			return cat.Quest.SceneById[s].QuestResultType == int32(model.QuestResultTypeHalfResult)
		}) {
			field = append(field, id)
		}
	}
	slices.Sort(field)
	if len(field) != 112 {
		t.Fatalf("%d quests end in the field, want 112", len(field))
	}

	win := func(questId int32) (*pb.FinishMainQuestResponse, store.UserState) {
		t.Helper()
		if _, err := quests.StartMainQuest(ctx, &pb.StartMainQuestRequest{QuestId: questId, IsMainFlow: true, UserDeckNumber: 1}); err != nil {
			t.Fatal(err)
		}
		before := store.CloneUserState(users.user)
		reply, err := quests.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: questId, IsMainFlow: true})
		if err != nil {
			t.Fatal(err)
		}
		return reply, before
	}
	const campaignMaterial = 100004
	full, leftOut := map[int32]int{}, map[int32]int{}
	for _, questId := range field {
		times := 5
		if questId == 78 || questId == 81 || questId == 528 {
			times = 150
		}
		for range times {
			users.user = *store.SeedUserState(1, "test", 0, model.DefaultPlatform)
			users.user.Decks[store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}] = store.DeckState{DeckType: model.DeckTypeQuest, UserDeckNumber: 1, Power: 1_000_000_000} // clears every mission
			users.user.BeginnerCampaign = store.BeginnerCampaignState{BeginnerCampaignId: 1, CampaignRegisterDatetime: gametime.NowMillis() - time.Hour.Milliseconds()}
			reply, before := win(questId)
			icons := iconsOf(reply)
			if icons > 12 {
				t.Fatalf("quest %d: %d icons in a window of 12: %v", questId, icons, reply)
			}
			if icons == 12 {
				full[questId]++
			}

			shown := map[rewardItem]int32{}
			for _, list := range [][]*pb.QuestReward{reply.FirstClearReward, reply.MissionClearReward, reply.MissionClearCompleteReward, reply.DropReward} {
				for _, r := range list {
					shown[rewardItem{r.PossessionType, r.PossessionId}] += r.Count
				}
			}
			gems, listedGems := users.user.Gem.FreeGem-before.Gem.FreeGem, shown[rewardItem{int32(model.PossessionTypeFreeGem), 0}]
			if gems != listedGems {
				t.Fatalf("quest %d: received %d gems, the window lists %d", questId, gems, listedGems)
			}
			if gems != 180 && !cat.Quest.RentalQuestIds[questId] { // a lent party may miss a mission
				t.Fatalf("quest %d: %d gems, want 100 for the first clear and 80 for the missions", questId, gems)
			}
			if shown[rewardItem{int32(model.PossessionTypeMaterial), campaignMaterial}] == 0 {
				t.Fatalf("quest %d: the window does not list the new player's campaign material: %v", questId, reply)
			}
			rarestOut, commonestShown := int32(0), int32(model.RarityLegend)
			for id, now := range users.user.Materials {
				got, listed := now-before.Materials[id], shown[rewardItem{int32(model.PossessionTypeMaterial), id}]
				switch {
				case got == listed && listed > 0:
					commonestShown = min(commonestShown, cat.Material.All[id].RarityType)
				case got == listed:
				case listed == 0 && icons == 12 && (questId == 78 || questId == 81 || questId == 528):
					rarestOut = max(rarestOut, cat.Material.All[id].RarityType)
					leftOut[questId]++
				default:
					t.Fatalf("quest %d: received %d of material %d, the window (%d icons) lists %d", questId, got, id, icons, listed)
				}
			}
			if rarestOut > commonestShown {
				t.Fatalf("quest %d left out a material of rarity %d and lists one of %d: %v", questId, rarestOut, commonestShown, reply)
			}
		}
	}
	if full[31] == 0 || leftOut[78] == 0 || leftOut[81] == 0 {
		t.Errorf("windows of quest 31 that were full: %d; materials left out on quests 78 and 81: %d and %d; want some of each", full[31], leftOut[78], leftOut[81])
	}

	// Later clears show on the screen that scrolls: nothing is left out.
	win(81)
	most := 0
	for range 150 {
		reply, before := win(81)
		most = max(most, iconsOf(reply))
		if len(reply.FirstClearReward)+len(reply.MissionClearReward) != 0 {
			t.Fatalf("a second clear paid the first clear again: %v", reply)
		}
		for id, now := range users.user.Materials {
			var listed int32
			for _, d := range reply.DropReward {
				if d.PossessionType == int32(model.PossessionTypeMaterial) && d.PossessionId == id {
					listed += d.Count
				}
			}
			if got := now - before.Materials[id]; got != listed {
				t.Fatalf("second clear: received %d of material %d, listed %d", got, id, listed)
			}
		}
	}
	if most <= 12 {
		t.Errorf("quest 81 never dropped more than %d different items, too few to show that the scrolling screen lists them all", most)
	}
}
