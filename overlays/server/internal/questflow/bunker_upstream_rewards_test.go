package questflow

import (
	"testing"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

const (
	bonusItem = 1007 // a consumable the quest drops and the deck bonus adds to
	extraItem = 1009 // a consumable only the deck bonus pays
)

// bonusQuestHandler has testQuest drop 5 of bonusItem, and a quest bonus that
// gives testWeapon's deck +2 bonusItem and +1 extraItem.
func bonusQuestHandler() *QuestHandler {
	h := testHandler()
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, Stamina: 1, IsUsableSkipTicket: true, QuestBonusId: 9, QuestPickupRewardGroupId: 1}
	h.PickupRewardIdsByGroupId = map[int32][]int32{1: {500}}
	h.BattleDropRewardById = map[int32]masterdata.EntityMBattleDropReward{500: {BattleDropRewardId: 500, PossessionType: int32(model.PossessionTypeConsumableItem), PossessionId: bonusItem, Count: 5}}
	h.MaxStaminaByLevel = map[int32]int32{1: 50}
	h.RentalQuestIds = map[int32]bool{}
	h.QuestBonus = &masterdata.QuestBonusCatalog{
		BonusById:    map[int32]masterdata.EntityMQuestBonus{9: {QuestBonusId: 9, QuestBonusWeaponGroupId: 300}},
		WeaponGroups: map[int32][]masterdata.EntityMQuestBonusWeaponGroup{300: {{WeaponId: testWeapon, QuestBonusEffectGroupId: 1027}}},
		EffectGroups: map[int32][]masterdata.EntityMQuestBonusEffectGroup{1027: {{QuestBonusType: masterdata.QuestBonusTypeDropReward, QuestBonusEffectId: 26}}},
		DropRewardsByEffect: map[int32][]masterdata.EntityMQuestBonusDropReward{26: {
			{PossessionType: int32(model.PossessionTypeConsumableItem), PossessionId: bonusItem, AdditionalCount: 2},
			{PossessionType: int32(model.PossessionTypeConsumableItem), PossessionId: extraItem, AdditionalCount: 1},
		}},
	}
	return h
}

func bonusQuestUser(h *QuestHandler) *store.UserState {
	u := testUser()
	u.Status.Level = 1
	u.Status.StaminaMilliValue = 50000
	u.ConsumableItems[h.Config.ConsumableItemIdForQuestSkipTicket] = 5
	u.Quests[testQuest] = store.UserQuestState{QuestId: testQuest, QuestStateType: model.UserQuestStateTypeCleared, UserDeckNumber: 1}
	return u
}

func dropCounts(drops []RewardGrant) map[int32]int32 {
	out := map[int32]int32{}
	for _, d := range drops {
		out[d.PossessionId] += d.Count
	}
	return out
}

// The deck bonus is part of each skip's listed drops, inside the entry of the
// item it adds to, and paid once (Lunar Tear 957739f).
func TestDeckBonusDropsAreInTheSkipResult(t *testing.T) {
	h := bonusQuestHandler()
	u := bonusQuestUser(h)
	out, err := h.HandleQuestSkip(u, testQuest, 0, 2, 1, 0)
	if err != nil {
		t.Fatal(err)
	}
	var cells int
	for _, d := range out.DropRewards {
		if d.PossessionId == bonusItem {
			cells++
			if d.Count != 7 {
				t.Fatalf("a skip's %d cell holds %d, want 5 + 2", bonusItem, d.Count)
			}
		}
	}
	if cells != 2 {
		t.Fatalf("%d cells of %d for 2 skips: %+v", cells, bonusItem, out.DropRewards)
	}
	if got := dropCounts(out.DropRewards); got[extraItem] != 2 {
		t.Fatalf("listed %d of %d, want 2", got[extraItem], extraItem)
	}
	if u.ConsumableItems[bonusItem] != 14 || u.ConsumableItems[extraItem] != 2 {
		t.Fatalf("granted %d and %d, want 14 and 2", u.ConsumableItems[bonusItem], u.ConsumableItems[extraItem])
	}
}

// A won battle lists and pays the deck bonus the same way.
func TestDeckBonusDropsAreInTheFinishResult(t *testing.T) {
	h := bonusQuestHandler()
	u := bonusQuestUser(h)
	outcome := FinishOutcome{DropRewards: []RewardGrant{{PossessionType: model.PossessionTypeConsumableItem, PossessionId: bonusItem, Count: 5}}}
	h.applyQuestVictory(u, testQuest, campaign.QuestTarget{}, &outcome, 0, false)
	if len(outcome.DropRewards) != 2 || outcome.DropRewards[0].PossessionId != bonusItem || outcome.DropRewards[0].Count != 7 {
		t.Fatalf("result %+v, want %d ×7 then %d ×1", outcome.DropRewards, bonusItem, extraItem)
	}
	if u.ConsumableItems[bonusItem] != 7 || u.ConsumableItems[extraItem] != 1 {
		t.Fatalf("granted %d and %d, want 7 and 1", u.ConsumableItems[bonusItem], u.ConsumableItems[extraItem])
	}
}

// A quest fought with a rental deck earns no deck bonus (Lunar Tear 957739f).
func TestRentalDeckQuestHasNoDeckBonus(t *testing.T) {
	h := bonusQuestHandler()
	h.RentalQuestIds[testQuest] = true
	u := bonusQuestUser(h)
	deck := u.Decks[store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}]
	if got := h.questBonusDrops(u, h.QuestById[testQuest], deck, 0); len(got) != 0 {
		t.Fatalf("rental quest bonus %+v", got)
	}
	out, err := h.HandleQuestSkip(u, testQuest, 0, 1, 1, 0)
	if err != nil {
		t.Fatal(err)
	}
	if got := dropCounts(out.DropRewards); got[bonusItem] != 5 || got[extraItem] != 0 {
		t.Fatalf("rental quest skip lists %v", got)
	}
	if u.ConsumableItems[bonusItem] != 5 || u.ConsumableItems[extraItem] != 0 {
		t.Fatalf("rental quest skip granted %d and %d", u.ConsumableItems[bonusItem], u.ConsumableItems[extraItem])
	}
}

// An important item that targets Subjugation (as Daily Reward+ does: +100%
// of every item, quest type 4) leaves the battle's drops alone and raises the
// daily reward instead; one that targets another quest type still raises
// that quest's drops (Lunar Tear 7198d11).
func TestSubjugationItemsRaiseTheDailyRewardNotBattleDrops(t *testing.T) {
	h := bonusQuestHandler()
	h.QuestBonus = nil
	h.ImportantItemEffects = &masterdata.ImportantItemEffectCatalog{
		DropCounts: []masterdata.ImportantItemDropCount{{ImportantItemId: 200020, GroupingId: 20, EndDatetime: 1000, CountPermil: 1000, QuestGroupId: 1}},
		DropRates:  []masterdata.ImportantItemDropRate{{ImportantItemId: 200099, GroupingId: 99, EndDatetime: 1000, RatePermil: 1000, QuestGroupId: 1}},
		QuestGroups: map[int32][]masterdata.EntityMImportantItemEffectTargetQuestGroup{1: {
			{ImportantItemEffectTargetQuestGroupType: masterdata.ImportantItemTargetQuestType, TargetValue: int32(campaign.QuestTypeBigHunt)},
			{ImportantItemEffectTargetQuestGroupType: masterdata.ImportantItemTargetQuestType, TargetValue: int32(campaign.QuestTypeExtraQuest)},
		}},
	}
	u := bonusQuestUser(h)
	quest := h.QuestById[testQuest]
	bigHunt, extra := h.targetForBigHunt(testQuest), h.targetForExtra(testQuest)
	never := func(int64) int64 { return 999 }

	if got := h.scaleBigHuntReward(u, model.PossessionTypeConsumableItem, bonusItem, 5, 0, never); got != 5 {
		t.Fatalf("daily reward without the items %d", got)
	}
	u.ImportantItems[200020] = 1
	if got := h.scaleBigHuntReward(u, model.PossessionTypeConsumableItem, bonusItem, 5, 0, never); got != 10 {
		t.Fatalf("daily reward with the count item %d, want 10", got)
	}
	u.ImportantItems[200099] = 1
	if got := h.scaleBigHuntReward(u, model.PossessionTypeConsumableItem, bonusItem, 5, 0, never); got != 20 {
		t.Fatalf("daily reward with both items %d, want 20", got)
	}
	if got := h.scaleBigHuntReward(u, model.PossessionTypeConsumableItem, bonusItem, 5, 2000, never); got != 5 {
		t.Fatalf("daily reward after the items' term %d", got)
	}

	if got := dropCounts(h.computeDropRewards(u, quest, bigHunt, 0)); got[bonusItem] != 5 {
		t.Fatalf("Subjugation battle drops %d, want 5", got[bonusItem])
	}
	if got := dropCounts(h.computeDropRewards(u, quest, extra, 0)); got[bonusItem] != 20 {
		t.Fatalf("extra quest drops %d, want 20", got[bonusItem])
	}
}
