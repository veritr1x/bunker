package store

import (
	"maps"
	"slices"
	"testing"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
)

// After the game clock goes back (the calendar turned off after a jump or a
// faster speed), times saved on a later game day would read as "done today"
// until the real date caught up. They move to the end of the previous day.
func TestFutureDailyTimesMoveBeforeToday(t *testing.T) {
	const day = 24 * 3600 * 1000
	now := gametime.BaseStartOfDay(1_780_000_000_000) + 12*3600*1000
	today := gametime.StartOfDay(now)
	future, laterToday, past := now+20*day, now+3600*1000, now-3*day
	u := SeedUserState(1, "u", past, model.DefaultPlatform)
	u.Ext.TimeKeysVersion = 1 // past the one-off UTC-day upgrade

	u.Login.LastLoginDatetime = future
	u.LoginBonus.LatestRewardReceiveDatetime = future
	u.Gacha.LastRewardDrawDate = future
	u.DailyGroupReward.LastRewardReceiveDatetime = future
	u.Ext.EventLoginBonuses = map[int32]UserLoginBonusState{7: {LoginBonusId: 7, LatestRewardReceiveDatetime: future}}
	u.GuerrillaFreeOpen.StartDatetime = future
	u.ShopReplaceable.LatestLineupUpdateDatetime = future
	u.BigHuntStatuses[1] = BigHuntStatus{LatestChallengeDatetime: future}
	u.Quests[1] = UserQuestState{QuestId: 1, LastClearDatetime: future, DailyClearCount: 3}
	u.Quests[2] = UserQuestState{QuestId: 2, LastClearDatetime: laterToday, DailyClearCount: 1}
	u.ShopItems[1] = UserShopItemState{ShopItemId: 1, LatestBoughtCountChangedDatetime: future, BoughtCount: 1}
	u.Missions[1] = UserMissionState{MissionId: 1, StartDatetime: future}
	u.Missions[2] = UserMissionState{MissionId: 2, StartDatetime: past}
	u.Ext.Pvp.WeekVersion = gametime.WeeklyVersion(future)

	UpgradeTimeKeys(u, now)

	before := func(name string, v int64) {
		t.Helper()
		if v >= today || v < today-day {
			t.Errorf("%s = %d, want during the previous day (today starts %d)", name, v, today)
		}
	}
	before("LastLoginDatetime", u.Login.LastLoginDatetime)
	before("login bonus", u.LoginBonus.LatestRewardReceiveDatetime)
	before("roulette", u.Gacha.LastRewardDrawDate)
	before("daily group reward", u.DailyGroupReward.LastRewardReceiveDatetime)
	before("event login bonus", u.Ext.EventLoginBonuses[7].LatestRewardReceiveDatetime)
	before("guerrilla", u.GuerrillaFreeOpen.StartDatetime)
	before("shop lineup", u.ShopReplaceable.LatestLineupUpdateDatetime)
	before("big hunt challenge", u.BigHuntStatuses[1].LatestChallengeDatetime)
	before("quest clear", u.Quests[1].LastClearDatetime)
	before("shop stock", u.ShopItems[1].LatestBoughtCountChangedDatetime)
	before("mission start", u.Missions[1].StartDatetime)
	if w := gametime.WeeklyVersion(now); u.Ext.Pvp.WeekVersion != w {
		t.Errorf("Arena week %d, want this week %d", u.Ext.Pvp.WeekVersion, w)
	}
	// Times on the current day or earlier stay.
	if u.Quests[2].LastClearDatetime != laterToday || u.Missions[2].StartDatetime != past || u.Quests[1].DailyClearCount != 3 {
		t.Errorf("changed times that were not on a later day: %+v %+v", u.Quests[2], u.Missions[2])
	}
}

// Lost items pile up from their last pickup. One made on a later day would
// keep their spots empty until the real date passed it: the pile starts over
// now. A spot that gives its find once keeps every mark.
func TestFutureLostItemPilesStartOver(t *testing.T) {
	const day = 24 * 3600 * 1000
	now := gametime.BaseStartOfDay(1_780_000_000_000) + 12*3600*1000
	future, soon, past := now+20*day, now+3600*1000, now-3*day
	u := SeedUserState(1, "u", past, model.DefaultPlatform)
	u.Ext.TimeKeysVersion = 1

	spot := func(gimmick int32) GimmickOrnamentKey {
		return GimmickOrnamentKey{GimmickSequenceScheduleId: 1, GimmickSequenceId: 1, GimmickId: gimmick, GimmickOrnamentIndex: 1}
	}
	const chapter, chapterSoon, chapterPast, room = 21011001, 21012002, 21013003, 81001001
	const fickleBird, hiddenBird, story, archive = 11011001, 71012001, 91011001, 101001001
	u.PortalCageStatus.DropItemStartDatetime = future
	for gimmick, base := range map[int32]int64{chapter: future, chapterSoon: soon, chapterPast: past, room: future,
		fickleBird: future, hiddenBird: future, story: future, archive: future} {
		u.Gimmick.OrnamentProgress[spot(gimmick)] = GimmickOrnamentProgressState{Key: spot(gimmick), ProgressValueBit: 1, BaseDatetime: base, LatestVersion: 5}
	}

	UpgradeTimeKeys(u, now)
	UpgradeTimeKeys(u, now+day) // a day later the pile has grown, and stays

	if got := u.PortalCageStatus.DropItemStartDatetime; got != now {
		t.Errorf("Mama's Room: the pile starts at %d, want now, %d", got, now)
	}
	for gimmick, want := range map[int32]int64{chapter: now, chapterSoon: now, chapterPast: past, room: now,
		fickleBird: future, hiddenBird: future, story: future, archive: future} {
		got := u.Gimmick.OrnamentProgress[spot(gimmick)]
		if want := (GimmickOrnamentProgressState{Key: spot(gimmick), ProgressValueBit: 1, BaseDatetime: want, LatestVersion: 5}); got != want {
			t.Errorf("spot %d: %+v, want %+v", gimmick, got, want)
		}
	}
	if n := len(u.Gimmick.OrnamentProgress); n != 8 {
		t.Errorf("%d spots saved, want the same 8", n)
	}
}

// Stamina, battle points and Exploration's free run count up from a moment. One
// on a later day would hold them until the real date passed it: they go on
// from now, with the points there were. The time of the last Arena battle goes
// back too, or the next battle would not count for missions.
func TestFutureRefillsStartOver(t *testing.T) {
	const minute, day = 60 * 1000, 24 * 3600 * 1000
	now := gametime.BaseStartOfDay(1_780_000_000_000) + 12*3600*1000
	rule := BattlePointRule{MaxMillis: 10_000, LimitMillis: 100_000, RecoverySecond: 3600} // a point an hour
	for name, c := range map[string]struct{ saved, want int64 }{
		"weeks ahead": {now + 20*day, now}, "a minute ahead": {now + minute, now},
		"past": {now - minute, now - minute}, "never": {0, 0},
	} {
		u := SeedUserState(1, "u", now-3*day, model.DefaultPlatform)
		u.Ext.TimeKeysVersion = 1
		u.Status.StaminaMilliValue, u.PvpStatus.StaminaMilliValue = 30_000, 5_000
		times := map[string]*int64{"stamina": &u.Status.StaminaUpdateDatetime, "battle points": &u.PvpStatus.StaminaUpdateDatetime,
			"Exploration": &u.Explore.LatestPlayDatetime, "last Arena battle": &u.PvpStatus.WinStreakCountUpdateDatetime}
		for _, at := range times {
			*at = c.saved
		}

		UpgradeTimeKeys(u, now)
		UpgradeTimeKeys(u, now+day) // a day later the start is still the same

		for timer, at := range times {
			if *at != c.want {
				t.Errorf("%s, %s: starts at %d, want %d (now is %d)", name, timer, *at, c.want, now)
			}
		}
		if u.Status.StaminaMilliValue != 30_000 || u.PvpStatus.StaminaMilliValue != 5_000 {
			t.Errorf("%s: %d stamina and %d battle points, want the 30,000 and 5,000 there were", name, u.Status.StaminaMilliValue, u.PvpStatus.StaminaMilliValue)
		}
		if c.want == now { // an hour later: 20 stamina and one battle point more
			SettleStamina(u, 67_000, now+60*minute)
			SettleBattlePoint(u, rule, now+60*minute)
			if u.Status.StaminaMilliValue != 50_000 || u.PvpStatus.StaminaMilliValue != 6_000 {
				t.Errorf("%s: an hour later %d stamina and %d battle points, want 50,000 and 6,000", name, u.Status.StaminaMilliValue, u.PvpStatus.StaminaMilliValue)
			}
		}
	}
}

// Weekly Arena rewards are paid for the weeks after the last one paid. One paid
// on a later date would stop them until the real date passed that week: only
// weeks that are over now stay paid. Results still to be collected stay.
func TestFutureArenaWeeksArePaidAgain(t *testing.T) {
	const none = -1000
	now := gametime.BaseStartOfDay(1_780_000_000_000) + 12*3600*1000
	version := func(week int64) int64 { // 0 is this week
		if week == none {
			return 0
		}
		return gametime.WeeklyVersion(now + week*7*24*3600*1000)
	}
	for _, c := range []struct {
		name      string
		weeks     []int64
		paid      int64 // the last week paid
		wantWeeks []int64
		wantPaid  int64
	}{
		{"up to date", []int64{-2, -1}, -1, []int64{-2, -1}, -1},
		{"last week to be collected", []int64{-2, -1}, -2, []int64{-2, -1}, -2},
		{"this week's result waits for its end", []int64{-1, 0}, -1, []int64{-1, 0}, -1},
		{"this week paid", []int64{-1, 0}, 0, []int64{-1}, -1},
		{"later weeks paid, one to be collected", []int64{-3, 0, 2, 3}, 2, []int64{-3, 3}, -3},
		{"nothing before the later week", []int64{10}, 10, nil, none},
		{"no results", nil, 10, nil, none},
		{"never paid", []int64{0, 1}, none, []int64{0, 1}, none},
	} {
		u := SeedUserState(1, "u", now, model.DefaultPlatform)
		u.Ext.TimeKeysVersion = 1
		u.PvpStatus.LatestRewardReceivePvpWeeklyVersion = version(c.paid)
		want := map[int64]PvpWeeklyResultState{}
		for _, week := range c.weeks {
			row := PvpWeeklyResultState{PvpSeasonId: 7, GroupId: 2, FinalPoint: 100 + int32(week), FinalRank: 9, LatestVersion: 5}
			u.PvpWeeklyResults[version(week)] = row
			if slices.Contains(c.wantWeeks, week) {
				want[version(week)] = row
			}
		}

		UpgradeTimeKeys(u, now)
		UpgradeTimeKeys(u, now)

		if !maps.Equal(u.PvpWeeklyResults, want) {
			t.Errorf("%s: results %+v, want %+v", c.name, u.PvpWeeklyResults, want)
		}
		if got := u.PvpStatus.LatestRewardReceivePvpWeeklyVersion; got != version(c.wantPaid) {
			t.Errorf("%s: paid up to %d, want %d", c.name, got, version(c.wantPaid))
		}
	}
}
