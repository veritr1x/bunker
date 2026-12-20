package store

import (
	"testing"

	"lunar-tear/server/internal/model"
)

func TestElementTicketsShareOneStack(t *testing.T) {
	for id, want := range map[int32]int32{1204: 1204, 1205: 1205, 1209: 1209, 1210: 1205, 1212: 1207, 1217: 1207, 1222: 1207, 1224: 1209, 1225: 1225, 1002: 1002} {
		if got := TicketStack(id); got != want {
			t.Errorf("ticket %d is kept as %d, want %d", id, got, want)
		}
	}
	u := SeedUserState(1, "tickets", 0, model.DefaultPlatform)
	// The report: three Wind tickets in one stack and three more stacks of one.
	u.ConsumableItems[1207] = 3
	u.ConsumableItems[1212], u.ConsumableItems[1217], u.ConsumableItems[1222] = 1, 1, 1
	u.ConsumableItems[1210] = 2 // Fire, second issue only
	u.ConsumableItems[1204] = 4 // Argo's ticket, not an element ticket
	MergeAllTickets(u)
	if u.ConsumableItems[1207] != 6 || u.ConsumableItems[1205] != 2 || u.ConsumableItems[1204] != 4 {
		t.Fatalf("merged: Wind %d, Fire %d, Argo %d; want 6, 2 and 4", u.ConsumableItems[1207], u.ConsumableItems[1205], u.ConsumableItems[1204])
	}
	for _, id := range []int32{1210, 1212, 1217, 1222} {
		if _, left := u.ConsumableItems[id]; left {
			t.Errorf("stack %d is still there", id)
		}
	}
	GrantPossession(u, model.PossessionTypeConsumableItem, 1222, 2)
	GrantPossession(u, model.PossessionTypeConsumableItem, 1002, 1)
	if _, apart := u.ConsumableItems[1222]; apart || u.ConsumableItems[1207] != 8 || u.ConsumableItems[1002] != 1 {
		t.Fatalf("granted: Wind %d, Premium %d, separate stack %v; want 8, 1 and none", u.ConsumableItems[1207], u.ConsumableItems[1002], apart)
	}
}
