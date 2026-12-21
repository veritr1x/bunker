package service

import (
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

// storyArena reads the bot ladder as Pod Programs › Mods › Friends from the
// story shows it (pvp/bunker_story.go): while the mod is on, the top bots are
// story characters, by name and by deck.
type storyArena struct {
	store.PvpRepository
	holder *runtime.Holder
}

func withStoryFriends(arena store.PvpRepository, holder *runtime.Holder) store.PvpRepository {
	if _, ok := arena.(store.PvpLadderPositions); !ok || holder == nil {
		return arena
	}
	return storyArena{PvpRepository: arena, holder: holder}
}

// storyPosition is botId's story character, if the mod makes it one.
func (a storyArena) storyPosition(botId int64) (int, bool) {
	if !pvp.StoryOn() {
		return 0, false
	}
	i, ok, err := a.PvpRepository.(store.PvpLadderPositions).PvpBotPosition(botId)
	if err != nil || !ok {
		return 0, false
	}
	_, story := pvp.StoryName(i)
	return i, story
}

func (a storyArena) PvpBot(botId int64) (store.PvpBot, bool, error) {
	bot, ok, err := a.PvpRepository.PvpBot(botId)
	if err != nil || !ok {
		return bot, ok, err
	}
	i, story := a.storyPosition(botId)
	if !story {
		return bot, ok, nil
	}
	bot.Name, _ = pvp.StoryName(i)
	if encoded, found, err := a.PvpRepository.PvpBotDeck(botId); err == nil && found {
		if deck, err := pvp.DecodeDeck(encoded); err == nil {
			_, card := pvp.StoryDeck(i, deck, opponentCatalogs(a.holder.Get()))
			bot.DeckPower, bot.MostPowerfulCostumeId, bot.CostumeIds = card.DeckPower, card.MostPowerfulCostumeId, card.CostumeIds
			bot.MainWeaponAttributeTypes = card.MainWeaponAttributeTypes
		}
	}
	return bot, true, nil
}

func (a storyArena) PvpBotDeck(botId int64) ([]byte, bool, error) {
	encoded, ok, err := a.PvpRepository.PvpBotDeck(botId)
	if err != nil || !ok {
		return encoded, ok, err
	}
	i, story := a.storyPosition(botId)
	if !story {
		return encoded, ok, nil
	}
	deck, err := pvp.DecodeDeck(encoded)
	if err != nil {
		return encoded, ok, nil
	}
	deck, _ = pvp.StoryDeck(i, deck, opponentCatalogs(a.holder.Get()))
	if out, err := pvp.EncodeDeck(deck); err == nil {
		return out, true, nil
	}
	return encoded, ok, nil
}

func (a storyArena) PvpRankingPage(seasonId int32, rankFrom int32, limit int) ([]store.PvpRankingRow, error) {
	rows, err := a.PvpRepository.PvpRankingPage(seasonId, rankFrom, limit)
	if err != nil || !pvp.StoryOn() {
		return rows, err
	}
	for k, row := range rows {
		if row.BotId == 0 {
			continue
		}
		if bot, ok, err := a.PvpBot(row.BotId); err == nil && ok {
			rows[k].Name, rows[k].DeckPower, rows[k].MostPowerfulCostumeId = bot.Name, bot.DeckPower, bot.MostPowerfulCostumeId
		}
	}
	return rows, nil
}
