package store

import (
	"slices"
	"testing"

	"lunar-tear/server/internal/model"
)

func TestPlacementKeepsSavedCharacterForce(t *testing.T) {
	user := SeedUserState(1, "placement", 0, model.DefaultPlatform)
	key := DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 2}
	first := DeckCharacterInput{UserCostumeUuid: "costume-a", MainUserWeaponUuid: "main-a",
		SubWeaponUuids: []string{"sub-a"}, PartsUuids: []string{"memoir-a"}, UserCompanionUuid: "companion-a",
		UserThoughtUuid: "thought-a", DressupCostumeId: 11}
	last := DeckCharacterInput{UserCostumeUuid: "costume-b", MainUserWeaponUuid: "main-b"}
	apply := func(slots []DeckCharacterInput, now int64) {
		ApplyDeckReplacement(user, key.DeckType, key.UserDeckNumber, slots, now)
	}
	apply([]DeckCharacterInput{first, {}, last}, 1)
	deck := user.Decks[key]
	// Saved with a gap, kept without one (bunker_deck_gaps.go).
	a, b := deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02
	if deck.UserDeckCharacterUuid03 != "" {
		t.Fatalf("the gap was kept: %+v", deck)
	}
	for id, power := range map[string]int32{a: 130430, b: 141826} {
		character := user.DeckCharacters[id]
		character.Power = power
		user.DeckCharacters[id] = character
	}
	deck.Power = 272256
	user.Decks[key] = deck
	for _, now := range []int64{2, 3} {
		apply([]DeckCharacterInput{last, first}, now)
		d := user.Decks[key]
		if d.UserDeckCharacterUuid01 != b || d.UserDeckCharacterUuid02 != a || d.UserDeckCharacterUuid03 != "" ||
			d.Power != deck.Power || d.LatestVersion != now || user.DeckCharacters[a].Power != 130430 ||
			user.DeckCharacters[b].Power != 141826 || !slices.Equal(user.DeckParts[a], first.PartsUuids) ||
			!slices.Equal(user.DeckSubWeapons[a], first.SubWeaponUuids) {
			t.Fatalf("saved placement lost character force or equipment: %+v", d)
		}
	}
	first.PartsUuids = []string{"replacement"}
	apply([]DeckCharacterInput{first}, 4)
	changed := user.Decks[key]
	id := changed.UserDeckCharacterUuid01
	if id == "" || changed.UserDeckCharacterUuid02 != "" || user.DeckCharacters[id].Power != 0 ||
		!slices.Equal(user.DeckParts[id], first.PartsUuids) {
		t.Fatalf("edited equipment or removed slot was lost: %+v", changed)
	}
}
