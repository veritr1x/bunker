package userdata

import (
	"maps"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

func TestMissionDeltaMatchesFullProjection(t *testing.T) {
	previous := hiddenStoryRequirements
	t.Cleanup(func() { hiddenStoryRequirements = previous })
	hiddenStoryRequirements = func() masterdata.HiddenStoryRequirements {
		return masterdata.HiddenStoryRequirements{MissionIds: []int32{10, 11, 12}}
	}
	before := store.UserState{UserId: 1, GameStartDatetime: 100, Missions: map[int32]store.UserMissionState{
		1: {MissionId: 1, ProgressValue: 2}, 2: {MissionId: 2}, 3: {MissionId: 3},
		10: {MissionId: 10, ProgressValue: 4}, 11: {MissionId: 11, MissionProgressStatusType: 3},
	}}
	for _, tc := range []struct {
		name   string
		change func(*store.UserState)
	}{
		{"unchanged", func(*store.UserState) {}},
		{"insert update delete", func(u *store.UserState) {
			delete(u.Missions, 1)
			u.Missions[2] = store.UserMissionState{MissionId: 2, ProgressValue: 3}
			u.Missions[4] = store.UserMissionState{MissionId: 4, LatestVersion: 1<<53 + 3}
		}},
		{"synthetic clears", func(u *store.UserState) {
			delete(u.Missions, 10)
			delete(u.Missions, 11)
			u.Missions[12] = store.UserMissionState{MissionId: 12, MissionProgressStatusType: 3, ClearDatetime: 250}
		}},
		{"new start time", func(u *store.UserState) { u.GameStartDatetime++ }},
		{"different user", func(u *store.UserState) { u.UserId++ }},
		{"different stored key", func(u *store.UserState) { u.Missions[2] = store.UserMissionState{MissionId: 4} }},
		{"empty save", func(u *store.UserState) { u.Missions = nil }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			after := before
			after.Missions = maps.Clone(before.Missions)
			tc.change(&after)
			// Exercise the reverse direction as well, including deletes of
			// imported mission IDs and transitions back to synthetic records.
			for _, pair := range [][2]*store.UserState{{&before, &after}, {&after, &before}} {
				old, current := pair[0], pair[1]
				beforeRows := parseJSONRecords(projectTable("IUserMission", *old))
				afterRows := parseJSONRecords(projectTable("IUserMission", *current))
				keys := keyFieldsForTable("IUserMission")
				got := ComputeDelta(old, current, []string{"IUserMission"})["IUserMission"]
				if got.UpdateRecordsJson != ComputeUpdateRecords(beforeRows, afterRows, keys) ||
					got.DeleteKeysJson != ComputeDeleteKeys(beforeRows, afterRows, keys) {
					t.Fatalf("mission delta differs from full projection: %+v", got)
				}
			}
		})
	}
}
