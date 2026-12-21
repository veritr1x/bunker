package service

import (
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Bunker: a player without an Arena deck gets one on the first Arena visit, a
// copy of quest deck 1, and it becomes the defence deck. The game's opponent
// screen hangs when there is no Arena deck to select (Bunker 2.7.0 did the same).
func (s *PvpServiceServer) ensureArenaDeck(userId int64) error {
	_, err := s.users.UpdateUser(userId, func(u *store.UserState) {
		ensureArenaDeck(u, gametime.NowMillis())
	})
	return err
}

func ensureArenaDeck(u *store.UserState, now int64) {
	for k, d := range u.Decks {
		if k.DeckType == model.DeckTypePvp && d.UserDeckCharacterUuid01 != "" {
			return
		}
	}
	slots := store.ReadDeckSlots(u, model.DeckTypeQuest, 1)
	if slots == nil {
		return
	}
	store.ApplyDeckReplacement(u, model.DeckTypePvp, 1, slots, now)
	from, to := store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: 1}
	deck := u.Decks[to]
	deck.Name, deck.Power = u.Decks[from].Name, u.Decks[from].Power
	u.Decks[to] = deck
	if u.PvpDefenseDeck.UserDeckNumber == 0 {
		u.PvpDefenseDeck = store.PvpDefenseDeckState{UserDeckNumber: 1, LatestVersion: now}
	}
}
