package questflow

import (
	"log"
	"slices"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// resultWindowIcons is what the small "Rewards" window holds that opens in the
// field after a Dark Scarecrow: three columns of four icons. The game makes
// one icon for each reward, and neither scrolls nor shrinks them, so a
// thirteenth lands on the gold line and the next ones below the window. Every
// other win gets the full result screen, which scrolls.
const resultWindowIcons = 12

// OpensResultWindow reports whether the game shows the win just recorded for a
// quest in that window: the quest has a half result, and this was its first
// clear or a story replay.
func (h *QuestHandler) OpensResultWindow(user *store.UserState, questId int32, isReplay bool) bool {
	if !isReplay && user.Quests[questId].ClearCount > 1 {
		return false
	}
	return slices.ContainsFunc(h.SceneIdsByQuestId[questId], func(id int32) bool {
		return model.QuestResultType(h.SceneById[id].QuestResultType) == model.QuestResultTypeHalfResult
	})
}

// FitResultWindow is a win's rewards as that window should list them. The
// rewards are paid already, and o's own lists are not changed. Up to twelve
// icons stay as they are. With more, gems paid several times share one icon
// with their total: first the missions' own, then the complete bonus with
// them, then both with the first clear's. If that is not enough, the commonest
// materials are left out: quests 78 and 81 can drop fifteen different items.
func FitResultWindow(o FinishOutcome, materials map[int32]masterdata.EntityMMaterial) FinishOutcome {
	if windowIcons(o) > resultWindowIcons {
		var total []RewardGrant
		for _, r := range o.MissionClearRewards {
			total = addToDrop(total, r.PossessionType, r.PossessionId, r.Count)
		}
		o.MissionClearRewards = total
	}
	if windowIcons(o) > resultWindowIcons {
		o.MissionClearRewards, o.MissionClearCompleteRewards = moveSame(o.MissionClearRewards, o.MissionClearCompleteRewards)
	}
	if windowIcons(o) > resultWindowIcons {
		o.FirstClearRewards, o.MissionClearRewards = moveSame(o.FirstClearRewards, o.MissionClearRewards)
	}
	for windowIcons(o) > resultWindowIcons {
		at := commonestMaterial(o.DropRewards, materials)
		if at < 0 {
			break
		}
		out := o.DropRewards[at]
		o.DropRewards = slices.DeleteFunc(slices.Clone(o.DropRewards), func(d RewardGrant) bool {
			return d.PossessionType == out.PossessionType && d.PossessionId == out.PossessionId
		})
		log.Printf("[ResultWindow] material %d was paid but is not shown: the window holds %d rewards", out.PossessionId, resultWindowIcons)
	}
	return o
}

// windowIcons counts the icons the game makes of a win's rewards: one for each
// entry, except that drops of the same item share one. Memoirs never do.
func windowIcons(o FinishOutcome) int {
	icons := len(o.FirstClearRewards) + len(o.ReplayFlowFirstClearRewards) + len(o.MissionClearRewards) + len(o.MissionClearCompleteRewards)
	for i, d := range o.DropRewards {
		if d.PossessionType == model.PossessionTypeParts || d.PossessionType == model.PossessionTypePartsEnhanced || rewardAt(o.DropRewards, d) == i {
			icons++
		}
	}
	return icons
}

// rewardAt is where list first has r's item, or -1.
func rewardAt(list []RewardGrant, r RewardGrant) int {
	return slices.IndexFunc(list, func(e RewardGrant) bool {
		return e.PossessionType == r.PossessionType && e.PossessionId == r.PossessionId
	})
}

// moveSame adds the rewards of from that to has as well to to's entry, and
// returns to and what is left of from.
func moveSame(to, from []RewardGrant) (_, left []RewardGrant) {
	to = slices.Clone(to)
	for _, r := range from {
		if at := rewardAt(to, r); at >= 0 {
			to[at].Count += r.Count
		} else {
			left = append(left, r)
		}
	}
	return to, left
}

// commonestMaterial is where drops first has the material of the lowest
// rarity, or -1 without materials. Of several it takes the last: the drops the
// quest's own screen shows come before Bunker's extra ones.
func commonestMaterial(drops []RewardGrant, materials map[int32]masterdata.EntityMMaterial) int {
	at := -1
	for i, d := range drops {
		if d.PossessionType != model.PossessionTypeMaterial || rewardAt(drops, d) != i {
			continue
		}
		if at < 0 || materials[d.PossessionId].RarityType <= materials[drops[at].PossessionId].RarityType {
			at = i
		}
	}
	return at
}
