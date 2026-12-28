package main

import (
	"context"
	"errors"
	"log"
	"sync"
	"time"

	"github.com/google/uuid"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/types/known/emptypb"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/questflow"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
)

// Only the optional server build registers this service. Both operations use
// the regular game session. A client cannot select another player's user ID.
func registerStoryRewind(srv *grpc.Server, users store.UserRepository, holder *runtime.Holder) {
	db, ok := users.(*sqlite.SQLiteStore)
	if !ok {
		return
	}
	pb.RegisterStoryRewindServer(srv, &rewindServer{db: db, holder: holder, pending: make(map[int64]review)})
}

type review struct {
	ticket         string
	expires        time.Time
	target         questflow.StoryTarget
	position       store.MainQuestState
	stamp          uint64
	reset, carried int
}

type rewindServer struct {
	pb.UnimplementedStoryRewindServer
	db      *sqlite.SQLiteStore
	holder  *runtime.Holder
	mu      sync.Mutex
	pending map[int64]review
}

var staleReview = status.Error(codes.FailedPrecondition, "Story progress or the selection changed. Review the rewind again.")

func (s *rewindServer) player(ctx context.Context) (int64, error) {
	id, err := service.SessionUserId(ctx, s.db)
	if err != nil || id <= 0 {
		return 0, status.Error(codes.Unauthenticated, "Sign in to the game first.")
	}
	return id, nil
}

func targetOf(t *pb.RewindTarget) questflow.StoryTarget {
	return questflow.StoryTarget{QuestId: t.GetQuest(), Season2Route: t.GetRoute()}
}

// Save copy needs paid flags that the ordinary game projection omits.
func (s *rewindServer) Receipts(ctx context.Context, _ *emptypb.Empty) (*pb.RewindReceipts, error) {
	id, err := s.player(ctx)
	if err != nil {
		return nil, err
	}
	user, err := s.db.LoadUser(id)
	if err != nil {
		return nil, status.Error(codes.Internal, "Could not read story rewards.")
	}
	out := &pb.RewindReceipts{}
	for id, q := range user.Quests {
		if q.IsRewardGranted && q.ClearCount == 0 {
			out.Quest = append(out.Quest, id)
		}
	}
	return out, nil
}

// A master reload must never mix a path with another catalog's reward data.
func (s *rewindServer) move(user *store.UserState, r review) (questflow.JumpResult, error) {
	cat := s.holder.Get()
	if user.MainQuest != r.position || cat.MasterDataStamp != r.stamp || memorydb.Stamp() != r.stamp {
		return questflow.JumpResult{}, staleReview
	}
	path, err := masterdata.LoadStoryPath()
	if err != nil || memorydb.Stamp() != r.stamp {
		return questflow.JumpResult{}, staleReview
	}
	if path.SeasonOf(r.target.QuestId) == 2 && r.target.Season2Route != path.RouteOf[r.target.QuestId] {
		return questflow.JumpResult{}, status.Error(codes.InvalidArgument, "Choose the matching Sun/Moon route.")
	}
	res, err := cat.QuestHandler.RewindMainStory(user, path, r.target, gametime.NowMillis())
	if err != nil {
		return res, status.Error(codes.FailedPrecondition, err.Error())
	}
	return res, nil
}

func (s *rewindServer) Preview(ctx context.Context, t *pb.RewindTarget) (*pb.RewindPreview, error) {
	id, err := s.player(ctx)
	if err != nil {
		return nil, err
	}
	// LoadUser returns a detached snapshot. Preview never calls UpdateUser.
	user, err := s.db.LoadUser(id)
	if err != nil {
		return nil, status.Error(codes.Internal, "Could not read the player save.")
	}
	r := review{target: targetOf(t), position: user.MainQuest, stamp: s.holder.Get().MasterDataStamp}
	res, err := s.move(&user, r)
	if err != nil {
		return nil, err
	}
	r.ticket, r.expires = uuid.NewString(), time.Now().Add(5*time.Minute)
	r.reset, r.carried = res.Reset, res.Carried
	s.mu.Lock()
	s.pending[id] = r
	s.mu.Unlock()
	return &pb.RewindPreview{Ticket: r.ticket, ResetCount: int32(r.reset), Carried: int32(r.carried)}, nil
}

func (s *rewindServer) Apply(ctx context.Context, req *pb.RewindConfirmation) (*pb.RewindResult, error) {
	id, err := s.player(ctx)
	if err != nil {
		return nil, err
	}
	s.mu.Lock()
	r, ok := s.pending[id]
	if !ok || r.ticket != req.GetTicket() || r.target != targetOf(req.GetTarget()) || time.Now().After(r.expires) {
		s.mu.Unlock()
		return nil, staleReview
	}
	delete(s.pending, id)
	s.mu.Unlock()

	var scene int32
	err = s.db.RewindStory(id, func(u *store.UserState) error {
		res, err := s.move(u, r)
		if err != nil {
			return err
		}
		if res.Reset != r.reset || res.Carried != r.carried {
			return staleReview
		}
		scene = u.MainQuest.HeadQuestSceneId
		return ctx.Err()
	})
	if err != nil {
		if _, ok := status.FromError(err); ok {
			return nil, err
		}
		if errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded) {
			return nil, status.FromContextError(err).Err()
		}
		log.Printf("Rewind for player %d failed: %v", id, err)
		return nil, status.Error(codes.Internal, "Could not back up and rewind the save. No changes were committed.")
	}
	log.Printf("Rewound player %d to quest %d, saved backup in bunker_rewind_backups", id, r.target.QuestId)
	return &pb.RewindResult{Quest: r.target.QuestId, Scene: scene, ResetCount: int32(r.reset)}, nil
}
