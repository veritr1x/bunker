package runtime

import (
	"slices"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/questflow"
	"lunar-tear/server/internal/store"
)

// A Restricted Deck filled on a quest's Confirm screen reaches the server
// without its force (the game sends ReplaceDeck only), so the stored force
// stays the placeholder. Force Bonus must still see the party's real force.
func TestForceBonusOnARestrictedDeckSavedWithoutItsForce(t *testing.T) {
	h, _, _ := reloadHolder(t)
	qh := h.Get().QuestHandler
	const chapter, quest = int32(901), int32(120001) // a character quest, Suggested Force 10000
	def := qh.QuestById[quest]
	if !def.IsBigWinTarget || def.QuestDeckRestrictionGroupId == 0 {
		t.Fatalf("quest %d is not a Force Bonus quest with a Restricted Deck: %+v", quest, def)
	}

	// The character the first mission asks for, then two more, strongest rarity first.
	var required int32
	for _, id := range qh.MissionIdsByQuestId[quest] {
		if m := qh.MissionById[id]; model.QuestMissionConditionType(m.QuestMissionConditionType) == model.QuestMissionConditionTypeSpecifiedCharacterIsInDeck {
			required = m.ConditionValue
		}
	}
	var costumes []int32
	for id := range qh.CostumeById {
		costumes = append(costumes, id)
	}
	slices.SortFunc(costumes, func(a, b int32) int {
		ca, cb := qh.CostumeById[a], qh.CostumeById[b]
		if (ca.CharacterId == required) != (cb.CharacterId == required) {
			if ca.CharacterId == required {
				return -1
			}
			return 1
		}
		if ca.RarityType != cb.RarityType {
			return int(cb.RarityType - ca.RarityType)
		}
		return int(a - b)
	})
	var weapons []int32
	for id := range qh.WeaponById {
		weapons = append(weapons, id)
	}
	slices.SortFunc(weapons, func(a, b int32) int {
		if wa, wb := qh.WeaponById[a], qh.WeaponById[b]; wa.RarityType != wb.RarityType {
			return int(wb.RarityType - wa.RarityType)
		}
		return int(a - b)
	})

	u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	key := store.DeckKey{DeckType: model.DeckTypeRestrictedQuest, UserDeckNumber: 1}
	deck := store.DeckState{DeckType: key.DeckType, UserDeckNumber: 1, Power: store.PlaceholderDeckPower}
	slots := []*string{&deck.UserDeckCharacterUuid01, &deck.UserDeckCharacterUuid02, &deck.UserDeckCharacterUuid03}
	characters := map[int32]bool{}
	for _, id := range costumes {
		n := len(characters)
		if n == len(slots) || characters[qh.CostumeById[id].CharacterId] {
			continue
		}
		characters[qh.CostumeById[id].CharacterId] = true
		c, w, d := "c"+string(rune('1'+n)), "w"+string(rune('1'+n)), "d"+string(rune('1'+n))
		u.Costumes[c] = store.CostumeState{UserCostumeUuid: c, CostumeId: id, Level: 80, LimitBreakCount: 4}
		u.Weapons[w] = store.WeaponState{UserWeaponUuid: w, WeaponId: weapons[n], Level: 80, LimitBreakCount: 4}
		u.DeckCharacters[d] = store.DeckCharacterState{UserDeckCharacterUuid: d, UserCostumeUuid: c, MainUserWeaponUuid: w}
		*slots[n] = d
	}
	u.Decks[key] = deck

	now := int64(1_700_000_000_000)
	qh.HandleEventQuestStart(u, chapter, quest, true, 1, now)
	questflow.RecordStartWave(u, []*pb.UserPartyInitialInfo{{DeckType: int32(key.DeckType), UserDeckNumber: 1}})
	questflow.RecordFinishWave(u, &pb.BattleDetail{}) // no weapon skill used
	out := qh.HandleEventQuestFinish(u, chapter, quest, false, false, now+60_000)
	if !out.IsBigWin {
		t.Fatalf("no Force Bonus for a party far above the Suggested Force %d: %+v", def.RecommendedDeckPower, out)
	}
	for _, id := range qh.MissionIdsByQuestId[quest] {
		if !u.QuestMissions[store.QuestMissionKey{QuestId: quest, QuestMissionId: id}].IsClear {
			t.Errorf("mission %d still open after a Force Bonus win", id)
		}
	}
}
