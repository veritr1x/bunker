package service

import (
	"fmt"
	"log"

	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
)

// Bunker: a save from Bunker 2.7.0 or earlier keeps its Arena in Ext.Pvp
// (Bunker's own Arena then; an official account's imported history lands
// there too). At sign-in it moves once to upstream's tables:
//   - the current season's points and battle counts become the season entry
//     (an imported account's points, which have no season, join this one);
//   - battle points, win streak, defence deck and reward markers go to
//     PvpStatus and PvpDefenseDeck;
//   - weeks whose rewards are still due become PvpWeeklyResults rows, which
//     the game claims as usual; the week in progress (or not yet settled),
//     if the player battled in it, settles at the weekly reset as for anyone
//     who battled then (or, if its season has ended too, becomes a row);
//   - ended seasons whose rank reward is still due are paid to the gift box
//     (their ladders are gone).
// Battle logs against the old computer players are not carried over.

func (c arenaClock) upgradeArena(userId int64, state arenaState) error {
	user, err := c.users.LoadUser(userId)
	if err != nil {
		return err
	}
	// For any save, not only an old one (bunker_arena_turns.go).
	if err := c.reopenSeasonReward(userId, user.PvpStatus.LatestRewardReceivePvpSeasonId, state); err != nil {
		return err
	}
	old := user.Ext.Pvp
	if old.Upgraded != 0 || old.SeasonId == 0 && old.Point == 0 && len(old.Weekly) == 0 && old.SeasonResult == nil {
		if old.Upgraded == 0 {
			_, err = c.users.UpdateUser(userId, func(u *store.UserState) { u.Ext.Pvp.Upgraded = state.nowMillis })
		}
		return err
	}

	var due []store.PvpSeasonResult
	var lastWeek *store.PvpWeeklyResult // the old season's last week, if played and not settled
	for _, r := range append(old.EarlierSeasonResults, derefResult(old.SeasonResult)...) {
		if r.SeasonId != 0 && r.FinalRank > 0 { // results kept here are unpaid
			due = append(due, store.PvpSeasonResult{SeasonId: r.SeasonId, FinalRank: r.FinalRank})
		}
	}

	if state.active {
		seasonId := state.season.PvpSeasonId
		var entry *store.PvpSeasonEntry
		switch {
		case old.SeasonId == seasonId, old.SeasonId == 0 && old.Point > 0:
			entry = &store.PvpSeasonEntry{
				SeasonId: seasonId, UserId: userId, PvpPoint: old.Point, PointUpdatedAt: max(old.LatestVersion, 1),
				AttackWinCount: old.Season.AttackWins, AttackLoseCount: old.Season.AttackLosses,
				DefenseWinCount: old.Season.DefenseWins, DefenseLoseCount: old.Season.DefenseLosses,
				DefensePvpPoint: old.Season.DefensePoint,
			}
		case old.SeasonId != 0 && old.Point != old.StartPoint:
			// The save's season ended before this visit: its final rank is
			// read on today's ladder, as the old one is gone.
			if rank, err := c.arena.PvpRankForPoint(seasonId, old.Point); err == nil && rank > 0 {
				due = append(due, store.PvpSeasonResult{SeasonId: old.SeasonId, FinalRank: rank})
				if lastAttack(old) >= old.WeekVersion && !hasWeek(old.Weekly, old.WeekVersion) {
					season, _ := pvp.SeasonById(state.cat.Pvp.Seasons, old.SeasonId)
					lastWeek = &store.PvpWeeklyResult{WeekVersion: old.WeekVersion, SeasonId: old.SeasonId,
						GroupId: pvp.SeasonGroupId(state.cat.Pvp, season), FinalPoint: old.Point, FinalRank: rank}
				}
			}
		}
		if entry != nil {
			importer, ok := c.arena.(store.PvpEntryImporter)
			if !ok {
				return fmt.Errorf("arena store cannot import entries")
			}
			if err := importer.ImportPvpEntry(*entry, old.MaxSeasonRank); err != nil {
				return err
			}
			if at := lastAttack(old); old.WeekVersion > old.RewardWeekVersion && at >= old.WeekVersion && !hasWeek(old.Weekly, old.WeekVersion) {
				if err := importer.ImportPvpWeek(seasonId, userId, old.WeekVersion, at); err != nil {
					return err
				}
			}
		}
	}

	paid := 0
	_, err = c.users.UpdateUser(userId, func(u *store.UserState) {
		p := u.Ext.Pvp
		if p.Upgraded != 0 {
			return
		}
		if p.BattlePointUpdated != 0 {
			u.PvpStatus.StaminaMilliValue, u.PvpStatus.StaminaUpdateDatetime = p.BattlePointMilli, p.BattlePointUpdated
		}
		u.PvpStatus.WinStreakCount, u.PvpStatus.WinStreakCountUpdateDatetime = p.WinStreak, p.WinStreakUpdated
		u.PvpStatus.BestWinStreakCount = max(u.PvpStatus.BestWinStreakCount, p.WinStreak)
		u.PvpStatus.LatestRewardReceivePvpWeeklyVersion = max(u.PvpStatus.LatestRewardReceivePvpWeeklyVersion, p.RewardWeekVersion)
		u.PvpStatus.LatestRewardReceivePvpSeasonId = max(u.PvpStatus.LatestRewardReceivePvpSeasonId, p.RewardSeasonId)
		u.PvpStatus.LatestVersion = state.nowMillis
		if p.DefenseDeckNumber != 0 {
			u.PvpDefenseDeck = store.PvpDefenseDeckState{UserDeckNumber: p.DefenseDeckNumber, LatestVersion: state.nowMillis}
		}
		for _, w := range append(p.Weekly, derefResult(lastWeek)...) {
			if w.WeekVersion <= p.RewardWeekVersion {
				continue
			}
			if _, ok := u.PvpWeeklyResults[w.WeekVersion]; !ok {
				u.PvpWeeklyResults[w.WeekVersion] = store.PvpWeeklyResultState{
					PvpSeasonId: w.SeasonId, GroupId: w.GroupId, FinalPoint: w.FinalPoint, FinalRank: w.FinalRank, LatestVersion: state.nowMillis,
				}
			}
		}
		claim := collectArenaClaim(*u, pvp.ClaimPlan{}, due, state)
		for _, gift := range claim.gifts {
			addGift(u, gift.reward.PossessionType, gift.reward.PossessionId, gift.reward.Count, gift.giftTextId, state.nowMillis)
			paid++
		}
		u.Ext.Pvp = store.PvpState{DefenseChecked: p.DefenseChecked, Upgraded: state.nowMillis}
	})
	if err == nil {
		log.Printf("[Arena] moved user %d's Arena to the shared tables (season %d, %d points); %d season reward(s) to the gift box",
			userId, old.SeasonId, old.Point, paid)
	}
	return err
}

func derefResult(r *store.PvpWeeklyResult) []store.PvpWeeklyResult {
	if r == nil {
		return nil
	}
	return []store.PvpWeeklyResult{*r}
}

// lastAttack is when the old Arena last saw the player battle.
func lastAttack(p store.PvpState) int64 {
	at := p.BattlePointUpdated
	if len(p.AttackLog) > 0 {
		at = max(at, p.AttackLog[0].Datetime)
	}
	return at
}

func hasWeek(weeks []store.PvpWeeklyResult, version int64) bool {
	for _, w := range weeks {
		if w.WeekVersion == version {
			return true
		}
	}
	return false
}
