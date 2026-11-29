package store

import (
	"slices"
	"sync/atomic"

	"lunar-tear/server/internal/model"
)

// Bunker: with the Original calendar, each earlier run of a rerun event plays
// its own copies of its quests (android_calendar.run_quest_copies), quest +
// (100 + n) * 10,000,000, so the game shows that run's drops. The live game's
// reruns replayed the same quests, and a clear carried over ("Quest clear
// status from previous runs will be carried over"): a quest and its copies
// share their progress. LinkQuests keeps them alike whenever a save is read or
// changed: each clear count, the daily count, the last and fastest clear, the
// first-clear reward and the quest missions; a quest in play keeps its own
// state, deck and start time.

const (
	questCopyStep = 10_000_000
	questCopyBase = 100 * questCopyStep // scene ids reach 999,012,001; quest copies start above
)

// OriginalQuest is the quest a copy was made from (the quest itself otherwise).
func OriginalQuest(id int32) int32 {
	if IsQuestCopy(id) {
		return id % questCopyStep
	}
	return id
}

// IsQuestCopy tells an earlier run's copy of a quest.
func IsQuestCopy(id int32) bool { return id >= questCopyBase }

var questCopies atomic.Pointer[map[int32][]int32] // original -> original and its copies in the game data

// SetQuestCopies records the copies among the game data's quests (runtime.Holder, on each load).
func SetQuestCopies(questIds []int32) {
	families := map[int32][]int32{}
	for _, id := range questIds {
		if IsQuestCopy(id) {
			original := OriginalQuest(id)
			if families[original] == nil {
				families[original] = []int32{original}
			}
			families[original] = append(families[original], id)
		}
	}
	questCopies.Store(&families)
}

// QuestFamily is a quest with its copies (the quest alone when it has none).
func QuestFamily(id int32) []int32 {
	original := OriginalQuest(id)
	if p := questCopies.Load(); p != nil {
		if members, ok := (*p)[original]; ok {
			return slices.Clone(members)
		}
	}
	return []int32{id}
}

// LinkQuests gives a quest and its copies the same progress.
func LinkQuests(u *UserState) {
	p := questCopies.Load()
	if p == nil || len(*p) == 0 || u.Quests == nil {
		return
	}
	for _, members := range *p {
		linkQuestStates(u, members)
	}
	linkQuestMissions(u, *p)
}

func linkQuestStates(u *UserState, members []int32) {
	var shared UserQuestState
	present, cleared, challenged := false, false, false
	for _, id := range members {
		q, ok := u.Quests[id]
		if !ok {
			continue
		}
		present = true
		shared.ClearCount = max(shared.ClearCount, q.ClearCount)
		shared.DailyClearCount = max(shared.DailyClearCount, q.DailyClearCount)
		shared.LastClearDatetime = max(shared.LastClearDatetime, q.LastClearDatetime)
		if q.ShortestClearFrames > 0 && (shared.ShortestClearFrames == 0 || q.ShortestClearFrames < shared.ShortestClearFrames) {
			shared.ShortestClearFrames = q.ShortestClearFrames
		}
		shared.IsRewardGranted = shared.IsRewardGranted || q.IsRewardGranted
		cleared = cleared || q.QuestStateType == model.UserQuestStateTypeCleared || q.ClearCount > 0
		challenged = challenged || q.QuestStateType == model.UserQuestStateTypeChallenged
	}
	if !present || (!cleared && !challenged) {
		return // nothing to carry over: a quest only started stays the one it is
	}
	for _, id := range members {
		q, ok := u.Quests[id]
		if !ok {
			q = UserQuestState{QuestId: id}
		}
		next := q
		next.ClearCount, next.DailyClearCount, next.LastClearDatetime = shared.ClearCount, shared.DailyClearCount, shared.LastClearDatetime
		next.ShortestClearFrames, next.IsRewardGranted = shared.ShortestClearFrames, shared.IsRewardGranted
		if q.QuestStateType != model.UserQuestStateTypeActive {
			if cleared {
				next.QuestStateType = model.UserQuestStateTypeCleared
			} else {
				next.QuestStateType = model.UserQuestStateTypeChallenged
			}
		}
		if !ok || next != q {
			u.Quests[id] = next
		}
	}
}

// Fold each saved mission into its registered rerun family once, then
// share the result with each played member of that family.
func linkQuestMissions(u *UserState, families map[int32][]int32) {
	shared := make(map[QuestMissionKey]UserQuestMissionState)
	for k, m := range u.QuestMissions {
		original := OriginalQuest(k.QuestId)
		members := families[original]
		if len(members) == 0 || (k.QuestId != original && !slices.Contains(members, k.QuestId)) {
			continue
		}
		familyKey := QuestMissionKey{QuestId: original, QuestMissionId: k.QuestMissionId}
		s := shared[familyKey]
		s.ProgressValue = max(s.ProgressValue, m.ProgressValue)
		s.IsClear = s.IsClear || m.IsClear
		s.LatestClearDatetime = max(s.LatestClearDatetime, m.LatestClearDatetime)
		shared[familyKey] = s
	}
	for key, s := range shared {
		mission := key.QuestMissionId
		for _, id := range families[key.QuestId] {
			if _, played := u.Quests[id]; !played {
				continue
			}
			k := QuestMissionKey{QuestId: id, QuestMissionId: mission}
			m, ok := u.QuestMissions[k]
			next := m
			next.QuestId, next.QuestMissionId = id, mission
			next.ProgressValue, next.IsClear, next.LatestClearDatetime = s.ProgressValue, s.IsClear, s.LatestClearDatetime
			if !ok || next != m {
				u.QuestMissions[k] = next
			}
		}
	}
}
