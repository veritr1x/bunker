package service

import (
	"context"
	"reflect"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestCopyDeckPreservesForce(t *testing.T) {
	users := newMemUsers()
	u := &users.user
	src := store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 4}
	dst := store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: 2}
	slots := []store.DeckCharacterInput{
		{UserCostumeUuid: "costume-a", MainUserWeaponUuid: "weapon-a", SubWeaponUuids: []string{"sub"}, PartsUuids: []string{"memoir"}},
		{},
		{UserCostumeUuid: "costume-b", UserCompanionUuid: "companion", DressupCostumeId: 7},
	}
	store.ApplyDeckReplacement(u, src.DeckType, src.UserDeckNumber, slots, 1)
	source := u.Decks[src]
	source.Name, source.Power = "Quest party", 193714
	u.Decks[src] = source
	// Saved with a gap, kept without one (bunker_deck_gaps.go).
	slots = []store.DeckCharacterInput{slots[0], slots[2], {}}
	for id, power := range map[string]int32{source.UserDeckCharacterUuid01: 58102, source.UserDeckCharacterUuid02: 72466} {
		ch := u.DeckCharacters[id]
		ch.Power = power
		u.DeckCharacters[id] = ch
	}

	svc := NewDeckServiceServer(users, users)
	request := &pb.CopyDeckRequest{FromDeckType: int32(src.DeckType), FromUserDeckNumber: src.UserDeckNumber,
		ToDeckType: int32(dst.DeckType), ToUserDeckNumber: dst.UserDeckNumber}
	for i := 0; i < 2; i++ {
		resp, err := svc.CopyDeck(context.Background(), request)
		if err != nil || resp.GetResultType() != 1 {
			t.Fatalf("copy: %v, %v", resp, err)
		}
		copy := u.Decks[dst]
		if copy.Name != source.Name || copy.Power != source.Power || copy.UserDeckCharacterUuid03 != "" ||
			copy.UserDeckCharacterUuid01 == source.UserDeckCharacterUuid01 || copy.UserDeckCharacterUuid02 == source.UserDeckCharacterUuid02 ||
			u.DeckCharacters[copy.UserDeckCharacterUuid01].Power != 58102 || u.DeckCharacters[copy.UserDeckCharacterUuid02].Power != 72466 {
			t.Fatalf("copied deck: %+v", copy)
		}
		if !reflect.DeepEqual(store.ReadDeckSlots(u, dst.DeckType, dst.UserDeckNumber), slots) {
			t.Fatal("copied equipment or placement changed")
		}
		if i == 0 {
			if u.DeckTypeNotes[dst.DeckType].MaxDeckPower != source.Power {
				t.Fatal("destination deck type lost its maximum force")
			}
			// Reproduce an existing copy whose saved force needs refreshing.
			copy.Power = 100
			u.Decks[dst] = copy
			ch := u.DeckCharacters[copy.UserDeckCharacterUuid01]
			ch.Power = 0
			u.DeckCharacters[copy.UserDeckCharacterUuid01] = ch
		}
	}
	store.RemoveDeckData(u, dst.DeckType, dst.UserDeckNumber)
	if u.Decks[src] != source || u.DeckCharacters[source.UserDeckCharacterUuid01].Power != 58102 ||
		!reflect.DeepEqual(store.ReadDeckSlots(u, src.DeckType, src.UserDeckNumber), slots) {
		t.Fatal("removing a copy changed its source")
	}
}
