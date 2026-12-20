package questflow

import (
	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Important items that target Subjugation (quest type 4: "Daily Reward+",
// 200020, +100% count of every item) raise its daily score reward, not the
// battle's own drops (Lunar Tear 7198d11): computeDropRewards leaves the owned
// items out of a Subjugation battle, and ScaleBigHuntReward applies them to
// each item of the daily reward. Campaigns never applied to that reward.

// ownedItemsBoostDrops reports whether the player's important items raise the
// battle drops of quest t.
func ownedItemsBoostDrops(t campaign.QuestTarget) bool {
	return t.QuestType != campaign.QuestTypeBigHunt
}

// ScaleBigHuntReward is count of one daily Subjugation reward item raised by
// the important items the player owns that target Subjugation, the fraction
// paid as a chance of one more, as bunker scales quest drops.
func (h *QuestHandler) ScaleBigHuntReward(user *store.UserState, possessionType model.PossessionType, possessionId, count int32, nowMillis int64) int32 {
	return h.scaleBigHuntReward(user, possessionType, possessionId, count, nowMillis, randInt64n)
}

func (h *QuestHandler) scaleBigHuntReward(user *store.UserState, possessionType model.PossessionType, possessionId, count int32, nowMillis int64, roll func(int64) int64) int32 {
	if count <= 0 {
		return count
	}
	target := campaign.QuestTarget{QuestType: campaign.QuestTypeBigHunt}
	drops := []RewardGrant{{PossessionType: possessionType, PossessionId: possessionId, Count: count}}
	drops = boostCounts(drops, h.dropBoostFor(user, target, nowMillis), roll)
	drops = h.applyImportantItemDropCounts(user, drops, target, nowMillis, roll)
	return drops[0].Count
}
