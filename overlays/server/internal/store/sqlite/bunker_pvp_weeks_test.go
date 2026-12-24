package sqlite

import (
	"slices"
	"testing"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
)

// The calendar runs ahead for two weeks and is turned off again. From then on
// each week pays its Arena reward when it really ends, and every battle counts
// for one reward: weeks already paid on the later date pay again only for new
// battles, and a result nobody collected there is still paid.
func TestArenaWeeksAfterTheClockWentBack(t *testing.T) {
	_, s, ann := openLoadTestStore(t)
	saved := gametime.CurrentCalendar()
	t.Cleanup(func() { gametime.SetCalendar(saved) })
	const season = int32(7)
	const weekMillis = int64(7 * 24 * 3600 * 1000)
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	gametime.SetCalendar(nil)
	thisWeek := gametime.WeeklyVersion(gametime.NowMillis())
	weeksAhead := func(weeks int64) { // 0 turns the calendar off
		gametime.SetCalendar(nil)
		if weeks > 0 {
			gametime.SetCalendar(&gametime.Calendar{Version: 1, Loop: 1, LoopStart: gametime.Launch, JumpMillis: weeks * weekMillis, Speed: 1})
		}
		// What the server does at each start, before anyone signs in.
		check(s.SettlePvpWeeks(gametime.WeeklyVersion(gametime.NowMillis()), gametime.NowMillis()))
	}
	check(s.OpenPvpSeason(season, false, gametime.NowMillis()))
	check(s.CreatePvpBotLadder(season, []store.PvpBot{{Name: "bot", PvpPoint: 1000, Deck: []byte{1}}}))
	player := func(name string) int64 {
		uid, err := s.CreateUser(name, model.ClientPlatform{})
		check(err)
		return uid
	}
	ben, cat, dan, eve := player("ben"), player("cat"), player("dan"), player("eve")
	for _, uid := range []int64{ann, ben, cat, dan, eve} {
		_, err := s.EnsurePvpEntry(season, uid, 1000, gametime.NowMillis())
		check(err)
	}

	fight := func(players ...int64) {
		t.Helper()
		for _, uid := range players {
			battle, err := s.StartPvpBattle(store.PvpBattleStart{SeasonId: season, AttackerUserId: uid, DefenderBotId: store.PvpBotIdBase + 1, StartedAt: gametime.NowMillis()})
			check(err)
			_, err = s.FinishPvpBattle(battle, true, season, gametime.WeeklyVersion(gametime.NowMillis()), gametime.NowMillis(),
				func(attacker, opponent int32, _ bool) (int32, int32) { return attacker + 10, opponent })
			check(err)
		}
	}
	// An Arena visit as the server handles it (service/arena.go, reward_pvp.go):
	// settle the weeks that are over, copy the player's results into the save
	// and, if collect is set, pay them. Returns the weeks paid; 0 is this week.
	visit := func(uid int64, collect bool) []int64 {
		t.Helper()
		now := gametime.NowMillis()
		check(s.SettlePvpWeeks(gametime.WeeklyVersion(now), now))
		standings, err := s.PvpPendingWeeklyStandings(uid)
		check(err)
		var paid []int64
		_, err = s.UpdateUser(uid, func(u *store.UserState) {
			for _, week := range standings {
				u.PvpWeeklyResults[week.WeeklyVersion] = store.PvpWeeklyResultState{PvpSeasonId: week.SeasonId, FinalPoint: week.FinalPoint, FinalRank: week.FinalRank}
			}
			if !collect {
				return
			}
			var results []pvp.WeeklyResult
			for week, row := range u.PvpWeeklyResults {
				results = append(results, pvp.WeeklyResult{WeeklyVersion: week, SeasonId: row.PvpSeasonId})
			}
			plan := pvp.PlanClaim(results, pvp.ClaimMarkers{WeeklyVersion: u.PvpStatus.LatestRewardReceivePvpWeeklyVersion}, nil, now)
			u.PvpStatus.LatestRewardReceivePvpWeeklyVersion = plan.Markers.WeeklyVersion
			for _, week := range plan.Grant {
				paid = append(paid, (week.WeeklyVersion-thisWeek)/weekMillis)
			}
		})
		check(err)
		return paid
	}
	expect := func(when, name string, uid int64, want ...int64) {
		t.Helper()
		if got := visit(uid, true); !slices.Equal(got, want) {
			t.Errorf("%s: %s is paid for weeks %v, want %v", when, name, got, want)
		}
	}

	fight(ann, ben, cat, dan, eve)
	weeksAhead(1)
	expect("a week ahead", "Ann", ann, 0)
	expect("a week ahead", "Dan", dan, 0)
	visit(ben, false) // signs in, but does not open the Arena; Cat and Eve stay away
	fight(ann)
	weeksAhead(2)
	expect("two weeks ahead", "Ann", ann, 1)
	fight(ann) // this week is not over when the calendar is turned off

	weeksAhead(0)
	for name, uid := range map[string]int64{"Ann": ann, "Ben": ben, "Cat": cat, "Dan": dan} {
		expect("the calendar turned off", name, uid)
	}
	fight(ann, eve) // Eve's game was still signed in
	expect("still this week", "Ann", ann)

	// This week has really ended now.
	weeksAhead(1)
	expect("a week later", "Ann", ann, 0) // for the battle after the calendar
	expect("a week later", "Ben", ben, 0) // for the result he never collected
	expect("a week later", "Cat", cat, 0) // for the result that waited for her
	expect("a week later", "Dan", dan)    // paid already, no battle since
	expect("a week later", "Eve", eve, 0) // once for both battles
	expect("a week later, again", "Eve", eve)

	weeksAhead(2)
	expect("two weeks later", "Ann", ann) // paid on the later date, no battle since
	fight(dan)
	weeksAhead(3)
	expect("three weeks later", "Ann", ann, 2) // her battle there was never settled
	expect("three weeks later", "Dan", dan, 2)
	expect("three weeks later, again", "Dan", dan)
}
