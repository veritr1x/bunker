package userdata

import (
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/store"
)

// roomDropsTurned says whether progress in the story brought out the lost
// items in Mama's Room, or put them away: their row then changes though the
// save's own record of the room did not (masterdata.PortalCageFruit.RoomStatus).
func roomDropsTurned(before, after *store.UserState) bool {
	fruit := masterRefs().portalCageFruit
	if fruit == nil || before.MainQuest == after.MainQuest {
		return false
	}
	now := gametime.NowMillis()

	return fruit.RoomDropsOut(before.MainQuest, now) != fruit.RoomDropsOut(after.MainQuest, now)
}
