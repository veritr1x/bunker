package store

import (
	"log"
	"sort"
)

// A memoir's rank is its sub-status count + 1 (CalculatorMemory.GetMemoryRank),
// and the game opens a memoir's menu (Enhance, Show Story) only when it has a
// sub-status (MemoryThumbnailSetup.CanShowDialogData); with none, a long press
// shows a small preview. So a new memoir gets the sub-status count its rank
// (PartsInitialLotteryId) rolls (partslottery.RollInitialSubStatusCount), at
// least one: rank 2 rolls none.
func memoirInitialSubStatusCount(rolled int32) int32 {
	return max(rolled, 1)
}

// RepairMemoirSubStatuses gives memoirs made with no sub-status (before
// memoirInitialSubStatusCount) one. Returns how many it repaired; run at game start.
func (g *PossessionGranter) RepairMemoirSubStatuses(user *UserState, nowMillis int64) int {
	has := make(map[string]bool, len(user.PartsStatusSubs))
	for k := range user.PartsStatusSubs {
		has[k.UserPartsUuid] = true
	}
	uuids := make([]string, 0, len(user.Parts))
	for uuid := range user.Parts {
		if !has[uuid] {
			uuids = append(uuids, uuid)
		}
	}
	sort.Strings(uuids)
	repaired := 0
	for _, uuid := range uuids {
		ref, ok := g.PartsById[user.Parts[uuid].PartsId]
		if !ok {
			continue
		}
		subs := rollSubStatuses(ref.PartsStatusSubLotteryGroupId, 1, nil)
		if len(subs) == 0 {
			continue
		}
		user.PartsStatusSubs[PartsStatusSubKey{UserPartsUuid: uuid, StatusIndex: 1}] = NewPartsStatusSub(uuid, 1, subs[0], nowMillis)
		repaired++
	}
	if repaired > 0 {
		log.Printf("[GrantParts] user %d: %d memoirs without a sub-status given one", user.UserId, repaired)
	}
	return repaired
}
