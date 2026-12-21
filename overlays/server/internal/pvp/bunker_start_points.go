package pvp

import (
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
)

// Bunker: where a player's points start in a season, from the official
// notices and Arena help.
//
// FlatStartPoints is where seasons without force-based starting points
// start, and force-based ones for players who first come after the first
// week: the notices limit the force brackets to players "who began playing
// the Arena prior to" the first Sunday 23:59 PST. Footage agrees: first
// weeks of late-joined force-based seasons and of Season 017 end near 18,000.
const FlatStartPoints int32 = 18000

// LaunchStartPoints is where the first seasons started. The game's Arena
// help once read "When the seasons change, Arena Points are reset to
// 16,500"; it later became "reset to a specific amount", which "varies
// depending on the season". No season ever carried points over: "All
// players' Arena Points are reset". Season 014's notice gives no amount, so
// Seasons 001-013 (ids LaunchStartFirstSeason to LaunchStartLastSeason) take
// 16,500 (upstream's InitialPoints).
const (
	LaunchStartPoints      = InitialPoints
	LaunchStartFirstSeason = int32(202001)
	LaunchStartLastSeason  = int32(202014)
)

// StartPoints is where a player first coming at nowMillis starts season,
// with best deck force bestDeckPower.
func StartPoints(seasons []masterdata.EntityMPvpSeason, season masterdata.EntityMPvpSeason, bestDeckPower int32, nowMillis int64) int32 {
	if season.PvpInitialPointAdditionGroupId == 0 && season.PvpSeasonId >= LaunchStartFirstSeason && season.PvpSeasonId <= LaunchStartLastSeason {
		return LaunchStartPoints
	}
	late := gametime.WeeklyVersion(nowMillis) > gametime.WeeklyVersion(SeasonTurnStart(seasons, nowMillis))
	if season.PvpInitialPointAdditionGroupId == 0 || late {
		return FlatStartPoints
	}

	return SeasonStartPoints(bestDeckPower)
}
