package userdata

import "lunar-tear/server/internal/store"

// A sale of a few memoirs can otherwise serialize and reparse tens of
// thousands of unchanged substats. Trim both sides before using the regular
// projectors, preserving their ordering, fields and wire format.
func memoirDeltaInputs(table string, before, after store.UserState) (string, string) {
	if table == "IUserParts" {
		before.Parts, after.Parts = memoirChanges(before.Parts, after.Parts, func(row store.PartsState) string { return row.UserPartsUuid })
	} else {
		before.PartsStatusSubs, after.PartsStatusSubs = memoirChanges(before.PartsStatusSubs, after.PartsStatusSubs, func(row store.PartsStatusSubState) store.PartsStatusSubKey {
			return store.PartsStatusSubKey{UserPartsUuid: row.UserPartsUuid, StatusIndex: row.StatusIndex}
		})
	}
	return projectTable(table, before), projectTable(table, after)
}

// Imported saves can have map keys that differ from a record's wire key.
// In that case only the full projection can match the client correctly.
func memoirChanges[K, V comparable](before, after map[K]V, key func(V) K) (map[K]V, map[K]V) {
	old, current := make(map[K]V), make(map[K]V)
	for k, v := range before {
		if key(v) != k {
			return before, after
		}
		if next, ok := after[k]; !ok || v != next {
			old[k] = v
		}
	}
	for k, v := range after {
		if key(v) != k {
			return before, after
		}
		if prev, ok := before[k]; !ok || v != prev {
			current[k] = v
		}
	}
	return old, current
}
