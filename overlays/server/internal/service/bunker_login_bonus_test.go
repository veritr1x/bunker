package service

import (
	"context"
	"strings"
	"testing"
	"time"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/userdata"

	emptypb "google.golang.org/protobuf/types/known/emptypb"
)

func TestEventLoginBonusesStampDaily(t *testing.T) {
	holder, users := harness(t)
	srv := NewLoginBonusServiceServer(users, users, holder)
	if japaneseMaster(t) {
		t.Skip("Global's launch dates; the Japanese master has its own")
	}
	ctx := context.Background()
	const day = int64(86400000)
	launchEvent := int64(1627509600000) // login bonus 2 opens (launch), ends 2021-09-08
	users.user.LoginBonus.LatestRewardReceiveDatetime = 0

	setClock(t, launchEvent+day)
	gifts := len(users.user.Gifts.NotReceived)
	if _, err := srv.ReceiveStamp(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	card, ok := users.user.Ext.EventLoginBonuses[2]
	if !ok || card.CurrentStampNumber != 1 {
		t.Fatalf("event card 2: %+v %v (cards %v)", card, ok, users.user.Ext.EventLoginBonuses)
	}
	if len(users.user.Gifts.NotReceived) < gifts+2 {
		t.Fatalf("gifts %d -> %d, want the everyday stamp and the event stamp", gifts, len(users.user.Gifts.NotReceived))
	}
	// Same day: nothing more.
	before := len(users.user.Gifts.NotReceived)
	srv.ReceiveStamp(ctx, &emptypb.Empty{})
	if len(users.user.Gifts.NotReceived) != before || users.user.Ext.EventLoginBonuses[2].CurrentStampNumber != 1 {
		t.Fatal("stamped twice in one day")
	}
	// Next day: the second stamp.
	setClock(t, launchEvent+2*day)
	srv.ReceiveStamp(ctx, &emptypb.Empty{})
	if users.user.Ext.EventLoginBonuses[2].CurrentStampNumber != 2 {
		t.Fatalf("day 2 stamp: %+v", users.user.Ext.EventLoginBonuses[2])
	}
	// The game is sent both cards.
	if rows := userdata.ProjectTables(users.user, []string{"IUserLoginBonus"})["IUserLoginBonus"]; !strings.Contains(rows, `"loginBonusId":2`) || !strings.Contains(rows, `"loginBonusId":1`) {
		t.Fatalf("IUserLoginBonus: %s", rows)
	}
}

func TestEventLoginBonusesNeedTheCalendar(t *testing.T) {
	_, users := harness(t)
	if open := openEventLoginBonuses(&users.user, 1627509600000+86400000); len(open) != 0 {
		t.Fatalf("%d dated cards open without the Original calendar", len(open))
	}
}

// Game days the calendar skips count as days played; real days away do not.
// Card 9 (global) is open 11-17 August 2021 with seven stamps.
func TestEventLoginBonusesCatchUpSkippedDays(t *testing.T) {
	holder, _ := harness(t)
	if japaneseMaster(t) {
		t.Skip("Global's dates; the Japanese master has its own")
	}
	catalog := holder.Get().LoginBonus
	const day = int64(86400000)
	august := func(d int) int64 { return time.Date(2021, 8, d, 12, 0, 0, 0, time.UTC).UnixMilli() }
	real0 := time.Date(2026, 12, 1, 12, 0, 0, 0, time.UTC).UnixMilli()
	defer gametime.SetCalendar(nil)
	defer func(f func() int64) { realMillis = f }(realMillis)

	// login is a login bonus at game time game and real time real, after
	// one on 3 or 10 August at real0; it returns card 9's stamps.
	login := func(speed float64, lastGame, game, real int64) int32 {
		u := newMemUsers().user
		c := &gametime.Calendar{Loop: 1, LoopStart: gametime.Launch, Speed: speed, JumpMillis: game - real}
		if speed > 1 {
			// Two daily resets in: one week more at each of the next ones.
			c.SpeedSince = gametime.BaseStartOfDay(real0) - 2*day
			c.JumpMillis = lastGame - real0 - c.AutoWeeks(real0)*7*day
		}
		gametime.SetCalendar(c)
		u.Ext.LoginClock = store.LoginClockState{Game: lastGame, Real: real0, LoopStart: gametime.Launch}
		realMillis = func() int64 { return real }
		stampEventLoginBonuses(catalog, &u, game)
		if u.Ext.LoginClock.Game != game || u.Ext.LoginClock.Real != real {
			t.Fatalf("login clock not kept: %+v", u.Ext.LoginClock)
		}
		return u.Ext.EventLoginBonuses[9].CurrentStampNumber
	}

	// 7 weeks a week, played every day: from 10 August, the next day's reset
	// moves the clock a day and a week to 18 August. Card 9 has ended, but
	// it was open on seven of the skipped days: a full card.
	if got := login(7, august(10), august(18), real0+day); got != 7 {
		t.Errorf("7x, next real day: card 9 has %d stamps, want 7", got)
	}
	// Away two real days at 7 weeks a week: the clock stood on 11 August
	// (the first reset), a day not played; 12-17 August were skipped.
	if got := login(7, august(3), august(19), real0+2*day); got != 6 {
		t.Errorf("7x, two real days: card 9 has %d stamps, want 6", got)
	}
	// Next week, the same real day: 11-16 August skipped, 17 August today.
	if got := login(1, august(10), august(17), real0+time.Hour.Milliseconds()); got != 7 {
		t.Errorf("Next week: card 9 has %d stamps, want 7", got)
	}
	// Away nine real days at speed 1, then Next week on the tenth: 4-12
	// August were days not played; the week jumped (13-19) leaves card 9
	// its last five days.
	if got := login(1, august(3), august(20), real0+10*day); got != 5 {
		t.Errorf("away, then Next week: card 9 has %d stamps, want 5", got)
	}
	// Real days away at speed 1: only today's stamp.
	if got := login(1, august(10), august(15), real0+5*day); got != 1 {
		t.Errorf("away five real days: card 9 has %d stamps, want 1", got)
	}
}

func TestEventLoginBonusesCatchUpNeedsTheSameCalendar(t *testing.T) {
	_, users := harness(t)
	const day = int64(86400000)
	real := time.Date(2026, 12, 1, 12, 0, 0, 0, time.UTC).UnixMilli()
	c := &gametime.Calendar{Loop: 1, LoopStart: gametime.Launch, Speed: 1}
	last := store.LoginClockState{Game: real, Real: real, LoopStart: c.LoopStart}
	if got := len(calendarSkippedDays(c, last, real, real+7*day)); got != 6 {
		t.Fatalf("a week jumped: %d days skipped, want 6", got)
	}
	// The next loop carries on.
	next := *c
	next.LoopStart += gametime.LoopWeeks * 7 * day
	if got := len(calendarSkippedDays(&next, last, real, real+7*day)); got != 6 {
		t.Fatalf("next loop: %d days skipped, want 6", got)
	}
	// Another calendar, a first login, a clock that went back: nothing.
	other := *c
	other.LoopStart += 7 * day
	for name, skipped := range map[string][]int64{
		"other calendar": calendarSkippedDays(&other, last, real, real+7*day),
		"first login":    calendarSkippedDays(c, store.LoginClockState{}, real, real+7*day),
		"clock back":     calendarSkippedDays(c, last, real+day, real-7*day),
	} {
		if len(skipped) != 0 {
			t.Errorf("%s: %d days skipped", name, len(skipped))
		}
	}
	// With the calendar off nothing is stamped and the clock is forgotten.
	gametime.SetCalendar(nil)
	users.user.Ext.LoginClock = last
	stampEventLoginBonuses(nil, &users.user, real)
	if users.user.Ext.LoginClock != (store.LoginClockState{}) || len(users.user.Ext.EventLoginBonuses) != 0 {
		t.Fatalf("calendar off: %+v %v", users.user.Ext.LoginClock, users.user.Ext.EventLoginBonuses)
	}
}
