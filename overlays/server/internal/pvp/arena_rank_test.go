package pvp

import "testing"

func TestCPUProfilesMatchRankingPagesOnTiedPoints(t *testing.T) {
	ladder := &Ladder{
		cpus: []CPU{
			{PlayerId: CpuIdBase + 1, Point: 8},
			{PlayerId: CpuIdBase + 2, Point: 12},
			{PlayerId: CpuIdBase + 3, Point: 8},
			{PlayerId: CpuIdBase + 4, Point: 0},
			{PlayerId: CpuIdBase + 5, Point: 0},
		},
		points: []int32{12, 8, 8, 0, 0},
		order:  []int{1, 0, 2, 3, 4},
	}
	for _, points := range []int32{0, 7, 8, 12, 13} {
		for _, entry := range ladder.Ranked(1, ladder.Size()+1, points) {
			if entry.Player {
				continue
			}
			if got := ladder.CPURank(entry.CPU, points); got != entry.Rank {
				t.Fatalf("player points %d, opponent %d: profile rank %d, ranking page %d", points, entry.CPU.PlayerId, got, entry.Rank)
			}
		}
	}
}
