package service

// The Arena against computer players (see internal/pvp): the PvP service, the
// defense deck, weekly reward claims and Arena info on profiles.

import (
	"context"
	"fmt"
	"log"
	"math/rand/v2"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"

	emptypb "google.golang.org/protobuf/types/known/emptypb"
	"google.golang.org/protobuf/types/known/timestamppb"
)

type PvpServiceServer struct {
	pb.UnimplementedPvpServiceServer
	users    store.UserRepository
	sessions store.SessionRepository
	holder   *runtime.Holder
}

func NewPvpServiceServer(users store.UserRepository, sessions store.SessionRepository, holder *runtime.Holder) *PvpServiceServer {
	return &PvpServiceServer{users: users, sessions: sessions, holder: holder}
}

var errNoArena = fmt.Errorf("the Arena is not available")

// recoverBattlePoints applies an Arena battle point item (items 4001-4005, the
// recovery shop's refill).
func recoverBattlePoints(u *store.UserState, valueType, value, count int32, now int64) {
	if c := pvp.Current(); c != nil {
		c.Recover(&u.Ext.Pvp, valueType, value, count, now)
	}
}

// arena runs fn on the player's synced Arena state inside one save update.
func (s *PvpServiceServer) arena(ctx context.Context, fn func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64)) error {
	c := pvp.Current()
	if c == nil {
		return errNoArena
	}
	now := gametime.NowMillis()
	userId := CurrentUserId(ctx, s.users, s.sessions)
	open := true
	_, err := s.users.UpdateUser(userId, func(u *store.UserState) {
		season, ladder, ok := c.Sync(u, now)
		if !ok {
			open = false
			return
		}
		fn(c, u, season, ladder, now)
	})
	if err != nil {
		return err
	}
	if !open {
		return errNoArena
	}
	return nil
}

func playerRand(u *store.UserState, now int64) *rand.Rand {
	return rand.New(rand.NewPCG(uint64(u.UserId), uint64(now)))
}

func (s *PvpServiceServer) GetTopData(ctx context.Context, _ *emptypb.Empty) (*pb.GetTopDataResponse, error) {
	resp := &pb.GetTopDataResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		p := &u.Ext.Pvp
		resp.CurrentSeasonId, resp.PvpPoint, resp.Rank = season.PvpSeasonId, p.Point, ladder.Rank(p.Point)
	})
	log.Printf("[PvpService] GetTopData: season=%d point=%d rank=%d", resp.CurrentSeasonId, resp.PvpPoint, resp.Rank)
	return resp, err
}

func (s *PvpServiceServer) opponents(c *pvp.Catalog, u *store.UserState, ladder *pvp.Ladder) []*pb.MatchingOpponent {
	p := &u.Ext.Pvp
	profile := c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: max(1, p.DefenseDeckNumber)})
	var out []*pb.MatchingOpponent
	for _, id := range p.Matching {
		cpu, ok := ladder.Get(id)
		if !ok {
			continue
		}
		cpu = c.Dress(ladder, cpu, u) // Deck Builder's deck for it, when the table exists
		out = append(out, &pb.MatchingOpponent{
			PlayerId:                    cpu.PlayerId,
			Name:                        cpu.Name,
			PvpPoint:                    cpu.Point,
			Rank:                        ladder.CPURank(cpu, p.Point),
			DeckPower:                   pvp.DeckPower(profile, pvp.Strength(cpu.Point, p.Point)),
			DeckMainWeaponAttributeType: c.MainWeaponAttributes(cpu),
			MostPowerfulCostumeId:       cpu.Costumes[0],
		})
	}
	return out
}

func (s *PvpServiceServer) GetMatchingList(ctx context.Context, _ *emptypb.Empty) (*pb.GetMatchingListResponse, error) {
	resp := &pb.GetMatchingListResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		if len(u.Ext.Pvp.Matching) == 0 {
			c.Match(&u.Ext.Pvp, ladder, playerRand(u, now))
		}
		resp.Matching = s.opponents(c, u, ladder)
	})
	return resp, err
}

func (s *PvpServiceServer) UpdateMatchingList(ctx context.Context, _ *emptypb.Empty) (*pb.UpdateMatchingListResponse, error) {
	resp := &pb.UpdateMatchingListResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		if c.Spend(&u.Ext.Pvp, c.RefreshCost, now) {
			c.Match(&u.Ext.Pvp, ladder, playerRand(u, now))
		} else {
			log.Printf("[PvpService] UpdateMatchingList: not enough battle points")
		}
		resp.Matching = s.opponents(c, u, ladder)
	})
	return resp, err
}

// StartBattle starts a battle against a computer player. A battle started
// before and never finished counts as a loss first (like the original);
// without the battle points the game is told so and no battle starts.
func (s *PvpServiceServer) StartBattle(ctx context.Context, req *pb.StartBattleRequest) (*pb.StartBattleResponse, error) {
	log.Printf("[PvpService] StartBattle: opponent=%d deck=%d", req.OpponentPlayerId, req.UseDeckNumber)
	resp := &pb.StartBattleResponse{}
	short := false
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		cpu, ok := ladder.Get(req.OpponentPlayerId)
		if !ok {
			log.Printf("[PvpService] StartBattle: unknown opponent %d", req.OpponentPlayerId)
			return
		}
		cpu = c.Dress(ladder, cpu, u)
		profile := c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: req.UseDeckNumber})
		if err := c.Start(u, season, ladder, cpu, profile, now, playerRand(u, now)); err != nil {
			log.Printf("[PvpService] StartBattle: %v", err)
			short = true
			return
		}
		resp.OpponentDeckCharacter = c.Deck(cpu, profile, pvp.Strength(cpu.Point, u.Ext.Pvp.Point))
	})
	if err == nil && short {
		return nil, APBError(ctx, model.ScreenTransitionTypeFunctionTop, model.NetworkMessageCodeNotEnoughBattlePoint)
	}
	return resp, err
}

// FinishBattle settles the battle started against the opponent. Without one
// (never started, finished already, another opponent) or for a battle started
// before the weekly reset, nothing changes: the response holds the current
// points and rank, as upstream's neutral finish.
func (s *PvpServiceServer) FinishBattle(ctx context.Context, req *pb.FinishBattleRequest) (*pb.FinishBattleResponse, error) {
	resp := &pb.FinishBattleResponse{}
	granter := s.holder.Get().QuestHandler.Granter
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		r := playerRand(u, now)
		res, ok, void := c.FinishStarted(u, season, ladder, req.OpponentPlayerId, req.IsVictory, now, r)
		switch {
		case !ok:
			log.Printf("[PvpService] FinishBattle: no battle started against %d (pending %d); refused", req.OpponentPlayerId, u.Ext.Pvp.Opponent)
		case void:
			log.Printf("[PvpService] FinishBattle: battle against %d started before the weekly reset; void", req.OpponentPlayerId)
		default:
			for _, rw := range res.Rewards {
				granter.GrantFull(u, rw.PossessionType, rw.PossessionId, rw.Count, now)
			}
			// A new set of opponents after each battle.
			c.Match(&u.Ext.Pvp, ladder, r)
		}
		resp.BeforePvpPoint, resp.BeforeRank = res.BeforePoint, res.BeforeRank
		resp.AfterPvpPoint, resp.AfterRank = res.AfterPoint, res.AfterRank
		resp.PvpGradeOneMatchRewardId, resp.PvpGradeGroupId = res.OneMatchRewardId, res.GradeGroupId
	})
	log.Printf("[PvpService] FinishBattle: victory=%v points %d -> %d, rank %d -> %d", req.IsVictory, resp.BeforePvpPoint, resp.AfterPvpPoint, resp.BeforeRank, resp.AfterRank)
	return resp, err
}

const rankingPage = 50

func (s *PvpServiceServer) GetRanking(ctx context.Context, req *pb.GetRankingRequest) (*pb.GetRankingResponse, error) {
	resp := &pb.GetRankingResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		p := &u.Ext.Pvp
		profile := c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: max(1, p.DefenseDeckNumber)})
		entries := ladder.Ranked(int(max(1, req.RankFrom)), rankingPage, p.Point)
		c.DressRankingPage(ladder, entries, u, profile)
		for _, e := range entries {
			if e.Player {
				resp.RankingUser = append(resp.RankingUser, &pb.RankingUser{
					Rank: e.Rank, PlayerId: u.UserId, Name: u.Profile.Name, PvpPoint: p.Point,
					DeckPower: pvp.DeckPower(profile, 1), FavoriteCostumeId: u.Profile.FavoriteCostumeId,
				})
				continue
			}
			cpu := e.CPU
			resp.RankingUser = append(resp.RankingUser, &pb.RankingUser{
				Rank: e.Rank, PlayerId: cpu.PlayerId, Name: cpu.Name, PvpPoint: cpu.Point,
				DeckPower: pvp.DeckPower(profile, pvp.Strength(cpu.Point, p.Point)), FavoriteCostumeId: cpu.Costumes[0],
			})
		}
		resp.UserCount = int32(ladder.Size() + 1)
		resp.RankingPosition = ladder.Rank(p.Point)
	})
	return resp, err
}

func (s *PvpServiceServer) GetSeasonResult(ctx context.Context, _ *emptypb.Empty) (*pb.GetSeasonResultResponse, error) {
	resp := &pb.GetSeasonResultResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		st := u.Ext.Pvp.Season
		resp.AttackWinCount, resp.AttackLoseCount, resp.AttackPvpPoint = st.AttackWins, st.AttackLosses, st.AttackPoint
		if n := st.DefenseWins + st.DefenseLosses; n > 0 {
			resp.DefenseWinRatePermil = st.DefenseWins * 1000 / n
		}
		resp.DefensePvpPoint = st.DefensePoint
	})
	return resp, err
}

func (s *PvpServiceServer) battleLogs(c *pvp.Catalog, u *store.UserState, ladder *pvp.Ladder, logs []store.PvpLog) []*pb.BattleLog {
	p := &u.Ext.Pvp
	profile := c.ProfileOf(u, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: max(1, p.DefenseDeckNumber)})
	var out []*pb.BattleLog
	for _, l := range logs {
		cpu, ok := ladder.Get(l.PlayerId)
		if !ok {
			continue
		}
		deck := l.Deck
		if deck.Power == 0 {
			// Older records used the viewer's current defense deck to display the opponent.
			deck = pvp.BattleDeck(c.Dress(ladder, cpu, u), profile, pvp.Strength(l.Point, p.Point))
		}
		var costumes []int32
		for _, id := range deck.Costumes {
			if id != 0 {
				costumes = append(costumes, id)
			}
		}
		out = append(out, &pb.BattleLog{
			PlayerId: cpu.PlayerId, Name: cpu.Name, PvpPoint: l.Point,
			DeckPower: deck.Power, DeckCostumeId: costumes,
			IsVictory: l.Victory, BattleDatetime: timestamppb.New(time.UnixMilli(l.Datetime)),
			FluctuatedPvpPoint: l.Fluctuation, Rank: ladder.CPURank(cpu, p.Point),
		})
	}
	return out
}

func (s *PvpServiceServer) GetAttackLogList(ctx context.Context, _ *emptypb.Empty) (*pb.GetAttackLogListResponse, error) {
	resp := &pb.GetAttackLogListResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		resp.AttackLog = s.battleLogs(c, u, ladder, u.Ext.Pvp.AttackLog)
	})
	return resp, err
}

func (s *PvpServiceServer) GetDefenseLogList(ctx context.Context, _ *emptypb.Empty) (*pb.GetDefenseLogListResponse, error) {
	resp := &pb.GetDefenseLogListResponse{}
	err := s.arena(ctx, func(c *pvp.Catalog, u *store.UserState, season masterdata.EntityMPvpSeason, ladder *pvp.Ladder, now int64) {
		resp.DefenseLog = s.battleLogs(c, u, ladder, u.Ext.Pvp.DefenseLog)
	})
	return resp, err
}

// SetPvpDefenseDeck chooses the deck computer players attack.
func (s *DeckServiceServer) SetPvpDefenseDeck(ctx context.Context, req *pb.SetPvpDefenseDeckRequest) (*pb.SetPvpDefenseDeckResponse, error) {
	log.Printf("[DeckService] SetPvpDefenseDeck: deck=%d power=%d", req.UserDeckNumber, req.GetDeckPower().GetPower())
	now := gametime.NowMillis()
	userId := CurrentUserId(ctx, s.users, s.sessions)
	if _, err := s.users.UpdateUser(userId, func(u *store.UserState) {
		p := &u.Ext.Pvp
		if p.DefenseDeckNumber == 0 {
			p.DefenseChecked = now // attacks start from now
		}
		p.DefenseDeckNumber = req.UserDeckNumber
		p.DefenseDeckPower = req.GetDeckPower().GetPower()
		p.LatestVersion = now
		key := store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: req.UserDeckNumber}
		if d, ok := u.Decks[key]; ok && req.GetDeckPower().GetPower() > 0 {
			d.Power = req.GetDeckPower().GetPower()
			u.Decks[key] = d
		}
	}); err != nil {
		return nil, err
	}
	return &pb.SetPvpDefenseDeckResponse{}, nil
}

// Gift texts of the Arena rewards (m_gift_text): weekly results, and season
// (final) rank.
const (
	giftTextArenaWeekly int32 = 4
	giftTextArenaSeason int32 = 5
)

// ReceivePvpReward sends the weekly grade and rank rewards of past weeks and
// the rank rewards of ended seasons to the gift box, as the original did. The
// game calls it at the start when the weekly results show unpaid weeks.
func (s *RewardServiceServer) ReceivePvpReward(ctx context.Context, _ *emptypb.Empty) (*pb.ReceivePvpRewardResponse, error) {
	resp := &pb.ReceivePvpRewardResponse{}
	c := pvp.Current()
	if c == nil {
		return resp, nil
	}
	now := gametime.NowMillis()
	userId := CurrentUserId(ctx, s.users, s.sessions)
	paid := 0
	if _, err := s.users.UpdateUser(userId, func(u *store.UserState) {
		if _, _, ok := c.Sync(u, now); !ok {
			return
		}
		shown, rewards, ok := c.ClaimSeasons(&u.Ext.Pvp)
		for _, r := range rewards {
			store.AddGift(u, r.PossessionType, r.PossessionId, r.Count, giftTextArenaSeason, now)
			paid++
		}
		if ok {
			resp.SeasonRankResult = &pb.SeasonRankResult{
				TargetSeasonId: shown.Result.SeasonId, Rank: shown.Result.FinalRank, PvpSeasonRankRewardGroupId: shown.RankGroup,
			}
			u.Ext.Pvp.LatestVersion = now
		}
		pending := c.PendingWeekly(&u.Ext.Pvp)
		for _, w := range pending {
			for _, r := range w.Rewards {
				store.AddGift(u, r.PossessionType, r.PossessionId, r.Count, giftTextArenaWeekly, now)
				paid++
			}
		}
		if len(pending) == 0 {
			return
		}
		last := pending[len(pending)-1]
		resp.WeeklyGradeResult = &pb.WeeklyGradeResult{
			TargetSeasonId: last.Result.SeasonId, PvpPoint: last.Result.FinalPoint, PvpGradeWeeklyRewardGroupId: last.GradeRewardGroup,
		}
		resp.WeeklyRankResult = &pb.WeeklyRankResult{
			TargetSeasonId: last.Result.SeasonId, Rank: last.Result.FinalRank, PvpWeeklyRankRewardGroupId: last.RankGroup,
		}
		u.Ext.Pvp.RewardWeekVersion = last.Result.WeekVersion
		u.Ext.Pvp.LatestVersion = now
	}); err != nil {
		return nil, err
	}
	log.Printf("[RewardService] ReceivePvpReward: %d gift(s)", paid)
	return resp, nil
}

// pvpProfileInfo is the Arena part of the player's profile.
func pvpProfileInfo(u store.UserState) *pb.ProfilePvpInfo {
	info := &pb.ProfilePvpInfo{}
	c := pvp.Current()
	if c == nil {
		return info
	}
	season, ok := c.Season(gametime.NowMillis())
	if !ok || u.Ext.Pvp.SeasonId != season.PvpSeasonId {
		return info
	}
	info.CurrentRank = c.Ladder(season.PvpSeasonId).Rank(u.Ext.Pvp.Point)
	info.CurrentGradeId = c.Grade(season, u.Ext.Pvp.Point).PvpGradeId
	info.MaxSeasonRank = u.Ext.Pvp.MaxSeasonRank
	return info
}

// cpuProfile is a computer player's profile, or nil for other ids.
func (s *UserServiceServer) cpuProfile(ctx context.Context, playerId int64) *pb.GetUserProfileResponse {
	c := pvp.Current()
	if c == nil || !pvp.IsCPU(playerId) {
		return nil
	}
	now := gametime.NowMillis()
	season, ok := c.Season(now)
	if !ok {
		return nil
	}
	ladder := c.Ladder(season.PvpSeasonId)
	cpu, ok := ladder.Get(playerId)
	if !ok {
		return nil
	}
	viewer, err := s.users.LoadUser(CurrentUserId(ctx, s.users, s.sessions))
	if err != nil {
		return nil
	}
	strength := pvp.Strength(cpu.Point, viewer.Ext.Pvp.Point)
	profile := c.ProfileOf(&viewer, store.DeckKey{DeckType: model.DeckTypePvp, UserDeckNumber: max(1, viewer.Ext.Pvp.DefenseDeckNumber)})
	deck := c.Deck(cpu, profile, strength)
	var chars []*pb.ProfileDeckCharacter
	for _, d := range deck {
		chars = append(chars, &pb.ProfileDeckCharacter{
			CostumeId: d.GetCostume().GetCostumeId(), MainWeaponId: d.GetMainWeapon().GetWeaponId(), MainWeaponLevel: d.GetMainWeapon().GetLevel(),
		})
	}
	// Its own level and deck power, as on its friend card; the characters are
	// the deck the Arena fields against the player.
	level, power := c.Card(cpu)
	return &pb.GetUserProfileResponse{
		Level:             level,
		Name:              cpu.Name,
		FavoriteCostumeId: cpu.Costumes[0],
		IsFriend:          pvp.IsFriend(&viewer.Ext.Friends, playerId),
		LatestUsedDeck:    &pb.ProfileDeck{Power: power, DeckCharacter: chars},
		PvpInfo: &pb.ProfilePvpInfo{
			CurrentRank: ladder.CPURank(cpu, viewer.Ext.Pvp.Point), CurrentGradeId: c.Grade(season, cpu.Point).PvpGradeId,
			MaxSeasonRank: ladder.CPURank(cpu, viewer.Ext.Pvp.Point),
		},
		GamePlayHistory: &pb.GamePlayHistory{HistoryItem: []*pb.PlayHistoryItem{}, HistoryCategoryGraphItem: []*pb.PlayHistoryCategoryGraphItem{}},
	}
}
