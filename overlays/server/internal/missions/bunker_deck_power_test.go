package missions

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestMaxDeckPowerFromSavedParties(t *testing.T) {
	cat := &Catalog{ById: map[int32]*Mission{}}
	for id, target := range map[int32]int32{3708: 50000, 3709: 75000} {
		m := &Mission{EntityMMission: missionDefinition(id, ruleCondition{28, id}, target), Rule: Rule{Kind: "max_deck_power"}}
		cat.ById[id] = m
		cat.Missions = append(cat.Missions, m)
	}
	u := store.UserState{UserId: 1}
	u.EnsureMaps()
	track := func(now int64) {
		before := store.CloneUserState(u)
		cat.Track(&before, &u, "", nil, now)
	}

	// An imported save can have decks without the corresponding type notes.
	quest := store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}
	arena := store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: 2}
	u.Decks[quest] = store.DeckState{Power: 30000}
	u.Decks[arena] = store.DeckState{Power: 55000}
	track(1000)
	if got := u.Missions[3708]; got.MissionProgressStatusType != StatusClear || got.ProgressValue != 50000 {
		t.Errorf("mission below the best saved force: %+v", got)
	}
	if got := u.Missions[3709]; got.MissionProgressStatusType != StatusInProgress || got.ProgressValue != 55000 {
		t.Errorf("mission above the best saved force: %+v", got)
	}

	// Removing the party must not lose credit, even with an older note.
	delete(u.Decks, arena)
	u.DeckTypeNotes[model.DeckTypeQuest] = store.DeckTypeNoteState{MaxDeckPower: 40000}
	track(2000)
	if got := u.Missions[3709].ProgressValue; got != 55000 {
		t.Errorf("progress after replacing the party = %d, want 55000", got)
	}

	u.DeckTypeNotes[model.DeckTypeQuest] = store.DeckTypeNoteState{MaxDeckPower: 80000}
	track(3000)
	if got := u.Missions[3709]; got.MissionProgressStatusType != StatusClear || got.ProgressValue != 75000 {
		t.Errorf("higher historical force ignored: %+v", got)
	}
	if got := u.Missions[3708].ClearDatetime; got != 1000 {
		t.Errorf("first clear time changed to %d", got)
	}
}
