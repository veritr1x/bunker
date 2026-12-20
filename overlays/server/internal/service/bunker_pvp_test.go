package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	emptypb "google.golang.org/protobuf/types/known/emptypb"
)

// arenaHarness is the master data's Arena with the player in the open season.
func arenaHarness(t *testing.T) (*pvp.Catalog, *memUsers, *PvpServiceServer, *RewardServiceServer, int32) {
	t.Helper()
	holder, users := harness(t)
	pvp.SetHolder(holder)
	t.Cleanup(func() { pvp.SetHolder(nil) })
	c := pvp.Current()
	if _, open := c.Season(gametime.NowMillis()); !open {
		// Unpatched data ends its seasons: play ten days into the latest.
		var latest int64
		seasons, _ := utils.ReadTable[masterdata.EntityMPvpSeason]("m_pvp_season")
		for _, s := range seasons {
			if !s.IsInvalid && s.SeasonStartDatetime > latest {
				latest = s.SeasonStartDatetime
			}
		}
		setClock(t, latest+10*24*3600*1000)
	}
	season, _, ok := c.Sync(&users.user, gametime.NowMillis())
	if !ok {
		t.Skip("no Arena season open in this master data")
	}
	return c, users, NewPvpServiceServer(users, users, holder), NewRewardServiceServer(users, users, holder), season.PvpSeasonId
}

// Weekly and season rank rewards go to the gift box, with the Arena's gift
// texts (4 weekly, 5 season), once.
func TestArenaRewardsLandInGifts(t *testing.T) {
	c, users, _, rewards, seasonId := arenaHarness(t)
	p := &users.user.Ext.Pvp
	lastWeek := gametime.WeeklyVersion(gametime.NowMillis()) - 7*24*3600*1000
	p.Weekly = []store.PvpWeeklyResult{{WeekVersion: lastWeek, SeasonId: seasonId, GroupId: 1, FinalPoint: 40000, FinalRank: 300}}
	p.RewardWeekVersion = 0
	p.SeasonResult = &store.PvpWeeklyResult{WeekVersion: lastWeek, SeasonId: seasonId, FinalPoint: 40000, FinalRank: 300}
	weekly := c.PendingWeekly(p)
	season, _ := c.PendingSeason(p)
	if len(weekly) != 1 || len(weekly[0].Rewards) == 0 || len(season.Rewards) == 0 {
		t.Fatalf("test data: weekly %+v season %+v", weekly, season)
	}
	before := len(users.user.Gifts.NotReceived)
	items := store.CloneUserState(users.user).ConsumableItems

	resp, err := rewards.ReceivePvpReward(context.Background(), &emptypb.Empty{})
	if err != nil {
		t.Fatal(err)
	}
	if resp.WeeklyRankResult == nil || resp.SeasonRankResult == nil {
		t.Fatalf("response %+v", resp)
	}
	byText := map[int32]int{}
	for _, g := range users.user.Gifts.NotReceived[before:] {
		byText[g.GiftCommon.DescriptionGiftTextId]++
	}
	if byText[4] != len(weekly[0].Rewards) || byText[5] != len(season.Rewards) || len(byText) != 2 {
		t.Fatalf("gifts by text %v, want %d weekly (4) and %d season (5)", byText, len(weekly[0].Rewards), len(season.Rewards))
	}
	for id, n := range users.user.ConsumableItems {
		if items[id] != n {
			t.Fatalf("item %d granted directly: %d -> %d", id, items[id], n)
		}
	}

	again := len(users.user.Gifts.NotReceived)
	if _, err := rewards.ReceivePvpReward(context.Background(), &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	if len(users.user.Gifts.NotReceived) != again {
		t.Fatalf("claimed twice: %d gifts -> %d", again, len(users.user.Gifts.NotReceived))
	}
}

// StartBattle without the battle points is refused with the game's message;
// FinishBattle settles only the battle started, once.
func TestArenaBattleChecks(t *testing.T) {
	c, users, arena, _, _ := arenaHarness(t)
	ctx := context.Background()
	opponent := pvp.CpuIdBase + 17
	p := &users.user.Ext.Pvp

	// Finishing a battle never started changes nothing.
	start := p.Point
	resp, err := arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: opponent, IsVictory: true})
	if err != nil || resp.AfterPvpPoint != start || p.Point != start || len(p.AttackLog) != 0 {
		t.Fatalf("finish without start: %v %+v, points %d", err, resp, p.Point)
	}

	p.BattlePointMilli, p.BattlePointUpdated = (c.BattleCost-1)*1000, gametime.NowMillis()
	if _, err := arena.StartBattle(ctx, &pb.StartBattleRequest{OpponentPlayerId: opponent, UseDeckNumber: 1}); status.Code(err) != codes.FailedPrecondition {
		t.Fatalf("start without battle points: %v", err)
	}
	if p.Opponent != 0 {
		t.Fatalf("a battle started without battle points: %d", p.Opponent)
	}

	p.BattlePointMilli = c.MaxBattlePoint * 1000
	if _, err := arena.StartBattle(ctx, &pb.StartBattleRequest{OpponentPlayerId: opponent, UseDeckNumber: 1}); err != nil {
		t.Fatal(err)
	}
	if p.Opponent != opponent || p.BattleStarted == 0 {
		t.Fatalf("battle not recorded: %+v", p)
	}
	// Another opponent's finish is refused and leaves the battle pending.
	if resp, err := arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: opponent + 1, IsVictory: true}); err != nil || resp.AfterPvpPoint != start || p.Opponent != opponent {
		t.Fatalf("other opponent: %v %+v pending %d", err, resp, p.Opponent)
	}
	resp, err = arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: opponent, IsVictory: true})
	if err != nil || resp.AfterPvpPoint <= start || p.Opponent != 0 || len(p.AttackLog) != 1 {
		t.Fatalf("finish: %v %+v pending %d", err, resp, p.Opponent)
	}
	won := p.Point
	resp, err = arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: opponent, IsVictory: true})
	if err != nil || resp.AfterPvpPoint != won || resp.BeforePvpPoint != won || p.Point != won || len(p.AttackLog) != 1 {
		t.Fatalf("repeated finish: %v %+v points %d", err, resp, p.Point)
	}
}
