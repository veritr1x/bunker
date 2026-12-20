package questflow

import (
	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/store"
)

// joinBeginnerOnClear starts the beginner campaign the moment a new player
// clears its unlock quest, not at their next game start (Lunar Tear 6444aa0).
// campaign.JoinBeginner does nothing once the player has joined, or when the
// unlock quest is not cleared yet.
func joinBeginnerOnClear(user *store.UserState, nowMillis int64) {
	campaign.JoinBeginner(user, nowMillis)
}
