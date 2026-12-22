package pvp

import (
	"math/rand"
	"testing"
)

func TestIntroductoryLadder(t *testing.T) {
	points := ladderPoints(LadderSize, rand.New(rand.NewSource(1)))
	for _, ap := range []int32{0, 4002, 8000, LaunchStartPoints} {
		nearby := 0
		for i, score := range points {
			if score < ap-204 || score > ap+204 {
				continue
			}
			nearby++
			lo, hi := ladderForceRange(int32(i + 1))
			if lo != ladderWeakestForce || hi <= lo || hi > 120000 || ap <= 8000 && hi > 50000 {
				t.Fatalf("%d AP: force band %d..%d", score, lo, hi)
			}
			// No endgame table loadouts in this band, even when exported.
			if _, _, _, ok := buildTableDeck(&DeckTable{}, i+1, botPool{}, OpponentCatalogs{}, strengthCalibration{}, lo, hi, nil); ok {
				t.Fatalf("%d AP: used a maxed table loadout", score)
			}
		}
		if nearby < MatchingSlots {
			t.Fatalf("%d AP: only %d opponents within one win", ap, nearby)
		}
	}
}
