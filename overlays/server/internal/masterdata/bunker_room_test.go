package masterdata

import (
	"lunar-tear/server/internal/store"
	"testing"
)

func TestRoomDropSharedClock(t *testing.T) {
	const hour int64 = 3600000
	const now int64 = 1800000000000
	fruit := PortalCageFruit{MaxStock: 3, IntervalMinutes: 480}
	u := store.UserState{RegisterDatetime: now - hour}
	if fruit.Stock(u, now) != 0 || RoomDropStart(u) != u.RegisterDatetime {
		t.Fatal("new player starts with a full map pile")
	}
	CollectRoomDrop(&u, now-9*hour)
	u.PortalCageStatus.DropItemStartDatetime = now - 48*hour
	if fruit.Stock(u, now) != 1 {
		t.Fatal("ignored recent ornament collection")
	}
	u.PortalCageStatus.DropItemStartDatetime = now - hour
	if fruit.Stock(u, now) != 0 {
		t.Fatal("ignored recent room collection")
	}
	CollectRoomDrop(&u, now)
	if u.Gimmick.OrnamentProgress[RoomDropKey].BaseDatetime != now || fruit.Stock(u, now+8*hour-1) != 0 || fruit.Stock(u, now+8*hour) != 1 || fruit.Stock(u, now+24*hour) != 3 {
		t.Fatal("room refill mismatch")
	}
}
