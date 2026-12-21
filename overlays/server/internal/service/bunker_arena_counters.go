package service

import (
	"lunar-tear/server/internal/store"
)

// bunkerArenaCounters keeps the Arena counters Bunker's mission engine reads
// (internal/missions: battles and wins this season, win streak, best season
// rank, a new attack) in Ext.Pvp, from a battle upstream's Arena finished.
func bunkerArenaCounters(user *store.UserState, battle store.PvpBattle, result store.PvpBattleResult, attackerWon bool, state arenaState) {
	p := &user.Ext.Pvp
	if p.SeasonId != state.season.PvpSeasonId {
		p.SeasonId, p.Season, p.MaxSeasonRank = state.season.PvpSeasonId, store.PvpSeasonStats{}, 0
	}
	if attackerWon {
		p.Season.AttackWins++
	} else {
		p.Season.AttackLosses++
	}
	p.Season.AttackPoint += result.AttackerAfterPoint - result.AttackerBeforePoint
	p.WinStreak, p.WinStreakUpdated = user.PvpStatus.WinStreakCount, state.nowMillis
	if rank := result.AttackerAfterRank; rank > 0 && (p.MaxSeasonRank == 0 || rank < p.MaxSeasonRank) {
		p.MaxSeasonRank = rank
	}
	opponent := battle.DefenderUserId
	if opponent == 0 {
		opponent = battle.DefenderBotId
	}
	p.AttackLog = append([]store.PvpLog{{
		PlayerId: opponent, Point: result.DefenderAfterPoint, Victory: attackerWon, Datetime: state.nowMillis,
		Fluctuation: result.AttackerAfterPoint - result.AttackerBeforePoint,
	}}, p.AttackLog...)
	if len(p.AttackLog) > 1 {
		p.AttackLog = p.AttackLog[:1] // the engine only looks for a new head
	}
	p.LatestVersion = state.nowMillis
}
