package store

import (
	"testing"

	"lunar-tear/server/internal/model"
)

func TestDecksKeepNoGaps(t *testing.T) {
	user := &UserState{}
	user.EnsureMaps()
	key := DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}

	// Saved with the middle slot empty: the third character moves up.
	ApplyDeckReplacement(user, model.DeckTypeQuest, 1, []DeckCharacterInput{
		{UserCostumeUuid: "a"}, {}, {UserCostumeUuid: "c"},
	}, 1)
	deck := user.Decks[key]
	if deck.UserDeckCharacterUuid01 == "" || deck.UserDeckCharacterUuid02 == "" || deck.UserDeckCharacterUuid03 != "" {
		t.Fatalf("saved deck = %q %q %q, want the first two slots filled", deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02, deck.UserDeckCharacterUuid03)
	}
	if got := user.DeckCharacters[deck.UserDeckCharacterUuid02].UserCostumeUuid; got != "c" {
		t.Fatalf("second slot holds %q, want c", got)
	}

	// A save that already holds a gap is closed, order kept.
	deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02, deck.UserDeckCharacterUuid03 = "", "x", "y"
	user.Decks[key] = deck
	full := DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 2}
	user.Decks[full] = DeckState{UserDeckCharacterUuid01: "p", UserDeckCharacterUuid02: "q", UserDeckCharacterUuid03: "r"}
	RepairOnSignIn(user)
	deck = user.Decks[key]
	if deck.UserDeckCharacterUuid01 != "x" || deck.UserDeckCharacterUuid02 != "y" || deck.UserDeckCharacterUuid03 != "" {
		t.Fatalf("repaired deck = %q %q %q, want x y and an empty third", deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02, deck.UserDeckCharacterUuid03)
	}
	if got := user.Decks[full]; got.UserDeckCharacterUuid01 != "p" || got.UserDeckCharacterUuid02 != "q" || got.UserDeckCharacterUuid03 != "r" {
		t.Fatalf("a full deck changed: %+v", got)
	}
}
