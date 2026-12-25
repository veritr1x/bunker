package questflow

import (
	"sync"

	"lunar-tear/server/internal/deckpower"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
)

// The game reports a deck's force (RefreshDeckPower) from the Loadout
// screens only. A Restricted Deck filled on a quest's Confirm screen is saved
// without it, so its stored force is the placeholder or an older party's.
// Force Bonus and the force missions therefore measure the party themselves.

var (
	forceCatalogsMu sync.Mutex
	forceCatalogs   = map[*masterdata.QuestCatalog]pvp.OpponentCatalogs{}
)

// MeasureForce gives the handler the game data a party's force is worked out
// from. Called once per loaded game data; a reload builds a new handler.
func (h *QuestHandler) MeasureForce(cat pvp.OpponentCatalogs) {
	forceCatalogsMu.Lock()
	defer forceCatalogsMu.Unlock()
	forceCatalogs = map[*masterdata.QuestCatalog]pvp.OpponentCatalogs{h.QuestCatalog: cat}
}

// deckForce is the force of a deck as it stands now. Without the game data
// to work it out (tests, the Story Jump preview) it is the stored force.
func (h *QuestHandler) deckForce(user *store.UserState, deck store.DeckState) int32 {
	forceCatalogsMu.Lock()
	cat, ok := forceCatalogs[h.QuestCatalog]
	forceCatalogsMu.Unlock()
	if !ok || cat.DeckPower == nil {
		return deck.Power
	}
	key := store.DeckKey{DeckType: deck.DeckType, UserDeckNumber: deck.UserDeckNumber}
	if total := deckpower.Calculate(pvp.OpponentDeck(*user, key, cat), cat.DeckPower).Total; total > 0 {
		return total
	}
	return deck.Power
}
