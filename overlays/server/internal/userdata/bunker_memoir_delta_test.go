package userdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestMemoirDeltaMatchesFullProjection(t *testing.T) {
	before := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	put := func(u *store.UserState, id string, level int32) {
		u.Parts[id] = store.PartsState{UserPartsUuid: id, PartsId: 15, Level: level, AcquisitionDatetime: 1770000000000}
		for i := int32(1); i <= 4; i++ {
			u.PartsStatusSubs[store.PartsStatusSubKey{UserPartsUuid: id, StatusIndex: i}] = store.PartsStatusSubState{UserPartsUuid: id, StatusIndex: i, Level: level, StatusKindType: i, StatusCalculationType: 1}
		}
	}
	for _, id := range []string{"keep", "sell", "enhance"} {
		put(before, id, 1)
	}
	after := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	put(after, "keep", 1)
	put(after, "new", 1)
	put(after, "enhance", 2)
	for _, table := range []string{"IUserParts", "IUserPartsStatusSub"} {
		check := func(label string) {
			t.Helper()
			keys := keyFieldsForTable(table)
			old, current := parseJSONRecords(projectTable(table, *before)), parseJSONRecords(projectTable(table, *after))
			got := ComputeDelta(before, after, []string{table})[table]
			if got.UpdateRecordsJson != ComputeUpdateRecords(old, current, keys) || got.DeleteKeysJson != ComputeDeleteKeys(old, current, keys) {
				t.Fatalf("%s: %s delta differs from full projection: %v", label, table, got)
			}
		}
		check("mixed")
		after.UserId = 2
		check("different player")
		after.UserId = 1
		after.Parts["imported"] = before.Parts["keep"]
		sub := store.PartsStatusSubKey{UserPartsUuid: "keep", StatusIndex: 2}
		imported := store.PartsStatusSubKey{UserPartsUuid: "imported", StatusIndex: 2}
		after.PartsStatusSubs[imported] = before.PartsStatusSubs[sub]
		check("imported map keys")
		delete(after.Parts, "imported")
		delete(after.PartsStatusSubs, imported)
		check("repeat")
	}
}
