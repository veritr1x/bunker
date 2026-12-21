package service

import (
	"fmt"
	"log"
	"slices"
	"sync"

	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
)

// Bunker: season turns (pvp/bunker_season.go). A season id whose earlier turn
// closed opens afresh: the season rank rewards still due from that turn go to
// the players' gift boxes first, then its rows are cleared.

var arenaTurnMu sync.Mutex

func (c arenaClock) startTurn(state arenaState) error {
	turns, ok := c.arena.(store.PvpTurnRepository)
	if !ok {
		return nil
	}
	arenaTurnMu.Lock()
	defer arenaTurnMu.Unlock()

	seasonId := state.season.PvpSeasonId
	closed, err := turns.PvpSeasonClosed(seasonId)
	if err != nil || !closed {
		return err
	}
	userIds, err := turns.PvpUnclaimedSeasonUserIds(seasonId)
	if err != nil {
		return err
	}
	for _, userId := range userIds {
		if err := c.payTurnReward(userId, state); err != nil {
			return err
		}
	}
	log.Printf("[Arena] season %d comes round again: paid %d player(s) their rank reward, starting afresh", seasonId, len(userIds))

	return turns.ResetPvpSeason(seasonId)
}

func (c arenaClock) payTurnReward(userId int64, state arenaState) error {
	results, err := c.arena.PvpUnclaimedSeasonResults(userId)
	if err != nil {
		return fmt.Errorf("load unclaimed pvp seasons: %w", err)
	}
	results = slices.DeleteFunc(results, func(r store.PvpSeasonResult) bool { return r.SeasonId != state.season.PvpSeasonId })
	_, err = c.arena.ClaimPvpRewards(userId, results, func(user *store.UserState, won []store.PvpSeasonResult) {
		claim := collectArenaClaim(*user, pvp.ClaimPlan{}, won, state)
		for _, gift := range claim.gifts {
			addGift(user, gift.reward.PossessionType, gift.reward.PossessionId, gift.reward.Count, gift.giftTextId, state.nowMillis)
		}
	})
	if err != nil {
		return fmt.Errorf("pay pvp season turn reward: %w", err)
	}

	return nil
}
