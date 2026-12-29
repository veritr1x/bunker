package service

import (
	"log"
	"sort"
	"time"

	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Dated login bonuses. Besides the everyday stamp card (login bonus 1, kept
// in UserState.LoginBonus), the game data has over a hundred dated cards for
// events and anniversaries (m_login_bonus with start and end dates). Each one
// open today gets one stamp per game day until its card is full; its reward
// goes to the gift box like the everyday one. The conditional cards stay
// out of rotation. Welcome Back (24) uses the player's returning status.
//
// Only with the Original calendar: with everything open, the patched game
// data keeps every card open forever, which would stamp all of them each day.
//
// Days the calendar skips count as days played. A faster speed adds whole
// weeks at each daily reset, and Next day, Next week and Jump move the clock
// on, so at 7 weeks a week a seven-day card would end after one or two
// stamps. At each login the dated cards also get the stamps of the game days
// the calendar skipped since the last login while they were open, ended
// cards too, up to the card's length. Real days away still cost their stamp,
// as in the original game: see calendarSkippedDays.

var loginBonuses = bunkercache.Value(func() []masterdata.EntityMLoginBonus {
	rows := table[masterdata.EntityMLoginBonus]("m_login_bonus")
	sort.Slice(rows, func(i, j int) bool { return rows[i].LoginBonusId < rows[j].LoginBonusId })
	return rows
})

// openEventLoginBonuses are the dated cards that take a stamp at now.
func openEventLoginBonuses(u *store.UserState, now int64) []masterdata.EntityMLoginBonus {
	if gametime.CurrentCalendar() == nil {
		return nil
	}
	var out []masterdata.EntityMLoginBonus
	for _, b := range loginBonuses() {
		end := min(b.EndDatetime, b.StampReceiveEndDatetime)
		everyday := b.LoginBonusId == u.LoginBonus.LoginBonusId || b.EndDatetime >= neverEnds
		if everyday || b.LoginBonusStartConditionId != 0 || now < b.StartDatetime || now >= end {
			continue
		}
		out = append(out, b)
	}
	return out
}

// realMillis is the real time; tests set it.
var realMillis = func() int64 { return time.Now().UnixMilli() }

// stampEventLoginBonuses stamps each open dated card once for the game day,
// after the stamps of the days the calendar skipped since the last login.
func stampEventLoginBonuses(catalog *masterdata.LoginBonusCatalog, u *store.UserState, now int64) {
	// Both natural and manual returns use the same five-stamp card. A
	// second return can finish it, but cannot pay for a stamp twice.
	back := u.ComebackCampaign
	if back.ComebackCampaignId == 2 && back.ComebackDatetime > 0 && now >= back.ComebackDatetime &&
		now-back.ComebackDatetime < int64(7*24*time.Hour/time.Millisecond) {
		st := eventCard(u, 24)
		if st.CurrentStampNumber < 5 && st.LatestRewardReceiveDatetime < gametime.StartOfDay(now) {
			stampEventCard(catalog, u, st, now, now, "")
		}
	}
	c := gametime.CurrentCalendar()
	if c == nil {
		u.Ext.LoginClock = store.LoginClockState{}
		return
	}
	real := realMillis()
	catchUpEventLoginBonuses(catalog, u, calendarSkippedDays(c, u.Ext.LoginClock, real, now), now)
	u.Ext.LoginClock = store.LoginClockState{Game: now, Real: real, LoopStart: c.LoopStart}

	today := gametime.StartOfDay(now)
	for _, b := range openEventLoginBonuses(u, now) {
		st := eventCard(u, b.LoginBonusId)
		if st.LatestRewardReceiveDatetime >= today {
			continue
		}
		stampEventCard(catalog, u, st, now, now, "")
	}
}

// calendarSkippedDays are the game days (their 00:00 GMT-8) between the last
// login and today that the calendar skipped. Of the game days that passed,
// one per real day is a day the clock stood on; those the player did not
// play are the original game's missed days. The others were skipped: the
// count is the game days passed less the real days. Which days the clock
// stood on follows the faster speed's own rule (whole weeks at each daily
// reset since the speed was chosen); what the speed does not explain, a
// jump or an earlier speed, is taken to come last, just before this login
// (Pod Programs is opened before the game). Nothing is skipped on a first
// login, when the clock went back, or on another calendar than the last
// login's (turned off and on again); a new loop carries on from the last.
func calendarSkippedDays(c *gametime.Calendar, last store.LoginClockState, real, now int64) []int64 {
	const day = int64(24 * time.Hour / time.Millisecond)
	if last.Game == 0 || last.Real == 0 || real < last.Real ||
		// The last loop was Global's or this one's length (a Japanese
		// calendar's first Japanese loop follows a Global one).
		(last.LoopStart != c.LoopStart && last.LoopStart+gametime.LoopWeeks*7*day != c.LoopStart &&
			last.LoopStart+c.Weeks()*7*day != c.LoopStart) {
		return nil
	}
	lastDay, today := gametime.BaseStartOfDay(last.Game), gametime.BaseStartOfDay(now)
	realDays := (gametime.BaseStartOfDay(real) - gametime.BaseStartOfDay(last.Real)) / day
	gameDays := (today - lastDay) / day
	skipped := gameDays - realDays
	if skipped <= 0 || gameDays > c.Weeks()*7 {
		return nil
	}
	// The days the clock stood on at each daily reset between the last
	// login's real day and today's.
	stood := map[int64]bool{}
	shift, weeks := last.Game-last.Real, c.AutoWeeks(last.Real)
	for i := int64(1); i < realDays; i++ {
		reset := gametime.BaseStartOfDay(last.Real) + i*day
		stood[gametime.BaseStartOfDay(reset+shift+(c.AutoWeeks(reset)-weeks)*7*day)] = true
	}
	var days []int64
	for d := lastDay + day; d < today; d += day {
		if !stood[d] {
			days = append(days, d)
		}
	}
	if len(days) > int(skipped) {
		days = days[len(days)-int(skipped):]
	}
	return days
}

// catchUpEventLoginBonuses gives each dated card a stamp for every skipped
// day it was open on, ended or not, until it is full.
func catchUpEventLoginBonuses(catalog *masterdata.LoginBonusCatalog, u *store.UserState, skipped []int64, now int64) {
	if len(skipped) == 0 {
		return
	}
	const day = int64(24 * time.Hour / time.Millisecond)
	for _, b := range loginBonuses() {
		end := min(b.EndDatetime, b.StampReceiveEndDatetime)
		if b.LoginBonusId == u.LoginBonus.LoginBonusId || b.EndDatetime >= neverEnds || b.LoginBonusStartConditionId != 0 ||
			b.StartDatetime >= skipped[len(skipped)-1]+day || end <= skipped[0] {
			continue
		}
		st := eventCard(u, b.LoginBonusId)
		for _, d := range skipped {
			if d+day <= b.StartDatetime || d >= end || d <= st.LatestRewardReceiveDatetime {
				continue
			}
			var ok bool
			if st, ok = stampEventCard(catalog, u, st, d, now, " for a skipped day"); !ok {
				break
			}
		}
	}
}

func eventCard(u *store.UserState, id int32) store.UserLoginBonusState {
	if st, ok := u.Ext.EventLoginBonuses[id]; ok {
		return st
	}
	return store.UserLoginBonusState{LoginBonusId: id, CurrentPageNumber: 1}
}

// stampEventCard stamps the card for the game day of day; the reward goes to
// the gift box at now. It reports false when the card is full.
func stampEventCard(catalog *masterdata.LoginBonusCatalog, u *store.UserState, st store.UserLoginBonusState, day, now int64, note string) (store.UserLoginBonusState, bool) {
	page, stamp, reward, err := resolveNextStamp(catalog, st)
	if err != nil {
		return st, false
	}
	addLoginBonusGift(u, reward, now)
	st.CurrentPageNumber, st.CurrentStampNumber = page, stamp
	st.LatestRewardReceiveDatetime, st.LatestVersion = day, now
	if u.Ext.EventLoginBonuses == nil {
		u.Ext.EventLoginBonuses = map[int32]store.UserLoginBonusState{}
	}
	u.Ext.EventLoginBonuses[st.LoginBonusId] = st
	log.Printf("[LoginBonusService] event bonus %d stamp %d%s: possType=%d possId=%d count=%d (-> gift box)",
		st.LoginBonusId, stamp, note, reward.PossessionType, reward.PossessionId, reward.Count)
	return st, true
}
