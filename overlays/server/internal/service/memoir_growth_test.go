package service

import (
	"maps"
	"testing"

	"lunar-tear/server/internal/store"
)

// Enhancing a memoir (upstream Lunar Tear 7fc9176): levels 3, 6, 9 and 12 open
// the next slot with a stat it lacks; a milestone whose slot is filled, and
// level 15, raise one sub-status.
func TestMemoirSecondaryGrowth(t *testing.T) {
	def := loadMaster(t).Get().Parts.PartsById[425]
	stats := [][2]int32{{2, 1}, {7, 1}, {6, 1}, {2, 2}} // attack, vitality, HP flat; attack %
	for _, tc := range []struct {
		name                         string
		level, slots, changed, added int32
	}{
		{"ordinary level", 2, 4, 0, 0},
		{"level 13", 13, 4, 0, 0},
		{"first milestone filled", 3, 1, 1, 0},
		{"unlock another ability", 6, 1, 0, 1},
		{"unlock the last slot", 12, 3, 0, 1},
		{"all slots occupied", 9, 4, 1, 0},
		{"last level", 15, 4, 1, 0},
		{"last level, one slot", 15, 1, 1, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			const uuid = "memoir"
			const stamp = 12345
			user := newMemUsers().user
			for i := int32(1); i <= tc.slots; i++ {
				key := store.PartsStatusSubKey{UserPartsUuid: uuid, StatusIndex: i}
				user.PartsStatusSubs[key] = store.PartsStatusSubState{
					UserPartsUuid: uuid, StatusIndex: i, Level: 1,
					PartsStatusSubLotteryId: 999, StatusKindType: stats[i-1][0],
					StatusCalculationType: stats[i-1][1], StatusChangeValue: 1234,
				}
			}
			before := maps.Clone(user.PartsStatusSubs)
			grantPartsSubStatus(&user, uuid, tc.level, def, stamp)
			var changed, added int32
			for key, sub := range user.PartsStatusSubs {
				if old, ok := before[key]; !ok {
					added++
					if sub.StatusIndex != tc.slots+1 || sub.StatusChangeValue <= 0 || sub.Level != 1 || sub.LatestVersion != stamp {
						t.Fatalf("invalid new slot %+v", sub)
					}
					for i := int32(0); i < tc.slots; i++ {
						if stats[i] == [2]int32{sub.StatusKindType, sub.StatusCalculationType} {
							t.Fatalf("new slot repeats stat %v", stats[i])
						}
					}
				} else if sub != old {
					changed++
					want := old
					want.Level, want.LatestVersion = old.Level+1, stamp
					want.StatusChangeValue = sub.StatusChangeValue
					if sub != want || sub.StatusChangeValue <= old.StatusChangeValue {
						t.Fatalf("invalid raise from %+v to %+v", old, sub)
					}
				}
			}
			if added != tc.added || changed != tc.changed || len(user.PartsStatusSubs) != len(before)+int(tc.added) {
				t.Fatalf("changed %d slots and added %d", changed, added)
			}
		})
	}
}
