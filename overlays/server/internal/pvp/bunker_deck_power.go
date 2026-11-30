package pvp

import (
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// unreportedPower is the force a deck holds until the game reports its real
// one (store.ApplyDeckReplacement). The game reports an Arena deck's force
// rarely, and computer players are shown at the measured deck's force, so a
// player whose defense deck was never reported saw every opponent at 100.
const unreportedPower = 100

// knownPower is a deck's force as far as the game has reported it: the deck's
// own, else the strongest reported Arena deck's, else the highest force the
// game reported for any kind of deck, else 0 (unknown).
func knownPower(u *store.UserState, deck store.DeckState) int32 {
	if deck.Power > unreportedPower {
		return deck.Power
	}
	var best int32
	for key, d := range u.Decks {
		if key.DeckType == model.DeckTypePvp && d.Power > unreportedPower {
			best = max(best, d.Power)
		}
	}
	if best > 0 {
		return best
	}
	for _, note := range u.DeckTypeNotes {
		if note.MaxDeckPower > unreportedPower {
			best = max(best, note.MaxDeckPower)
		}
	}
	return best
}
