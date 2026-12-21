package service

// Handlers Bunker adds to Lunar Tear: mission and mission pass rewards, skipping
// several quests at once, the daily quest set reward, costume level bonus
// confirmation, story choices, labyrinth season rewards and two empty lists the
// game asks for.

import (
	"context"
	"log"
	"math/rand"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/questflow"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	emptypb "google.golang.org/protobuf/types/known/emptypb"
)

var bunkerHolder *runtime.Holder

// InitBunker gives Bunker's handlers and the mission tracker the master data
// (MissionService has no holder of its own).
func InitBunker(h *runtime.Holder) {
	bunkerHolder = h
	missions.SetHolder(h)
	missions.GachaLabel = func(gachaId int32) int32 {
		for _, e := range h.Get().GachaEntries {
			if e.GachaId == gachaId {
				return e.GachaLabelType
			}
		}
		return 0
	}
}

func missionRewards(rs []missions.Reward) []*pb.MissionReward {
	out := make([]*pb.MissionReward, 0, len(rs))
	for _, r := range rs {
		out = append(out, &pb.MissionReward{PossessionType: r.PossessionType, PossessionId: r.PossessionId, Count: r.Count})
	}
	return out
}

func (s *MissionServiceServer) ReceiveMissionRewardsById(ctx context.Context, req *pb.ReceiveMissionRewardsByIdRequest) (*pb.ReceiveMissionRewardsResponse, error) {
	log.Printf("[MissionService] ReceiveMissionRewardsById: %v", req.MissionId)
	cat := missions.Current()
	var received []missions.Reward
	var overflow []store.GrantOverflow
	if cat != nil && bunkerHolder != nil {
		granter := bunkerHolder.Get().QuestHandler.Granter
		userId := CurrentUserId(ctx, s.users, s.sessions)
		if _, err := s.users.UpdateUser(userId, func(u *store.UserState) {
			received = cat.ReceiveMissions(u, granter, req.MissionId, gametime.NowMillis())
			overflow = store.TakeGrantOverflow(u) // sent to the gift box
		}); err != nil {
			return nil, err
		}
	}
	return &pb.ReceiveMissionRewardsResponse{
		ReceivedPossession: missionRewards(received),
		ExpiredPossession:  []*pb.MissionReward{},
		OverflowPossession: overflowMissionRewards(overflow),
	}, nil
}

func (s *MissionServiceServer) ReceiveMissionPassRewards(ctx context.Context, req *pb.ReceiveMissionPassRewardsRequest) (*pb.ReceiveMissionPassRewardsResponse, error) {
	log.Printf("[MissionService] ReceiveMissionPassRewards: pass=%d", req.MissionPassId)
	cat := missions.Current()
	var received []missions.Reward
	var overflow []store.GrantOverflow
	if cat != nil && bunkerHolder != nil {
		granter := bunkerHolder.Get().QuestHandler.Granter
		userId := CurrentUserId(ctx, s.users, s.sessions)
		if _, err := s.users.UpdateUser(userId, func(u *store.UserState) {
			received = cat.ReceivePass(u, granter, req.MissionPassId, gametime.NowMillis())
			overflow = store.TakeGrantOverflow(u) // sent to the gift box
		}); err != nil {
			return nil, err
		}
	}
	out := make([]*pb.MissionPassReward, 0, len(received))
	for _, r := range received {
		out = append(out, &pb.MissionPassReward{PossessionType: r.PossessionType, PossessionId: r.PossessionId, Count: r.Count})
	}
	return &pb.ReceiveMissionPassRewardsResponse{ReceivedPossession: out, OverflowPossession: overflowMissionPassRewards(overflow)}, nil
}

func (s *RewardServiceServer) ReceiveMissionPassRemainingReward(ctx context.Context, _ *emptypb.Empty) (*pb.ReceiveMissionPassRemainingRewardResponse, error) {
	cat := missions.Current()
	var passId int32
	if cat != nil {
		granter := s.holder.Get().QuestHandler.Granter
		userId := CurrentUserId(ctx, s.users, s.sessions)
		if _, err := s.users.UpdateUser(userId, func(u *store.UserState) {
			passId = cat.ReceiveEndedPasses(u, granter, gametime.NowMillis())
		}); err != nil {
			return nil, err
		}
	}
	log.Printf("[RewardService] ReceiveMissionPassRemainingReward: pass=%d", passId)
	return &pb.ReceiveMissionPassRemainingRewardResponse{RewardReceivedMissionPassId: passId}, nil
}

var labyrinthSeasons = bunkercache.Value(func() map[int32][]masterdata.EntityMEventQuestLabyrinthSeason {
	rows, err := utils.ReadTable[masterdata.EntityMEventQuestLabyrinthSeason]("m_event_quest_labyrinth_season")
	if err != nil {
		log.Printf("[RewardService] m_event_quest_labyrinth_season: %v", err)
	}
	out := map[int32][]masterdata.EntityMEventQuestLabyrinthSeason{}
	for _, r := range rows {
		out[r.EventQuestChapterId] = append(out[r.EventQuestChapterId], r)
	}
	return out
})

// ReceiveLabyrinthSeasonReward pays, for each labyrinth whose joined season has
// ended, the season reward for the furthest stage head quest the player cleared.
func (s *RewardServiceServer) ReceiveLabyrinthSeasonReward(ctx context.Context, _ *emptypb.Empty) (*pb.ReceiveLabyrinthSeasonRewardResponse, error) {
	cats := s.holder.Get()
	laby := cats.Labyrinth
	granter := cats.QuestHandler.Granter
	now := gametime.NowMillis()
	userId := CurrentUserId(ctx, s.users, s.sessions)
	var results []*pb.LabyrinthSeasonResult
	_, err := s.users.UpdateUser(userId, func(u *store.UserState) {
		for _, ch := range laby.ChaptersByOrder {
			if result := settleLabyrinthSeason(laby, granter, u, ch, now); result != nil {
				results = append(results, result)
			}
		}
	})
	if err != nil {
		return nil, err
	}
	log.Printf("[RewardService] ReceiveLabyrinthSeasonReward: %d season reward(s)", len(results))
	return &pb.ReceiveLabyrinthSeasonRewardResponse{SeasonResult: results}, nil
}

// SkipQuestBulk skips several quests in one go, as SkipQuest does for one.
func (s *QuestServiceServer) SkipQuestBulk(ctx context.Context, req *pb.SkipQuestBulkRequest) (*pb.SkipQuestBulkResponse, error) {
	log.Printf("[QuestService] SkipQuestBulk: %d quest(s) deck=%d", len(req.SkipQuestInfo), req.UserDeckNumber)
	nowMillis := gametime.NowMillis()
	cat := s.holder.Get()
	userId := CurrentUserId(ctx, s.users, s.sessions)
	var outcome questflow.FinishOutcome
	var skipErr error
	if _, err := s.users.UpdateUser(userId, func(user *store.UserState) {
		outcome, skipErr = skipQuests(cat, user, req.UseEffectItem, req.SkipQuestInfo, req.UserDeckNumber, nowMillis)
	}); err != nil {
		return nil, err
	}
	if skipErr != nil {
		log.Printf("[QuestService] SkipQuestBulk refused: %v", skipErr)
		return nil, status.Error(codes.FailedPrecondition, skipErr.Error())
	}
	return &pb.SkipQuestBulkResponse{DropReward: toProtoRewards(outcome.DropRewards), UserStatusCampaignReward: []*pb.QuestReward{}}, nil
}

// IndividualPopServiceServer answers the game's question about unread pop-up notices: there are none offline.
type IndividualPopServiceServer struct {
	pb.UnimplementedIndividualPopServiceServer
}

func NewIndividualPopServiceServer() *IndividualPopServiceServer {
	return &IndividualPopServiceServer{}
}

func (s *IndividualPopServiceServer) GetUnreadPop(context.Context, *emptypb.Empty) (*pb.GetUnreadPopResponse, error) {
	return &pb.GetUnreadPopResponse{UnreadPop: []string{}}, nil
}

var cageDropPool = bunkercache.Value(func() []masterdata.EntityMCageOrnamentReward {
	rows, err := utils.ReadTable[masterdata.EntityMCageOrnamentReward]("m_cage_ornament_reward")
	if err != nil {
		log.Printf("[GimmickService] m_cage_ornament_reward: %v", err)
	}
	var pool []masterdata.EntityMCageOrnamentReward
	for _, r := range rows {
		if model.PossessionType(r.PossessionType) == model.PossessionTypeMaterial || model.PossessionType(r.PossessionType) == model.PossessionTypeConsumableItem {
			pool = append(pool, r)
		}
	}
	return pool
})

// cageDrop picks a reward for a Black Bird or Lost Item tap in the Cage. The
// master data has no table for these, so it draws from the Cage's ornament
// rewards (materials and items), each row equally likely.
func cageDrop() (model.PossessionType, int32, int32) {
	pool := cageDropPool()
	if len(pool) == 0 {
		return model.PossessionTypeMaterial, 100004, 1
	}
	r := pool[rand.Intn(len(pool))]
	return model.PossessionType(r.PossessionType), r.PossessionId, r.Count
}
