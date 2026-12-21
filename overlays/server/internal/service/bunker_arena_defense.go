package service

import (
	"log"
	"math/rand/v2"
	"sort"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"

	"google.golang.org/protobuf/types/known/timestamppb"
)

// Bunker: the bots attack each player's defence deck between Arena visits, as
// players did in the original game (Bunker's offline Arena did the same). An
// attack comes every defenseEvery, at most defensePerVisit of them per visit;
// the attacker is a bot near the player's points, and the defence holds
// better against weaker attackers. Points change as upstream's settlement
// says for a defender (pvp.Settle).
const (
	defenseEvery    = int64(90 * time.Minute / time.Millisecond)
	defensePerVisit = 8
)

func (s *PvpServiceServer) botAttacks(userId int64, state arenaState) error {
	attacks, ok := s.clock.arena.(store.PvpBotAttacks)
	if !ok || !state.active {
		return nil
	}
	entry, found, err := s.arena.PvpEntry(state.season.PvpSeasonId, userId)
	if err != nil || !found {
		return err
	}
	user, err := s.users.LoadUser(userId)
	if err != nil {
		return err
	}
	now := state.nowMillis
	checked := user.Ext.Pvp.DefenseChecked
	_, hasDefense := pvp.DefenseDeck(user)
	if !hasDefense || checked == 0 || checked > now {
		_, err := s.users.UpdateUser(userId, func(u *store.UserState) { u.Ext.Pvp.DefenseChecked = now })
		return err
	}
	n := (now - checked) / defenseEvery
	if n <= 0 {
		return nil
	}
	start := checked
	if n > defensePerVisit {
		start, n = now-defensePerVisit*defenseEvery, defensePerVisit
	}

	rng := rand.New(rand.NewPCG(uint64(userId), uint64(checked)))
	point := entry.PvpPoint
	var played []store.PvpBotAttack
	for i := int64(1); i <= n; i++ {
		target := max(0, point+rng.Int32N(4000)-2000)
		candidates, err := s.arena.PvpBotCandidates(state.season.PvpSeasonId, store.PvpPointRange{Lower: target - 500, Upper: target + 500}, nil, 5)
		if err != nil {
			return err
		}
		if len(candidates) == 0 {
			break
		}
		sort.Slice(candidates, func(a, b int) bool {
			return abs32(candidates[a].PvpPoint-target) < abs32(candidates[b].PvpPoint-target)
		})
		attacker := candidates[0]
		bot, ok, err := s.arena.PvpBot(attacker.BotId)
		if err != nil {
			return err
		}
		if !ok {
			continue
		}
		strength := max(0.8, min(1.25, 1+float64(attacker.PvpPoint-point)/20000))
		defended := rng.Float64() < max(0.15, min(0.85, 0.55-(strength-1)*1.5))
		played = append(played, store.PvpBotAttack{
			BotId: attacker.BotId, FinishedAt: start + i*defenseEvery, AttackerWon: !defended,
			AttackerPoint: attacker.PvpPoint, AttackerRank: attacker.Rank,
			AttackerDeckPower: bot.DeckPower, AttackerCostumeIds: bot.CostumeIds,
		})
		_, point = settleAttack(attacker.PvpPoint, point, !defended)
	}
	if len(played) > 0 {
		if err := attacks.RecordPvpBotAttacks(state.season.PvpSeasonId, userId, played, settleAttack); err != nil {
			return err
		}
		log.Printf("[Arena] %d bot attack(s) on user %d's defence deck", len(played), userId)
	}
	_, err = s.users.UpdateUser(userId, func(u *store.UserState) { u.Ext.Pvp.DefenseChecked = start + n*defenseEvery })
	return err
}

func abs32(v int32) int32 { return max(v, -v) }

// withBotAttacks adds the bots' attacks to a defence log, newest first.
func (s *PvpServiceServer) withBotAttacks(logs []*pb.BattleLog, userId int64, state arenaState) ([]*pb.BattleLog, error) {
	attacks, ok := s.clock.arena.(store.PvpBotAttacks)
	if !ok {
		return logs, nil
	}
	rows, err := attacks.PvpBotAttackLog(userId, state.season.PvpSeasonId, battleLogSize)
	if err != nil {
		return nil, err
	}
	for _, a := range rows {
		// Read directly, not through describeBot: a bot whose ladder Deck
		// Builder replaced still names its attacks.
		bot, ok, err := s.arena.PvpBot(a.BotId)
		if err != nil {
			return nil, err
		}
		if !ok {
			continue
		}
		logs = append(logs, &pb.BattleLog{
			PlayerId:           bot.BotId,
			Name:               bot.Name,
			PvpPoint:           a.AttackerPoint,
			DeckPower:          a.AttackerDeckPower,
			DeckCostumeId:      a.AttackerCostumeIds,
			IsVictory:          !a.AttackerWon,
			BattleDatetime:     timestamppb.New(time.UnixMilli(a.FinishedAt)),
			FluctuatedPvpPoint: a.DefenderAfterPoint - a.DefenderBeforePoint,
			Rank:               a.AttackerRank,
		})
	}
	sort.SliceStable(logs, func(i, j int) bool { return logs[i].BattleDatetime.AsTime().After(logs[j].BattleDatetime.AsTime()) })
	if len(logs) > battleLogSize {
		logs = logs[:battleLogSize]
	}
	return logs, nil
}
