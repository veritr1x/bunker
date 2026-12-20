package questflow

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A skip's character and costume EXP go to the deck sent with the skip, as
// its bonus drops do, not the deck last played on the quest (Lunar Tear 957739f).
func TestQuestSkipExpGoesToTheSkipDeck(t *testing.T) {
	const otherCostume = 21002
	h := testHandler()
	h.CostumeById[otherCostume] = masterdata.EntityMCostume{CostumeId: otherCostume, CharacterId: 1002, RarityType: 30}
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, Stamina: 1, CharacterExp: 10, CostumeExp: 20, IsUsableSkipTicket: true}
	h.MaxStaminaByLevel = map[int32]int32{1: 50}

	u := testUser()
	u.Status.Level = 1
	u.Status.StaminaMilliValue = 50000
	u.ConsumableItems[h.Config.ConsumableItemIdForQuestSkipTicket] = 5
	u.Costumes["c2"] = store.CostumeState{UserCostumeUuid: "c2", CostumeId: otherCostume}
	u.DeckCharacters["d2"] = store.DeckCharacterState{UserDeckCharacterUuid: "d2", UserCostumeUuid: "c2"}
	u.Decks[store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 2}] = store.DeckState{
		DeckType: model.DeckTypeQuest, UserDeckNumber: 2, UserDeckCharacterUuid01: "d2",
	}
	// Last played with deck 1.
	u.Quests[testQuest] = store.UserQuestState{QuestId: testQuest, QuestStateType: model.UserQuestStateTypeCleared, UserDeckNumber: 1}

	if _, err := h.HandleQuestSkip(u, testQuest, 0, 2, 2, 0); err != nil {
		t.Fatal(err)
	}
	if got := u.Costumes["c2"].Exp; got != 40 {
		t.Fatalf("skip deck costume EXP %d, want 2 × 20", got)
	}
	if got := u.Characters[1002].Exp; got != 20 {
		t.Fatalf("skip deck character EXP %d, want 2 × 10", got)
	}
	if u.Costumes["c1"].Exp != 0 || u.Characters[1001].Exp != 0 {
		t.Fatalf("last played deck got EXP: costume %d character %d", u.Costumes["c1"].Exp, u.Characters[1001].Exp)
	}
}
