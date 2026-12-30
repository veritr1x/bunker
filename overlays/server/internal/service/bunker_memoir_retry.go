package service

import "lunar-tear/server/internal/store"

// If the game timed out after the sale committed, its retry names memoirs
// that have already gone. Send their deletion keys and the current gold
// balance again. Only the private response baseline changes here, after
// the sale and missions have been saved. A memoir has substats 1 through 4.
func includeRetriedMemoirs(before, after *store.UserState, requested []string, goldID int32) {
	for _, id := range requested {
		if _, ok := before.Parts[id]; ok || id == "" {
			continue
		}
		if _, ok := after.Parts[id]; ok {
			continue
		}
		before.Parts[id] = store.PartsState{UserPartsUuid: id}
		for i := int32(1); i <= 4; i++ {
			k := store.PartsStatusSubKey{UserPartsUuid: id, StatusIndex: i}
			if _, ok := after.PartsStatusSubs[k]; !ok {
				before.PartsStatusSubs[k] = store.PartsStatusSubState{UserPartsUuid: id, StatusIndex: i}
			}
		}
		delete(before.ConsumableItems, goldID)
	}
}
