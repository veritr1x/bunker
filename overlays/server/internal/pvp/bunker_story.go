package pvp

// Bunker: Pod Programs › Mods › Friends from the story. While the mod is on,
// the top ladder bots are characters from the story, each leading their deck
// with their own costume, at their slots' points so ranks stay as they were.
// They count as friends (service/bunker_friends.go). It changes only what is
// read (service/bunker_story_arena.go): the stored ladder stays as built, so
// switching the mod off puts everything back.

import (
	"slices"

	"google.golang.org/protobuf/proto"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/mods"
)

// StoryCharacters are the story friends, from the top of the ladder down
// (names as the game's character.name texts).
var StoryCharacters = []struct {
	CharacterId int32
	Name        string
}{
	{1001, "2B"}, {1002, "9S"}, {1003, "A2"}, {1004, "Levania"}, {1006, "Argo"}, {1007, "Dimos"}, {1008, "Rion"},
	{1009, "Gayle"}, {1010, "Noelle"}, {1011, "063y"}, {1012, "F66x"}, {1013, "Lars"}, {1014, "Griff"}, {1015, "Akeha"},
	{1017, "Emil"}, {1018, "Kainé"}, {1019, "Fio"}, {1020, "Hina"}, {1021, "Yuzuki"}, {1022, "Saryu"}, {1023, "Priyet"},
	{1024, "Marie"}, {1025, "Yurie"}, {1026, "Sarafa"}, {1027, "Yudil"}, {1031, "Zero"}, {1048, "10H"},
}

// StoryOn reports whether the mod is on.
func StoryOn() bool { return mods.Get().StoryFriends }

// StoryName is ladder position i's story character name (0 = top), if any.
func StoryName(i int) (string, bool) {
	if i < 0 || i >= len(StoryCharacters) {
		return "", false
	}
	return StoryCharacters[i].Name, true
}

// StoryDeck is ladder position i's deck as its story character fields it:
// their strongest costume (highest rarity, then newest) leads, at the
// levels of the costume it replaces; another slot holding the same character
// gets another character's costume.
func StoryDeck(i int, deck []*pb.PvpDeckCharacter, cat OpponentCatalogs) ([]*pb.PvpDeckCharacter, OpponentCard) {
	out := make([]*pb.PvpDeckCharacter, len(deck))
	for j, c := range deck {
		out[j] = proto.Clone(c).(*pb.PvpDeckCharacter)
	}
	if i < 0 || i >= len(StoryCharacters) || len(out) == 0 {
		return out, botCard(out, cat)
	}
	type pick struct{ costumeId, characterId, rarity int32 }
	var costumes []pick
	for _, c := range cat.Costume.Costumes {
		costumes = append(costumes, pick{c.CostumeId, c.CharacterId, c.RarityType})
	}
	slices.SortFunc(costumes, func(a, b pick) int {
		if a.rarity != b.rarity {
			return int(b.rarity - a.rarity)
		}
		return int(b.costumeId - a.costumeId)
	})
	characterId := StoryCharacters[i].CharacterId
	lead := slices.IndexFunc(costumes, func(p pick) bool { return p.characterId == characterId })
	if lead < 0 {
		return out, botCard(out, cat)
	}
	replace(out[0], costumes[lead].costumeId)
	used := map[int32]bool{characterId: true}
	for _, slot := range out[1:] {
		ch := cat.Costume.Costumes[slot.Costume.GetCostumeId()].CharacterId
		if !used[ch] {
			used[ch] = true
			continue
		}
		if k := slices.IndexFunc(costumes, func(p pick) bool { return !used[p.characterId] }); k >= 0 {
			used[costumes[k].characterId] = true
			replace(slot, costumes[k].costumeId)
		}
	}
	return out, botCard(out, cat)
}

// replace puts costumeId in slot at the levels of the costume there. The
// old costume's own bonuses (board, awakening, stained glass) go with it.
func replace(slot *pb.PvpDeckCharacter, costumeId int32) {
	info := proto.Clone(slot.Costume).(*pb.CostumeInfo)
	info.CostumeId = costumeId
	slot.Costume = info
	slot.CharacterBoardStatusUps = nil
	slot.CostumeLevelBonusStatusUps = nil
	slot.AwakenAbilities = nil
	slot.StainedGlassStatusUps = nil
	slot.AwakenStatusUps = nil
}
