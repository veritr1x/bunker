package pvp

import (
	"errors"
	"math/rand/v2"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Upstream Lunar Tear's TestSettle cases.
func TestSettle(t *testing.T) {
	tests := []struct {
		name                                   string
		attacker, opponent                     int32
		attackerWon                            bool
		wantAttackerChange, wantOpponentChange int32
	}{
		{"even match win", 20000, 20000, true, 204, -204},
		{"even match loss", 20000, 20000, false, -204, 204},
		{"a gap of 300 pays no step", 20000, 20300, true, 204, -204},
		{"a gap just below one step", 20000, 20311, true, 204, -204},
		{"a gap of one step", 20000, 20312, true, 216, -216},
		{"a gap of 1,248 pays four steps", 20000, 21248, true, 252, -252},
		{"a negative gap truncates toward zero", 20000, 19689, true, 204, -204},
		{"a negative step", 20000, 19688, true, 192, -192},
		{"a loss against a stronger opponent is cheaper", 20000, 20312, false, -192, 192},
		{"a loss against a weaker opponent costs more", 20600, 20000, false, -216, 216},
		{"a win far above the old cap", 20000, 23432, true, 336, -336},
		{"a win has a floor of 12", 40000, 20000, true, 12, -12},
		{"a loss has a floor of 12", 20000, 40000, false, -12, 12},
		{"nobody goes below zero", 100, 100, false, -100, 204},
	}
	for _, tt := range tests {
		got := Settle(tt.attacker, tt.opponent, tt.attackerWon)
		want := Settlement{
			AttackerPoints: tt.attacker + tt.wantAttackerChange, AttackerChange: tt.wantAttackerChange,
			OpponentPoints: tt.opponent + tt.wantOpponentChange, OpponentChange: tt.wantOpponentChange,
		}
		if got != want {
			t.Errorf("%s: Settle = %+v, want %+v", tt.name, got, want)
		}
		if d := AttackDelta(tt.attacker, tt.opponent, tt.attackerWon); d != tt.wantAttackerChange {
			t.Errorf("%s: AttackDelta = %d, want %d", tt.name, d, tt.wantAttackerChange)
		}
	}
}

func TestSeasonStartPoints(t *testing.T) {
	for force, want := range map[int32]int32{0: 18000, 119999: 18000, 120000: 22000, 219999: 22000, 220000: 29000, 319999: 29000, 320000: 36000} {
		if got := SeasonStartPoints(force); got != want {
			t.Errorf("SeasonStartPoints(%d) = %d, want %d", force, got, want)
		}
	}
}

// The ladder follows upstream's anchors and blocks.
func TestLadderShape(t *testing.T) {
	c := pointsCatalog(0, 1)
	l := c.Ladder(7)
	if l.Size() != 4000 {
		t.Fatalf("size %d", l.Size())
	}
	top := l.Ranked(1, 1, 0)[0].CPU.Point
	if top > 55008 || top < 55008-36 {
		t.Errorf("rank 1 has %d points", top)
	}
	at := func(rank int) int32 { return l.points[rank-1] }
	if p := at(950); p > 36192 || p < 36192-36 {
		t.Errorf("rank 950 has %d points", p)
	}
	for rank, want := range map[int]int32{951: 36000, 2000: 36000, 2001: 29000, 2800: 29000, 2801: 22000, 3500: 22000, 3501: 18000, 4000: 18000} {
		if p := at(rank); p != want {
			t.Errorf("rank %d has %d points, want %d", rank, p, want)
		}
	}
	for i := 1; i < len(l.points); i++ {
		if l.points[i] > l.points[i-1] || i < 950 && l.points[i]%12 != 0 {
			t.Fatalf("points out of order or off the step at %d: %d after %d", i, l.points[i], l.points[i-1])
		}
	}
	// Ids are not ranked in order: the first slots (story friends) are spread out.
	ordered := true
	for i := 1; i < 20; i++ {
		ordered = ordered && l.cpus[i].Point <= l.cpus[i-1].Point
	}
	if ordered {
		t.Error("ladder slots ranked by id")
	}
}

func arenaDeckUser(power int32) *store.UserState {
	u := &store.UserState{UserId: 1, Decks: map[store.DeckKey]store.DeckState{
		{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}: {Power: power},
	}}
	return u
}

// A group-1 season starts by deck force for players who come in its first
// week, and at 18,000 for later joiners; a group-0 season starts at a flat
// 18,000 and does not carry the last season's points over (Season 017's
// notice; two official saves).
func TestSeasonStartBrackets(t *testing.T) {
	start, now, far := pointsNow()
	group := func(s masterdata.EntityMPvpSeason, g int32) masterdata.EntityMPvpSeason {
		s.PvpInitialPointAdditionGroupId = g
		return s
	}

	c := pointsCatalog(start, far)
	u := arenaDeckUser(250000)
	c.Sync(u, now)
	if p := u.Ext.Pvp; p.Point != FlatStartPoints || p.StartPoint != FlatStartPoints {
		t.Fatalf("group-0 season: %d (start %d), want %d", p.Point, p.StartPoint, FlatStartPoints)
	}

	for force, want := range map[int32]int32{100: 18000, 150000: 22000, 250000: 29000, 400000: 36000} {
		c := pointsCatalog(start, far)
		c.seasons[0] = group(c.seasons[0], 1)
		u := arenaDeckUser(force)
		c.Sync(u, now)
		if u.Ext.Pvp.Point != want {
			t.Errorf("group-1 season with force %d: %d points, want %d", force, u.Ext.Pvp.Point, want)
		}
	}

	// Joining a group-1 season in its second week: the flat start.
	c = pointsCatalog(start, far)
	c.seasons[0] = group(c.seasons[0], 1)
	u = arenaDeckUser(400000)
	c.Sync(u, start+8*testDay)
	if p := u.Ext.Pvp; p.Point != FlatStartPoints {
		t.Fatalf("late joiner: %d points, want %d", p.Point, FlatStartPoints)
	}

	// Season 7 ends at 41,000; season 8 (group 1) starts by force; season 9
	// (group 0) starts flat, not at season 8's points.
	c = pointsCatalog(start, far)
	u = arenaDeckUser(350000)
	c.Sync(u, now)
	u.Ext.Pvp.Point = 41000
	c.seasons[0].SeasonEndDatetime = start + 7*testDay
	c.seasons = append(c.seasons, group(testSeason(8, start+7*testDay, start+14*testDay, 4), 1))
	c.Sync(u, start+8*testDay)
	p := &u.Ext.Pvp
	if p.SeasonId != 8 || p.Point != 36000 || p.SeasonResult == nil || p.SeasonResult.FinalPoint != 41000 {
		t.Fatalf("group-1 season after one ended: %+v", p)
	}
	p.Point = 38004
	c.seasons[1].SeasonEndDatetime = start + 14*testDay
	c.seasons = append(c.seasons, testSeason(9, start+14*testDay, far, 4))
	c.Sync(u, start+15*testDay)
	if p.SeasonId != 9 || p.Point != FlatStartPoints || p.StartPoint != FlatStartPoints {
		t.Fatalf("group-0 season after a group-1 one: %+v", p)
	}
}

// Seasons 001-013 reset to 16,500 (the game's launch-era help), Season 014
// on to a flat 18,000; force-based seasons keep their brackets.
func TestUntieredSeasonStartByEra(t *testing.T) {
	u := arenaDeckUser(400000)
	for id, want := range map[int32]int32{202002: 16500, 202014: 16500, 202015: 18000, 202018: 18000, 7: 18000} {
		if got := seasonStartPoint(u, masterdata.EntityMPvpSeason{PvpSeasonId: id}, false); got != want {
			t.Errorf("season %d: %d, want %d", id, got, want)
		}
	}
	tiered := masterdata.EntityMPvpSeason{PvpSeasonId: 202019, PvpInitialPointAdditionGroupId: 1}
	if got := seasonStartPoint(u, tiered, false); got != 36000 {
		t.Errorf("season 018: %d, want 36000", got)
	}
}

// With Bunker's rotation a season's first week is the week its turn began.
func TestSeasonFirstWeekFollowsTheTurn(t *testing.T) {
	start := mondayAt(2026, 11, 2)
	far := start + 400*testDay
	c := &Catalog{seasons: []masterdata.EntityMPvpSeason{testSeason(7, start-50*testDay, far, 4), testSeason(8, start, far, 4)}, ladders: map[int32]*Ladder{}}
	turn := int64(SeasonWeeks * weekMillis)
	for _, at := range []int64{start + testDay, start + turn + 2*testDay, start + 2*turn + 20*testDay} {
		want := start + (at-start)/turn*turn
		if got := c.SeasonFirstWeek(at); got != want {
			t.Errorf("at %d: first week %d, want %d", at, got, want)
		}
	}
}

// A season joined but not played (points still at the start) records no
// weekly or season result.
func TestUnplayedSeasonRecordsNothing(t *testing.T) {
	start, now, far := pointsNow()
	c := pointsCatalog(start, far)
	u := &store.UserState{UserId: 1} // no deck, so no defense battles
	c.Sync(u, now)
	c.Sync(u, now+7*testDay)
	c.seasons[0].SeasonEndDatetime = start + 14*testDay
	c.seasons = append(c.seasons, testSeason(8, start+14*testDay, far, 4))
	c.Sync(u, start+15*testDay)
	if p := u.Ext.Pvp; len(p.Weekly) != 0 || p.SeasonResult != nil || p.SeasonId != 8 {
		t.Fatalf("results for an unplayed season: %+v", p)
	}
}

func battleCatalog(t *testing.T) (*Catalog, *store.UserState, masterdata.EntityMPvpSeason, *Ladder, int64) {
	t.Helper()
	start, now, far := pointsNow()
	c := pointsCatalog(start, far)
	c.MaxBattlePoint, c.BattleCost, c.RefreshCost, c.RecoverySecond = 100, 10, 5, 180
	u := arenaDeckUser(0)
	season, ladder, ok := c.Sync(u, now)
	if !ok {
		t.Fatal("no season")
	}
	return c, u, season, ladder, now
}

func TestFinishNeedsTheStartedBattle(t *testing.T) {
	c, u, season, ladder, now := battleCatalog(t)
	r := rand.New(rand.NewPCG(1, 2))
	cpu, _ := ladder.Get(CpuIdBase + 5)
	p := &u.Ext.Pvp
	before := p.Point

	if res, ok, _ := c.FinishStarted(u, season, ladder, cpu.PlayerId, true, now, r); ok || p.Point != before || res.AfterPoint != before || len(p.AttackLog) != 0 {
		t.Fatalf("finish without start: ok %v %+v", ok, res)
	}
	if err := c.Start(u, season, ladder, cpu, Profile{}, now, r); err != nil {
		t.Fatal(err)
	}
	if _, ok, _ := c.FinishStarted(u, season, ladder, cpu.PlayerId+1, true, now, r); ok || p.Opponent != cpu.PlayerId {
		t.Fatal("finished against another opponent")
	}
	res, ok, void := c.FinishStarted(u, season, ladder, cpu.PlayerId, true, now+60_000, r)
	want := Settle(before, cpu.Point, true).AttackerPoints
	if !ok || void || res.AfterPoint != want || p.Point != want || p.Opponent != 0 || p.BattleStarted != 0 {
		t.Fatalf("finish: ok %v void %v %+v, points %d want %d", ok, void, res, p.Point, want)
	}
	if _, ok, _ := c.FinishStarted(u, season, ladder, cpu.PlayerId, true, now+120_000, r); ok || p.Point != want || len(p.AttackLog) != 1 {
		t.Fatalf("repeated finish settled again: points %d, %d logs", p.Point, len(p.AttackLog))
	}
}

func TestStartNeedsBattlePoints(t *testing.T) {
	c, u, season, ladder, now := battleCatalog(t)
	r := rand.New(rand.NewPCG(1, 2))
	cpu, _ := ladder.Get(CpuIdBase + 5)
	p := &u.Ext.Pvp
	p.BattlePointMilli, p.BattlePointUpdated = 9999, now
	if err := c.Start(u, season, ladder, cpu, Profile{}, now, r); !errors.Is(err, ErrNotEnoughBattlePoints) {
		t.Fatalf("err %v", err)
	}
	if p.Opponent != 0 || p.BattlePointMilli != 9999 {
		t.Fatalf("battle started or points taken: %+v", p)
	}
	p.BattlePointMilli = 10000
	if err := c.Start(u, season, ladder, cpu, Profile{}, now, r); err != nil || p.Opponent != cpu.PlayerId || c.BattlePointMilli(p, now) != 0 {
		t.Fatalf("err %v, %+v", err, p)
	}
}

// A battle started and never finished counts as a loss when the next starts.
func TestAbandonedBattleIsALoss(t *testing.T) {
	c, u, season, ladder, now := battleCatalog(t)
	r := rand.New(rand.NewPCG(1, 2))
	first, _ := ladder.Get(CpuIdBase + 5)
	second, _ := ladder.Get(CpuIdBase + 6)
	p := &u.Ext.Pvp
	before := p.Point
	p.WinStreak = 3
	c.Start(u, season, ladder, first, Profile{}, now, r)
	if err := c.Start(u, season, ladder, second, Profile{}, now+60_000, r); err != nil {
		t.Fatal(err)
	}
	want := Settle(before, first.Point, false).AttackerPoints
	if p.Point != want || p.WinStreak != 0 || p.Season.AttackLosses != 1 || len(p.AttackLog) != 1 || p.AttackLog[0].PlayerId != first.PlayerId || p.Opponent != second.PlayerId {
		t.Fatalf("abandoned battle: points %d want %d, %+v", p.Point, want, p)
	}
}

// A battle started before the weekly reset and finished after it is void.
func TestBattleAcrossTheWeeklyResetIsVoid(t *testing.T) {
	c, u, season, ladder, now := battleCatalog(t)
	r := rand.New(rand.NewPCG(1, 2))
	cpu, _ := ladder.Get(CpuIdBase + 5)
	p := &u.Ext.Pvp
	c.Start(u, season, ladder, cpu, Profile{}, now, r)
	next := now + 7*testDay
	season, ladder, _ = c.Sync(u, next)
	before := p.Point
	res, ok, void := c.FinishStarted(u, season, ladder, cpu.PlayerId, true, next, r)
	if !ok || !void || p.Point != before || res.AfterPoint != before || p.Opponent != 0 || len(p.AttackLog) != 0 || p.WinStreak != 0 {
		t.Fatalf("finish across the reset: ok %v void %v %+v, %+v", ok, void, res, p)
	}
	// Abandoned across the reset: void too, not a loss.
	c.Start(u, season, ladder, cpu, Profile{}, next, r)
	later := next + 7*testDay
	season, ladder, _ = c.Sync(u, later)
	before = p.Point
	other, _ := ladder.Get(CpuIdBase + 6)
	c.Start(u, season, ladder, other, Profile{}, later, r)
	if p.Point != before || len(p.AttackLog) != 0 || p.Opponent != other.PlayerId {
		t.Fatalf("abandoned across the reset: %+v", p)
	}
}

// Older saves recorded no start time: their pending battle can be finished.
func TestOldSavePendingBattleFinishes(t *testing.T) {
	c, u, season, ladder, now := battleCatalog(t)
	cpu, _ := ladder.Get(CpuIdBase + 5)
	u.Ext.Pvp.Opponent = cpu.PlayerId
	if _, ok, void := c.FinishStarted(u, season, ladder, cpu.PlayerId, false, now, rand.New(rand.NewPCG(1, 2))); !ok || void {
		t.Fatalf("ok %v void %v", ok, void)
	}
}
