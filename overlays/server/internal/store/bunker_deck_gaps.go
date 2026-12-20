package store

// The battle screen lays a party out by how many characters it has and reads
// them by slot, so a deck with an empty slot before a filled one (characters
// in slots 1 and 3) shows a blank panel with 999999 HP that cannot be
// selected. Decks are therefore kept with their characters in the leading
// slots, in the order they were placed.

// closeDeckGaps moves the filled slots of a deck being saved to the front.
func closeDeckGaps(slots []DeckCharacterInput) []DeckCharacterInput {
	out := make([]DeckCharacterInput, 0, len(slots))
	for _, slot := range slots {
		if slot.UserCostumeUuid != "" {
			out = append(out, slot)
		}
	}
	if len(out) == len(slots) {
		return slots
	}
	return append(out, make([]DeckCharacterInput, len(slots)-len(out))...)
}

// CloseAllDeckGaps does the same for the decks a save already holds (a save
// from before decks were kept this way, an imported account).
func CloseAllDeckGaps(user *UserState) {
	for key, deck := range user.Decks {
		var filled [3]string
		n := 0
		for _, id := range [3]string{deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02, deck.UserDeckCharacterUuid03} {
			if id != "" {
				filled[n] = id
				n++
			}
		}
		if filled == [3]string{deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02, deck.UserDeckCharacterUuid03} {
			continue
		}
		deck.UserDeckCharacterUuid01, deck.UserDeckCharacterUuid02, deck.UserDeckCharacterUuid03 = filled[0], filled[1], filled[2]
		user.Decks[key] = deck
	}
}

// RepairOnSignIn brings a save in line with how this version keeps it, before
// the game reads it: element tickets in one stack, decks without gaps.
func RepairOnSignIn(user *UserState) {
	MergeAllTickets(user)
	CloseAllDeckGaps(user)
}
