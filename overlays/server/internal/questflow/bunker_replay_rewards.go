package questflow

import "lunar-tear/server/internal/store"

// Bunker: a save from before replay-flow rewards were recorded counts a group
// as paid when any of its quests (a scene's difficulties) is already cleared,
// as it was paid then. The record goes in upstream's
// QuestReplayFlowRewardGroups, dated at that clear.

// replayFlowPaidEarlier records and reports such a group. Call it before the
// clear is counted.
func (h *QuestHandler) replayFlowPaidEarlier(user *store.UserState, group int32) bool {
	if group <= 0 {
		return false
	}
	if _, done := user.QuestReplayFlowRewardGroups[group]; done {
		return true
	}
	for id, quest := range h.QuestById {
		if quest.QuestReplayFlowRewardGroupId != group {
			continue
		}
		if cleared := user.Quests[id]; cleared.ClearCount > 0 {
			at := max(cleared.LastClearDatetime, 1)
			user.QuestReplayFlowRewardGroups[group] = store.QuestReplayFlowRewardGroup{ReceiveDatetime: at, LatestVersion: at}
			return true
		}
	}
	return false
}
