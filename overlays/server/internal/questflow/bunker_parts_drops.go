package questflow

import (
	"math/rand"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Memoir drops follow upstream Lunar Tear (a2fc5a1, questflow/partsdrop.go):
// a quest's memoir drop row keeps its rank (PartsInitialLotteryId) and each
// memoir it drops is one piece of the row's run (masterdata.buildPartsRuns),
// the consecutive rows of its series, rarity and rank. On a memories dungeon's
// floors 8-10 an SS-rare piece mostly drops as its S-rare one instead.
//
// Bunker's own memoir drops (chapter memoirs, listed drops) have no drop row:
// each draws its rank as often as the drop rows of its rarity carry it
// (rollUnlistedDropPartsId). Every other memoir in a clear's drops (an earlier
// event run's own, a campaign's bonus) is granted as the row it names.

// SS-rare parts counted on each dungeon floor in a community sample of 51 runs per floor.
const dungeonSampleRuns = 51

var dungeonSSRarePartsByFloor = map[int32]int32{
	8:  3,
	9:  8,
	10: 19,
}

// partsRandIntn is rand.Intn; replaced in tests.
var partsRandIntn = rand.Intn

func (h *QuestHandler) rollDropPartsId(questId, dropRewardId int32, ssRareRows int) int32 {
	run := h.PartsRunByDropRewardId[dropRewardId]
	if len(run) == 0 {
		return h.BattleDropRewardById[dropRewardId].PossessionId
	}
	partsId := run[partsRandIntn(len(run))]

	if model.RarityType(h.PartsById[partsId].RarityType) != model.RaritySSRare {
		return partsId
	}

	measured, ok := dungeonSSRarePartsByFloor[h.DungeonFloorByQuestId[questId]]
	if !ok || partsRandIntn(dungeonSampleRuns*ssRareRows) < int(measured) {
		return partsId
	}
	if lower := h.PartsIdAtRarity(partsId, model.RaritySRare); lower != 0 {
		return lower
	}
	return partsId
}

func (h *QuestHandler) countSSRarePartsRows(dropRewardIds []int32) int {
	count := 0
	for _, id := range dropRewardIds {
		if run := h.PartsRunByDropRewardId[id]; len(run) > 0 && model.RarityType(h.PartsById[run[0]].RarityType) == model.RaritySSRare {
			count++
		}
	}

	return count
}

// rollUnlistedDropPartsId is a memoir drop with no drop row: partsId's group
// and rarity at a rank drawn as the drop rows of that rarity carry them.
func (h *QuestHandler) rollUnlistedDropPartsId(partsId int32) int32 {
	weights := h.DropInitialLotteryByRarity[h.PartsById[partsId].RarityType]
	var total int32
	for _, w := range weights {
		total += w.Weight
	}
	if total <= 0 {
		return partsId
	}
	roll := int32(partsRandIntn(int(total)))
	for _, w := range weights {
		if roll -= w.Weight; roll < 0 {
			if id := h.PartsIdAtLottery(partsId, w.InitialLotteryId); id != 0 {
				return id
			}
			break
		}
	}
	return partsId
}

// pickupPartsRows maps each memoir a quest's pickup drop rows name to its row,
// nil when an earlier event run's own drops replace them (pickupDrops).
func (h *QuestHandler) pickupPartsRows(questDef masterdata.EntityMQuest, target campaign.QuestTarget) (rows map[int32]int32, dropIds []int32) {
	if target.QuestType == campaign.QuestTypeEventQuest {
		if run := h.eventRun(target.ChapterId); run != nil {
			if _, ok := run.Drops[store.OriginalQuest(questDef.QuestId)]; ok {
				return nil, nil
			}
		}
	}
	if questDef.QuestPickupRewardGroupId == 0 {
		return nil, nil
	}
	dropIds = h.PickupRewardIdsByGroupId[questDef.QuestPickupRewardGroupId]
	for _, id := range dropIds {
		bdr, ok := h.BattleDropRewardById[id]
		if !ok || model.PossessionType(bdr.PossessionType) != model.PossessionTypeParts {
			continue
		}
		if rows == nil {
			rows = map[int32]int32{}
		}
		if _, seen := rows[bdr.PossessionId]; !seen {
			rows[bdr.PossessionId] = id
		}
	}
	return rows, dropIds
}

// rollPartsDrops replaces each memoir a quest's drop row or Bunker's own
// drops (unlisted) give with the pieces it rolls, one grant per memoir, so
// each is rolled and auto-sold on its own. Other drops pass through.
func (h *QuestHandler) rollPartsDrops(questDef masterdata.EntityMQuest, target campaign.QuestTarget, drops []RewardGrant, unlisted map[int32]bool) []RewardGrant {
	if h.QuestCatalog == nil || h.PartsCatalog == nil {
		return drops
	}
	rows, dropIds := h.pickupPartsRows(questDef, target)
	if len(rows) == 0 && len(unlisted) == 0 {
		return drops
	}
	ssRareRows := h.countSSRarePartsRows(dropIds)
	out := make([]RewardGrant, 0, len(drops))
	for _, d := range drops {
		if d.PossessionType != model.PossessionTypeParts {
			out = append(out, d)
			continue
		}
		dropId, fromRow := rows[d.PossessionId]
		if !fromRow && !unlisted[d.PossessionId] {
			out = append(out, d)
			continue
		}
		for range max(d.Count, 1) { // as grantDropRewards counts it
			id := d.PossessionId
			if fromRow {
				id = h.rollDropPartsId(questDef.QuestId, dropId, ssRareRows)
			} else {
				id = h.rollUnlistedDropPartsId(id)
			}
			out = append(out, RewardGrant{PossessionType: model.PossessionTypeParts, PossessionId: id, Count: 1})
		}
	}
	return out
}

// partsIds is the memoirs the drop lists name.
func partsIds(lists ...[]RewardGrant) map[int32]bool {
	out := map[int32]bool{}
	for _, drops := range lists {
		for _, d := range drops {
			if d.PossessionType == model.PossessionTypeParts {
				out[d.PossessionId] = true
			}
		}
	}
	return out
}
