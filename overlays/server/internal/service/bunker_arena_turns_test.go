package service

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// The game does not ask for the rank reward of the season paid last. Signing in
// forgets that season if it is the one running: it cannot have ended yet, so its
// reward was collected on a later date or in an earlier turn.
func TestRunningSeasonPaysItsReward(t *testing.T) {
	const running, ended = 202029, 202028
	for name, c := range map[string]struct {
		paid, want int32
		between    bool // no season is running
	}{
		"the running season": {paid: running, want: 0},
		"the one before":     {paid: ended, want: ended},
		"never paid":         {paid: 0, want: 0},
		"between seasons":    {paid: running, want: running, between: true},
	} {
		users := newMemUsers()
		users.user.PvpStatus = store.PvpStatusState{LatestRewardReceivePvpSeasonId: c.paid, LatestRewardReceivePvpWeeklyVersion: 5, WinStreakCount: 3}
		state := arenaState{active: !c.between, nowMillis: 1_800_000_000_000, season: masterdata.EntityMPvpSeason{PvpSeasonId: running}}

		if err := (arenaClock{users: users}).upgradeArena(1, state); err != nil {
			t.Fatalf("%s: %v", name, err)
		}

		want := store.PvpStatusState{LatestRewardReceivePvpSeasonId: c.want, LatestRewardReceivePvpWeeklyVersion: 5, WinStreakCount: 3}
		if got := users.user.PvpStatus; got != want {
			t.Errorf("%s: %+v, want %+v", name, got, want)
		}
	}
}
