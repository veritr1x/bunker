package service

import (
	"maps"
	"testing"

	"lunar-tear/server/internal/store"
)

func TestMemoirSecondaryGrowth(t *testing.T) {
	catalog := loadMaster(t).Get().Parts
	def := catalog.PartsById[425]
	pool := catalog.SubStatusPool[def.PartsStatusSubLotteryGroupId]
	for _, tc := range []struct {
		name                         string
		level, slots, changed, added int32
	}{
		{"ordinary level", 2, 4, 0, 0},
		{"first milestone", 3, 1, 1, 0},
		{"unlock another ability", 6, 1, 0, 1},
		{"all slots occupied", 9, 4, 1, 0},
		{"last level", 15, 4, 1, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			const uuid = "memoir"
			const stamp = 12345
			user := newMemUsers().user
			for i := int32(1); i <= tc.slots; i++ {
				stat := catalog.PartsStatusMainById[pool[i-1]]
				key := store.PartsStatusSubKey{UserPartsUuid: uuid, StatusIndex: i}
				user.PartsStatusSubs[key] = store.PartsStatusSubState{
					UserPartsUuid: uuid, StatusIndex: i, Level: 1,
					PartsStatusSubLotteryId: 999, StatusKindType: stat.StatusKindType,
					StatusCalculationType: stat.StatusCalculationType, StatusChangeValue: 1234,
				}
			}
			before := maps.Clone(user.PartsStatusSubs)
			grantPartsSubStatuses(catalog, &user, uuid, store.PartsState{PartsId: 425, Level: tc.level}, def, stamp)
			var changed, added int32
			for key, sub := range user.PartsStatusSubs {
				if old, ok := before[key]; !ok {
					added++
					if sub.StatusIndex != tc.slots+1 || sub.StatusChangeValue <= 0 || sub.Level != tc.level || sub.LatestVersion != stamp {
						t.Fatalf("invalid new slot %+v", sub)
					}
				} else if sub != old {
					changed++
					want := old
					want.Level, want.LatestVersion = tc.level, stamp
					want.StatusChangeValue = sub.StatusChangeValue
					if sub != want || sub.StatusChangeValue <= old.StatusChangeValue {
						t.Fatalf("invalid upgrade from %+v to %+v", old, sub)
					}
				}
			}
			if added != tc.added || changed != tc.changed || len(user.PartsStatusSubs) != len(before)+int(tc.added) {
				t.Fatalf("changed %d slots and added %d", changed, added)
			}
		})
	}
}
