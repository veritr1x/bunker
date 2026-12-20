package pvp

import (
	"testing"

	"lunar-tear/server/internal/store"
)

// A save made from an official dump has never been in one of this server's
// seasons: it starts the open one with the points its last week ended on
// (userdump's Convert) and its win streak; the season after that (group 0)
// starts flat, like everyone's.
func TestImportedAccountStartsFromItsLastWeek(t *testing.T) {
	start, now, far := pointsNow()
	c := pointsCatalog(start, far)
	u := &store.UserState{UserId: 1}
	u.Ext.Pvp = store.PvpState{Point: 43500, WinStreak: 2, WinStreakUpdated: 5}
	if _, _, ok := c.Sync(u, now); !ok {
		t.Fatal("no season")
	}
	p := u.Ext.Pvp
	if p.SeasonId != 7 || p.Point != 43500 || p.WinStreak != 2 || p.WinStreakUpdated != 5 {
		t.Fatalf("first season: %+v", p)
	}
	if p.MaxSeasonRank == 0 {
		t.Fatal("no best rank for the points carried in")
	}

	c.seasons = append(c.seasons, testSeason(8, far, far+testDay*28, 4))
	c.seasons[0].SeasonEndDatetime = far - 1
	c.Sync(u, far+testDay)
	if p := u.Ext.Pvp; p.SeasonId != 8 || p.Point != FlatStartPoints || p.WinStreak != 0 || p.SeasonResult == nil {
		t.Fatalf("next season: %+v", p)
	}
}
