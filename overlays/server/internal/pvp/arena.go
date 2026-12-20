package pvp

import (
	"errors"
	"math/rand/v2"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

const (
	logLimit       = 20
	weeklyLimit    = 10
	defenseEvery   = 90 * 60 * 1000 // a computer player attacks the defense deck every 90 minutes
	defensePerSync = 8              // at most this many while the player was away
)

// Sync brings the player's Arena up to now: a new season starts at its
// starting points (seasonStartPoint, by when in the season the player first
// comes; an imported account's first from its own), a new week records last week's result, defense battles since the
// last visit are played out. ok is false when no season is open.
func (c *Catalog) Sync(u *store.UserState, now int64) (season masterdata.EntityMPvpSeason, ladder *Ladder, ok bool) {
	season, ok = c.Season(now)
	if !ok {
		return season, nil, false
	}
	p := &u.Ext.Pvp
	ladder = c.Ladder(season.PvpSeasonId)
	if p.SeasonId != season.PvpSeasonId {
		result, earlier, imported := p.SeasonResult, p.EarlierSeasonResults, *p
		if p.SeasonId != 0 {
			// The season ended (with the Original calendar): its last week
			// and its final rank count on that season's ladder. Seasons
			// skipped in between give nothing, as the player had no points.
			old := c.Ladder(p.SeasonId)
			c.closeWeek(p, old)
			if tookPart(p) {
				// An earlier ended season not claimed yet stays due.
				if result != nil {
					earlier = append(earlier, *result)
				}
				result = &store.PvpWeeklyResult{WeekVersion: p.WeekVersion, SeasonId: p.SeasonId, FinalPoint: p.Point, FinalRank: old.Rank(p.Point)}
			}
		}
		*p = store.PvpState{
			SeasonId: season.PvpSeasonId, BattlePointMilli: p.BattlePointMilli, BattlePointUpdated: p.BattlePointUpdated,
			DefenseDeckNumber: p.DefenseDeckNumber, DefenseDeckPower: p.DefenseDeckPower,
			Weekly: p.Weekly, RewardWeekVersion: p.RewardWeekVersion, RewardSeasonId: p.RewardSeasonId, SeasonResult: result,
			EarlierSeasonResults: earlier,
		}
		switch {
		case imported.SeasonId == 0 && imported.Point > 0:
			// A save made from an official dump has no season of this server's
			// yet: it starts this one where the account's last week ended
			// (userdump's Convert), with its win streak. Those points were
			// earned, so they count as taking part (StartPoint 0).
			p.Point, p.WinStreak, p.WinStreakUpdated = imported.Point, imported.WinStreak, imported.WinStreakUpdated
		default:
			if imported.SeasonId == 0 {
				p.WinStreak, p.WinStreakUpdated = imported.WinStreak, imported.WinStreakUpdated
			}
			p.Point = seasonStartPoint(u, season, gametime.WeeklyVersion(now) > c.SeasonFirstWeek(now))
			p.StartPoint = p.Point
		}
		p.LatestVersion = now
	}
	if p.BattlePointUpdated == 0 {
		p.BattlePointMilli, p.BattlePointUpdated = c.MaxBattlePoint*1000, now
	}
	ensureArenaDeck(u, now)
	c.simulateDefense(u, ladder, now)
	week := gametime.WeeklyVersion(now) // Monday 00:00 GMT-8
	if p.WeekVersion == 0 {
		p.WeekVersion = week
	} else if p.WeekVersion < week {
		c.closeWeek(p, ladder)
		p.WeekVersion = week
		p.LatestVersion = now
	}
	// Season rank rewards are received up to the current season, unless an
	// ended season's reward is still to be paid.
	if p.SeasonResult == nil {
		p.RewardSeasonId = season.PvpSeasonId
	}
	if rank := ladder.Rank(p.Point); p.MaxSeasonRank == 0 || rank < p.MaxSeasonRank {
		p.MaxSeasonRank = rank
	}
	return season, ladder, true
}

// ensureArenaDeck gives a player without Arena decks one, a copy of quest
// deck 1, and makes it the defense deck. The game's opponent screen hangs
// when there is no Arena deck to select.
func ensureArenaDeck(u *store.UserState, now int64) {
	for k, d := range u.Decks {
		if k.DeckType == model.DeckTypePvp && d.UserDeckCharacterUuid01 != "" {
			return
		}
	}
	slots := store.ReadDeckSlots(u, model.DeckTypeQuest, 1)
	if slots == nil {
		return
	}
	store.ApplyDeckReplacement(u, model.DeckTypePvp, 1, slots, now)
	from, to := store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: 1}
	deck := u.Decks[to]
	deck.Name, deck.Power = u.Decks[from].Name, u.Decks[from].Power
	u.Decks[to] = deck
	p := &u.Ext.Pvp
	if p.DefenseDeckNumber == 0 {
		p.DefenseDeckNumber, p.DefenseDeckPower, p.DefenseChecked = 1, deck.Power, now
	}
}

// tookPart is whether the player's points moved from the season's start
// (battles, defense, set_arena_points, an import) or they battled.
func tookPart(p *store.PvpState) bool {
	return p.Point != p.StartPoint || p.Season.AttackWins+p.Season.AttackLosses > 0
}

// closeWeek records the week's result if the player took part.
func (c *Catalog) closeWeek(p *store.PvpState, ladder *Ladder) {
	played := tookPart(p)
	for _, l := range p.AttackLog {
		if l.Datetime >= p.WeekVersion {
			played = true
		}
	}
	if !played {
		return
	}
	group := int32(1)
	if s, ok := c.seasonById(p.SeasonId); ok {
		group = c.GroupId(s)
	}
	result := store.PvpWeeklyResult{
		WeekVersion: p.WeekVersion, SeasonId: p.SeasonId, GroupId: group,
		FinalPoint: p.Point, FinalRank: ladder.Rank(p.Point),
	}
	// A season that ends mid-week (the first start after updating, or a
	// calendar change) already recorded this week; the game keeps one result
	// per week, so the week's end replaces it.
	if n := len(p.Weekly); n > 0 && p.Weekly[n-1].WeekVersion == result.WeekVersion {
		p.Weekly[n-1] = result
		return
	}
	p.Weekly = append(p.Weekly, result)
	if len(p.Weekly) > weeklyLimit {
		p.Weekly = p.Weekly[len(p.Weekly)-weeklyLimit:]
	}
}

// BattlePointMilli is the player's battle points now, in thousandths.
func (c *Catalog) BattlePointMilli(p *store.PvpState, now int64) int32 {
	full := c.MaxBattlePoint * 1000
	if p.BattlePointUpdated == 0 {
		return full
	}
	if p.BattlePointMilli >= full {
		return p.BattlePointMilli
	}
	gained := (now - p.BattlePointUpdated) / int64(c.RecoverySecond)
	return int32(min(int64(full), int64(p.BattlePointMilli)+gained))
}

// Spend takes battle points; false (and nothing taken) if there are too few.
func (c *Catalog) Spend(p *store.PvpState, cost int32, now int64) bool {
	cur := c.BattlePointMilli(p, now)
	if cur < cost*1000 {
		return false
	}
	p.BattlePointMilli = cur - cost*1000
	p.BattlePointUpdated = now
	p.LatestVersion = now
	return true
}

// Recover adds battle points from an item (valueType 1: points, 2: per mille
// of the maximum), count times. Like stamina items, it can go above the maximum.
func (c *Catalog) Recover(p *store.PvpState, valueType, value, count int32, now int64) {
	milli := int32(0)
	switch valueType {
	case model.EffectValueFixed:
		milli = value * 1000
	case model.EffectValuePermil:
		milli = value * c.MaxBattlePoint
	}
	if milli <= 0 || count <= 0 {
		return
	}
	p.BattlePointMilli = c.BattlePointMilli(p, now) + milli*count
	p.BattlePointUpdated = now
	p.LatestVersion = now
}

// Match offers three computer players: one with fewer points, one about even, one with more.
func (c *Catalog) Match(p *store.PvpState, ladder *Ladder, r *rand.Rand) {
	skip := map[int64]bool{}
	var out []int64
	for _, offset := range []int32{-(300 + r.Int32N(1200)), r.Int32N(600) - 300, 300 + r.Int32N(1200)} {
		cpu, ok := ladder.Near(max(0, p.Point+offset), skip, r)
		if !ok {
			continue
		}
		skip[cpu.PlayerId] = true
		out = append(out, cpu.PlayerId)
	}
	p.Matching = out
}

func clamp(v, lo, hi int32) int32 { return max(lo, min(hi, v)) }

// AttackDelta is the player's point change for a battle they started (Settle).
func AttackDelta(me, opp int32, win bool) int32 {
	return Settle(me, opp, win).AttackerChange
}

// DefenseDelta is the player's point change when a computer player attacks them.
func DefenseDelta(me, attacker int32, defended bool) int32 {
	diff := attacker - me
	if defended {
		return clamp(30+diff/60, 10, 60)
	}
	return -clamp(40-diff/80, 15, 70)
}

func pushLog(logs []store.PvpLog, l store.PvpLog) []store.PvpLog {
	logs = append([]store.PvpLog{l}, logs...)
	if len(logs) > logLimit {
		logs = logs[:logLimit]
	}
	return logs
}

// simulateDefense plays the computer players' attacks on the defense deck
// since the last visit. The defense deck holds better against weaker attackers.
func (c *Catalog) simulateDefense(u *store.UserState, ladder *Ladder, now int64) {
	p := &u.Ext.Pvp
	if p.DefenseDeckNumber == 0 || p.DefenseChecked == 0 {
		p.DefenseChecked = now
		return
	}
	n := (now - p.DefenseChecked) / defenseEvery
	if n <= 0 {
		return
	}
	profile := c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: p.DefenseDeckNumber})
	table, quality := tableForProfile(u, profile)
	start := p.DefenseChecked
	if n > defensePerSync {
		start = now - defensePerSync*defenseEvery
		n = defensePerSync
	}
	r := rand.New(rand.NewPCG(uint64(u.UserId), uint64(p.DefenseChecked)))
	for i := int64(1); i <= n; i++ {
		attacker, ok := ladder.Near(max(0, p.Point+r.Int32N(4000)-2000), nil, r)
		if !ok {
			break
		}
		strength := Strength(attacker.Point, p.Point)
		odds := 0.55 - (strength-1)*1.5
		defended := r.Float64() < max(0.15, min(0.85, odds))
		delta := DefenseDelta(p.Point, attacker.Point, defended)
		p.Point = max(0, p.Point+delta)
		if defended {
			p.Season.DefenseWins++
		} else {
			p.Season.DefenseLosses++
		}
		p.Season.DefensePoint += delta
		p.DefenseLog = pushLog(p.DefenseLog, store.PvpLog{
			PlayerId: attacker.PlayerId, Point: attacker.Point, Victory: defended,
			Deck:     BattleDeck(c.dressFor(table, ladder, attacker, quality, p), profile, strength),
			Datetime: start + i*defenseEvery, Fluctuation: delta,
		})
	}
	p.DefenseChecked = start + n*defenseEvery
	p.LatestVersion = now
}

// BattleDeck records the opponent as faced, before the viewer's points or deck change.
func BattleDeck(cpu CPU, profile Profile, strength float64) store.PvpBattleDeck {
	return store.PvpBattleDeck{Power: DeckPower(profile, strength), Costumes: cpu.Costumes}
}

// Result is the outcome of a battle the player started.
type Result struct {
	BeforePoint, BeforeRank, AfterPoint, AfterRank int32
	OneMatchRewardId, GradeGroupId                 int32
	Rewards                                        []Reward
}

// ErrNotEnoughBattlePoints: a battle needs BattleCost battle points.
var ErrNotEnoughBattlePoints = errors.New("not enough battle points")

// Start begins a battle against cpu with the deck measured as profile. A
// battle started before and never finished counts as a loss first, as in
// the original (upstream's resolveAbandonedBattle). Without the battle
// points nothing more happens and ErrNotEnoughBattlePoints is returned.
func (c *Catalog) Start(u *store.UserState, season masterdata.EntityMPvpSeason, ladder *Ladder, cpu CPU, profile Profile, now int64, r *rand.Rand) error {
	p := &u.Ext.Pvp
	if p.Opponent != 0 {
		if prev, ok := ladder.Get(p.Opponent); ok && sameWeek(p.BattleStarted, now) {
			c.Finish(u, season, ladder, c.Dress(ladder, prev, u), false, now, r)
		}
		clearBattle(p)
	}
	if !c.Spend(p, c.BattleCost, now) {
		return ErrNotEnoughBattlePoints
	}
	p.BattleDeck = BattleDeck(cpu, profile, Strength(cpu.Point, p.Point))
	p.Opponent, p.BattleStarted = cpu.PlayerId, now
	p.LatestVersion = now
	return nil
}

// sameWeek is whether a battle started at started may still be settled at
// now: not across the weekly reset. Older saves did not record the start.
func sameWeek(started, now int64) bool {
	return started == 0 || gametime.WeeklyVersion(started) == gametime.WeeklyVersion(now)
}

func clearBattle(p *store.PvpState) {
	p.Opponent, p.BattleStarted, p.BattleDeck = 0, 0, store.PvpBattleDeck{}
}

// FinishStarted settles the battle the player started against playerId.
// Without one (never started, finished already, another opponent) ok is
// false and nothing changes. A battle started in an earlier week is void:
// it is cleared and gives no points or rewards (ok true, void true). The
// result then holds the current points and rank.
func (c *Catalog) FinishStarted(u *store.UserState, season masterdata.EntityMPvpSeason, ladder *Ladder, playerId int64, win bool, now int64, r *rand.Rand) (res Result, ok, void bool) {
	p := &u.Ext.Pvp
	cpu, known := ladder.Get(playerId)
	if p.Opponent == 0 || p.Opponent != playerId || !known {
		return c.unchanged(p, season, ladder), false, false
	}
	if !sameWeek(p.BattleStarted, now) {
		clearBattle(p)
		p.LatestVersion = now
		return c.unchanged(p, season, ladder), true, true
	}
	return c.Finish(u, season, ladder, c.Dress(ladder, cpu, u), win, now, r), true, false
}

func (c *Catalog) unchanged(p *store.PvpState, season masterdata.EntityMPvpSeason, ladder *Ladder) Result {
	rank := ladder.Rank(p.Point)
	return Result{BeforePoint: p.Point, BeforeRank: rank, AfterPoint: p.Point, AfterRank: rank, GradeGroupId: season.PvpGradeGroupId}
}

// Finish records a battle against a computer player and picks the win reward
// of the player's grade.
func (c *Catalog) Finish(u *store.UserState, season masterdata.EntityMPvpSeason, ladder *Ladder, cpu CPU, win bool, now int64, r *rand.Rand) Result {
	p := &u.Ext.Pvp
	res := Result{BeforePoint: p.Point, BeforeRank: ladder.Rank(p.Point), GradeGroupId: season.PvpGradeGroupId}
	delta := AttackDelta(p.Point, cpu.Point, win)
	if win {
		grade := c.Grade(season, p.Point)
		res.OneMatchRewardId = c.pickOneMatch(grade.PvpGradeOneMatchRewardGroupId, r)
		res.Rewards = c.rewardList(c.oneMatchIds[res.OneMatchRewardId])
		p.WinStreak++
		p.Season.AttackWins++
	} else {
		p.WinStreak = 0
		p.Season.AttackLosses++
	}
	p.WinStreakUpdated = now
	p.Point = max(0, p.Point+delta)
	p.Season.AttackPoint += delta
	deck := p.BattleDeck
	if p.Opponent != cpu.PlayerId || deck.Power == 0 {
		// A battle started on an older save has no recorded attack deck.
		profile := c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: max(1, p.DefenseDeckNumber)})
		deck = BattleDeck(cpu, profile, Strength(cpu.Point, res.BeforePoint))
	}
	p.AttackLog = pushLog(p.AttackLog, store.PvpLog{
		PlayerId: cpu.PlayerId, Point: cpu.Point, Victory: win, Datetime: now, Fluctuation: delta, Deck: deck,
	})
	clearBattle(p)
	p.LatestVersion = now
	res.AfterPoint, res.AfterRank = p.Point, ladder.Rank(p.Point)
	if p.MaxSeasonRank == 0 || res.AfterRank < p.MaxSeasonRank {
		p.MaxSeasonRank = res.AfterRank
	}
	return res
}

func (c *Catalog) pickOneMatch(group int32, r *rand.Rand) int32 {
	rows := c.oneMatch[group]
	var total int32
	for _, x := range rows {
		total += x.Weight
	}
	if total <= 0 {
		return 0
	}
	roll := r.Int32N(total)
	for _, x := range rows {
		if roll < x.Weight {
			return x.PvpGradeOneMatchRewardId
		}
		roll -= x.Weight
	}
	return 0
}

// WeeklyRewards are the rewards for a past week: by the grade reached and by rank.
type WeeklyRewards struct {
	Result                      store.PvpWeeklyResult
	GradeRewardGroup, RankGroup int32
	Rewards                     []Reward
}

// SeasonRewards are the rank rewards of an ended season.
type SeasonRewards struct {
	Result    store.PvpWeeklyResult
	RankGroup int32
	Rewards   []Reward
}

// PendingSeason is the ended season whose rank reward the player has not received.
func (c *Catalog) PendingSeason(p *store.PvpState) (SeasonRewards, bool) {
	if p.SeasonResult == nil {
		return SeasonRewards{}, false
	}
	season, ok := c.seasonById(p.SeasonResult.SeasonId)
	if !ok {
		return SeasonRewards{}, false
	}
	sr := SeasonRewards{Result: *p.SeasonResult, RankGroup: c.seasonRankGroup(season, p.SeasonResult.FinalRank)}
	sr.Rewards = c.rewardList(c.seasonRank[sr.RankGroup])
	return sr, true
}

// ClaimSeasons takes every ended season's rank rewards still due, and marks
// them received. shown is the last season, for the game's report; rewards
// also holds the earlier ones (two seasons ended with no claim between).
func (c *Catalog) ClaimSeasons(p *store.PvpState) (shown SeasonRewards, rewards []Reward, ok bool) {
	for _, s := range c.PendingEarlierSeasons(p) {
		rewards = append(rewards, s.Rewards...)
	}
	p.EarlierSeasonResults = nil
	if shown, ok = c.PendingSeason(p); ok {
		rewards = append(rewards, shown.Rewards...)
		p.SeasonResult = nil
		p.RewardSeasonId = p.SeasonId
	}
	return shown, rewards, ok
}

// PendingEarlierSeasons are the ended seasons before PendingSeason's whose
// rank rewards the player has not received, oldest first.
func (c *Catalog) PendingEarlierSeasons(p *store.PvpState) []SeasonRewards {
	var out []SeasonRewards
	for _, r := range p.EarlierSeasonResults {
		season, ok := c.seasonById(r.SeasonId)
		if !ok {
			continue
		}
		sr := SeasonRewards{Result: r, RankGroup: c.seasonRankGroup(season, r.FinalRank)}
		sr.Rewards = c.rewardList(c.seasonRank[sr.RankGroup])
		out = append(out, sr)
	}
	return out
}

// PendingWeekly lists the weeks whose rewards the player has not received, oldest first.
func (c *Catalog) PendingWeekly(p *store.PvpState) []WeeklyRewards {
	var out []WeeklyRewards
	for _, w := range p.Weekly {
		if w.WeekVersion <= p.RewardWeekVersion {
			continue
		}
		season, ok := c.seasonById(w.SeasonId)
		if !ok {
			continue
		}
		wr := WeeklyRewards{Result: w}
		wr.GradeRewardGroup = c.Grade(season, w.FinalPoint).PvpGradeWeeklyRewardGroupId
		wr.RankGroup = c.weeklyRankGroup(season, w.FinalRank)
		wr.Rewards = append(c.rewardList(c.weeklyGrade[wr.GradeRewardGroup]), c.rewardList(c.weeklyRank[wr.RankGroup])...)
		out = append(out, wr)
	}
	return out
}
