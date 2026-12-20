package pvp

import (
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Points of a battle and of a season's start, ported from upstream Lunar
// Tear's pvp/points.go.

// FlatStartPoints is where a season without force-based starting points
// starts, and where a player who joins a force-based season after its
// first week starts. Season 015-017's notices: "You will start the Arena
// season with a flat 18,000 Arena Points." Two official saves (2021-2024)
// agree: their first weeks of late-joined force-based seasons and of
// Season 017 end near 18,000.
const FlatStartPoints int32 = 18000

// LaunchStartPoints is where the first seasons started. The game's Arena
// help once read "When the seasons change, Arena Points are reset to
// 16,500"; it later became "reset to a specific amount", which "varies
// depending on the season". No season ever carried points over: "All
// players' Arena Points are reset". Season 014's notice gives no amount,
// so Seasons 001-013 (ids LaunchStartFirstSeason to LaunchStartLastSeason)
// take 16,500.
const (
	LaunchStartPoints      int32 = 16500
	LaunchStartFirstSeason int32 = 202001
	LaunchStartLastSeason  int32 = 202014
)

// The official notices give these starting points for
// PvpInitialPointAdditionGroupId 1, the only group that exists; the master
// data has no table for it. The bracket is chosen by the best deck force.
type seasonStartBracket struct {
	minDeckPower int32
	points       int32
}

var seasonStartBrackets = []seasonStartBracket{
	{320000, 36000},
	{220000, 29000},
	{120000, 22000},
	{0, 18000},
}

// SeasonStartPoints are a group-1 season's starting points for a best deck force.
func SeasonStartPoints(maxDeckPower int32) int32 {
	for _, bracket := range seasonStartBrackets {
		if maxDeckPower >= bracket.minDeckPower {
			return bracket.points
		}
	}
	return seasonStartBrackets[len(seasonStartBrackets)-1].points
}

// BestDeckPower is the player's best deck force over every deck, whatever
// its type, as the game reports it (CalculatorDeck.UpdateBestDeckPowerAsync):
// the highest reported deck power or best force note, ignoring the
// unreported placeholder (bunker_deck_power.go).
func BestDeckPower(u *store.UserState) int32 {
	var best int32
	for _, d := range u.Decks {
		if d.Power > unreportedPower {
			best = max(best, d.Power)
		}
	}
	for _, note := range u.DeckTypeNotes {
		if note.MaxDeckPower > unreportedPower {
			best = max(best, note.MaxDeckPower)
		}
	}
	return best
}

// seasonStartPoint is where the player's points start in season. Group-1
// seasons start by best deck force, for players who begin the Arena in the
// season's first week; the notices limit the brackets to players "who began
// playing the Arena prior to" the first Sunday 23:59 PST. Later joiners and
// group-0 seasons start at FlatStartPoints, Seasons 001-013 at
// LaunchStartPoints.
func seasonStartPoint(u *store.UserState, season masterdata.EntityMPvpSeason, late bool) int32 {
	if season.PvpInitialPointAdditionGroupId == 0 && season.PvpSeasonId >= LaunchStartFirstSeason && season.PvpSeasonId <= LaunchStartLastSeason {
		return LaunchStartPoints
	}
	if season.PvpInitialPointAdditionGroupId == 0 || late {
		return FlatStartPoints
	}
	return SeasonStartPoints(BestDeckPower(u))
}

// Footage of the original game with both players' points known shows an
// even match paying and costing 204, every amount a multiple of 12, wins
// from 48 to 336, a 300-point gap paying 204 and a 1,248-point gap paying
// 252, which puts the step above 300 and at most 312. The floor of 12 is
// what players recall as the smallest change.
const (
	pointsPerStep int32 = 12
	gapPerStep    int32 = 312
	pointsBase    int32 = 204
	minAmount     int32 = 12
)

// Settlement is a battle's outcome in points for both sides.
type Settlement struct {
	AttackerPoints int32
	AttackerChange int32
	OpponentPoints int32
	OpponentChange int32
}

// Settle is the points change of a battle: 204 at even points, 12 more or
// less per full 312 points the opponent has over the attacker, at least 12,
// and nobody below 0.
func Settle(attackerPoints, opponentPoints int32, attackerWon bool) Settlement {
	steps := (opponentPoints - attackerPoints) / gapPerStep
	if attackerWon {
		amount := max(pointsBase+pointsPerStep*steps, minAmount)
		return settlement(attackerPoints, amount, opponentPoints, -amount)
	}
	amount := max(pointsBase-pointsPerStep*steps, minAmount)
	return settlement(attackerPoints, -amount, opponentPoints, amount)
}

func settlement(attackerPoints, attackerChange, opponentPoints, opponentChange int32) Settlement {
	attackerChange = max(attackerChange, -attackerPoints)
	opponentChange = max(opponentChange, -opponentPoints)
	return Settlement{
		AttackerPoints: attackerPoints + attackerChange,
		AttackerChange: attackerChange,
		OpponentPoints: opponentPoints + opponentChange,
		OpponentChange: opponentChange,
	}
}
