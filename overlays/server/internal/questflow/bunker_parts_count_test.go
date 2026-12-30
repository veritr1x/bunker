package questflow

import (
	"strconv"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A memoir drop grants its Count: a drop-rate campaign rounds a Count of 1 up
// to 2, and the reward popup shows 2.
func TestPartsDropGrantsItsCount(t *testing.T) {
	h := &QuestHandler{Granter: &store.PossessionGranter{}}
	u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	h.grantDropRewards(u, []RewardGrant{
		{PossessionType: model.PossessionTypeParts, PossessionId: 999001, Count: 2},
		{PossessionType: model.PossessionTypeParts, PossessionId: 999002, Count: 0},
	}, nil, nil, 1)
	byId := map[int32]int{}
	for _, p := range u.Parts {
		byId[p.PartsId]++
	}
	if byId[999001] != 2 || byId[999002] != 1 {
		t.Fatalf("parts granted %v, want 2 of 999001 and 1 of 999002", byId)
	}
}

// A batch can cross the limit. Only unsold drops consume a slot. A player
// already over the limit keeps the memoirs (and rolls) they have.
func TestMemoirDropsAtLimit(t *testing.T) {
	for _, typ := range []model.PossessionType{model.PossessionTypeParts, model.PossessionTypePartsEnhanced} {
		g := &store.PossessionGranter{
			Limits: store.PossessionLimits{Parts: 999},
			PartsById: map[int32]store.PartsRef{
				15: {PartsGroupId: 1, RarityType: 30, PartsInitialLotteryId: 5, PartsStatusMainLotteryGroupId: 31, PartsStatusSubLotteryGroupId: 3},
			},
			GoldConsumableItemId:     1,
			PartsSellPriceL1ByRarity: map[int32]int32{30: 3000},
		}
		h := &QuestHandler{Granter: g}
		u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
		for i := 0; i < 998; i++ {
			key := strconv.Itoa(i)
			u.Parts[key] = store.PartsState{UserPartsUuid: key, PartsId: 15, IsProtected: true}
		}
		drop := RewardGrant{PossessionType: typ, PossessionId: 15, Count: 2}
		got := h.grantDropRewards(u, []RewardGrant{drop}, nil, nil, 1000)
		if len(got) != 1 || got[0] != drop || len(u.Parts) != 999 || len(u.PartsStatusSubs) != 4 || len(u.Gifts.NotReceived) != 1 {
			t.Fatalf("type %d crossing limit: receipts %+v, held %d, subs %d, gifts %d", typ, got, len(u.Parts), len(u.PartsStatusSubs), len(u.Gifts.NotReceived))
		}
		gold := u.ConsumableItems[1]
		got = h.grantDropRewards(u, []RewardGrant{drop}, map[int32]bool{30: true}, map[int32]bool{4: true}, 1001)
		if len(got) != 1 || !got[0].IsAutoSale || got[0].Count != 2 || u.ConsumableItems[1]-gold != 6000 || len(u.Gifts.NotReceived) != 1 {
			t.Fatalf("auto-sale while full: %+v, gold +%d, gifts %d", got, u.ConsumableItems[1]-gold, len(u.Gifts.NotReceived))
		}
		u.Parts["old"] = store.PartsState{UserPartsUuid: "old", PartsId: 15, IsProtected: true}
		h.grantFirstClearReward(u, typ, 15, 1, 1002)
		h.grantDropRewards(u, []RewardGrant{{PossessionType: typ, PossessionId: 999001, Count: 1}}, nil, nil, 1003)
		if len(u.Parts) != 1000 || !u.Parts["old"].IsProtected || len(u.PartsStatusSubs) != 4 || len(u.Gifts.NotReceived) != 3 || u.Notifications.GiftNotReceiveCount != 3 {
			t.Fatalf("over limit: held %d, subs %d, gifts %d, badge %d", len(u.Parts), len(u.PartsStatusSubs), len(u.Gifts.NotReceived), u.Notifications.GiftNotReceiveCount)
		}
		for i, want := range []int32{15, 15, 999001} {
			gift := u.Gifts.NotReceived[i].GiftCommon
			if gift.PossessionType != int32(typ) || gift.PossessionId != want || gift.Count != 1 || gift.DescriptionGiftTextId != store.GiftTextOverflow {
				t.Fatalf("gift %d: %+v", i, gift)
			}
		}
	}
}
