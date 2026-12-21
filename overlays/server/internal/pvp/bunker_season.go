package pvp

import (
	"sort"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
)

// Bunker: the season calendar. With the game's own dates (the Original
// calendar) seasons follow each other and at most one is open. Bunker's
// content patcher extends every season to 2099, so they would all stay open
// and none would ever end; then the seasons that use the latest season's
// grades and reward tables take turns, SeasonTurnWeeks each, changing on the
// Arena's weekly reset (Monday 00:00 GMT-8). The latest season comes first
// and the turns repeat in order, so a season ends, pays its final-rank reward
// and the next starts afresh. A season id that comes round again is a new
// turn: the arena clears the last turn's rows before reopening it.

// SeasonTurnWeeks is how long a turn lasts: four weeks, as most of the
// game's own seasons did.
const SeasonTurnWeeks = 4

const turnMillis = SeasonTurnWeeks * WeekMillis

func openSeasonsAt(seasons []masterdata.EntityMPvpSeason, atMillis int64) []masterdata.EntityMPvpSeason {
	var open []masterdata.EntityMPvpSeason
	for _, season := range seasons {
		if season.IsInvalid || atMillis < season.SeasonStartDatetime || atMillis > season.SeasonEndDatetime {
			continue
		}
		open = append(open, season)
	}
	sort.SliceStable(open, func(i, j int) bool { return open[i].SeasonStartDatetime < open[j].SeasonStartDatetime })

	return open
}

// seasonTurn is the season whose turn it is among open (oldest first, more
// than one), and when that turn started and ends (inclusive).
func seasonTurn(open []masterdata.EntityMPvpSeason, atMillis int64) (season masterdata.EntityMPvpSeason, start, end int64) {
	latest := open[len(open)-1]
	var turns []masterdata.EntityMPvpSeason
	for _, s := range open {
		if s.PvpGradeGroupId == latest.PvpGradeGroupId &&
			s.PvpSeasonRankRewardRankGroupId == latest.PvpSeasonRankRewardRankGroupId &&
			s.PvpWeeklyRankRewardRankGroupId == latest.PvpWeeklyRankRewardRankGroupId {
			turns = append(turns, s)
		}
	}
	first := gametime.WeeklyVersion(latest.SeasonStartDatetime)
	week := gametime.WeeklyVersion(atMillis)
	if week < first {
		return latest, latest.SeasonStartDatetime, first + turnMillis - 1
	}
	turn := (week - first) / turnMillis
	start = first + turn*turnMillis
	return turns[(int64(len(turns)-1)+turn)%int64(len(turns))], start, start + turnMillis - 1
}

// Rotating reports whether seasons take turns at atMillis.
func Rotating(seasons []masterdata.EntityMPvpSeason, atMillis int64) bool {
	return len(openSeasonsAt(seasons, atMillis)) > 1
}

// SeasonTurnStart is when the season in force at atMillis began: its own
// start, or with turns the Monday its turn began.
func SeasonTurnStart(seasons []masterdata.EntityMPvpSeason, atMillis int64) int64 {
	open := openSeasonsAt(seasons, atMillis)
	switch len(open) {
	case 0:
		return 0
	case 1:
		return open[0].SeasonStartDatetime
	}
	_, start, _ := seasonTurn(open, atMillis)
	return start
}

// SeasonOver reports whether seasonId has ended at nowMillis: past its end
// date, or with turns no longer the season whose turn it is.
func SeasonOver(seasons []masterdata.EntityMPvpSeason, seasonId int32, nowMillis int64) bool {
	season, ok := SeasonById(seasons, seasonId)
	if !ok {
		return false
	}
	if nowMillis > season.SeasonEndDatetime {
		return true
	}
	open := openSeasonsAt(seasons, nowMillis)
	if len(open) <= 1 {
		return false
	}
	current, _, _ := seasonTurn(open, nowMillis)
	return current.PvpSeasonId != seasonId
}
