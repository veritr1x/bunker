package questflow

import "lunar-tear/server/internal/store"

// A replay-flow reward group pays once, as it did in the game:
// IUserQuestReplayFlowRewardGroup records when. Several quests share a group
// (a scene's difficulties), so a save from before this was recorded counts a
// group as paid when any of its quests is already cleared.

// replayFlowRewardDue reports whether clearing this replay-flow quest pays its
// group's reward. Call it before the clear is counted.
func (h *QuestHandler) replayFlowRewardDue(user *store.UserState, group int32) bool {
	if group <= 0 || user.Ext.ReplayFlowRewards[group] != 0 {
		return false
	}
	for id, quest := range h.QuestById {
		if quest.QuestReplayFlowRewardGroupId != group {
			continue
		}
		if cleared := user.Quests[id]; cleared.ClearCount > 0 {
			markReplayFlowReward(user, group, max(cleared.LastClearDatetime, 1))
			return false
		}
	}
	return true
}

// markReplayFlowReward records that a group's reward was paid.
func markReplayFlowReward(user *store.UserState, group int32, at int64) {
	if group <= 0 || user.Ext.ReplayFlowRewards[group] != 0 {
		return
	}
	if user.Ext.ReplayFlowRewards == nil {
		user.Ext.ReplayFlowRewards = map[int32]int64{}
	}
	user.Ext.ReplayFlowRewards[group] = at
}
