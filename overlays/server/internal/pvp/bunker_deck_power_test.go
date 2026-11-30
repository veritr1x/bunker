package pvp

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

// arenaUser has Arena decks 1..3, each with one costume, with the given saved
// forces (100 is what a deck holds until the game reports its force).
func arenaUser(powers ...int32) *store.UserState {
	u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	u.Costumes["c"] = store.CostumeState{UserCostumeUuid: "c", CostumeId: 1, Level: 50}
	for i, power := range powers {
		id := string(rune('a' + i))
		u.DeckCharacters[id] = store.DeckCharacterState{UserDeckCharacterUuid: id, UserCostumeUuid: "c"}
		key := store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: int32(i + 1)}
		u.Decks[key] = store.DeckState{DeckType: key.DeckType, UserDeckNumber: key.UserDeckNumber, UserDeckCharacterUuid01: id, Power: power}
	}
	return u
}

// A deck whose force the game never reported holds a placeholder of 100, and
// computer players are shown at the measured deck's force: they must not be
// shown at 100.
func TestProfilePowerIgnoresTheUnreportedPlaceholder(t *testing.T) {
	c := &Catalog{cats: &runtime.Catalogs{}}
	power := func(u *store.UserState, deck int32) int32 {
		return c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: deck}).Power
	}

	u := arenaUser(250000, 100, 300000)
	if got := power(u, 1); got != 250000 {
		t.Fatalf("a deck with a reported force: %d", got)
	}
	if got := power(u, 2); got != 300000 {
		t.Fatalf("an unreported deck takes the strongest reported Arena deck: %d", got)
	}

	// No Arena deck reported: the highest force the game reported for any deck type.
	u = arenaUser(100, 100)
	u.DeckTypeNotes[model.DeckTypeQuest] = store.DeckTypeNoteState{DeckType: model.DeckTypeQuest, MaxDeckPower: 422783}
	u.DeckTypeNotes[model.DeckTypePvp] = store.DeckTypeNoteState{DeckType: model.DeckTypePvp, MaxDeckPower: 100}
	if got := power(u, 2); got != 422783 {
		t.Fatalf("no reported Arena deck: %d", got)
	}
	if got := DeckPower(c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: 2}), 1); got != 422783 {
		t.Fatalf("shown force: %d", got)
	}

	// Nothing reported at all: unknown, which DeckPower shows as its default.
	u = arenaUser(100)
	u.DeckTypeNotes = map[model.DeckType]store.DeckTypeNoteState{model.DeckTypeQuest: {DeckType: model.DeckTypeQuest, MaxDeckPower: 100}}
	if got := power(u, 1); got != 0 {
		t.Fatalf("nothing reported: %d", got)
	}
	if got := DeckPower(c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: 1}), 1); got != 3000 {
		t.Fatalf("shown force with nothing reported: %d", got)
	}
}
