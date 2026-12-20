package interceptor

import (
	"context"
	"os"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/types/known/emptypb"
)

type badgeUsers struct {
	countingUsers
	saved   store.UserState
	updates int
}

func (u *badgeUsers) UpdateUser(id int64, mutate func(*store.UserState)) (store.UserState, error) {
	u.updates++
	next := store.CloneUserState(u.saved)
	mutate(&next)
	store.LinkQuests(&next)
	u.saved = next
	return next, nil
}

type badgeStream struct {
	grpc.ServerTransportStream
	trailer metadata.MD
}

func (s *badgeStream) SetTrailer(m metadata.MD) error {
	s.trailer = metadata.Join(s.trailer, m)
	return nil
}

func TestHeaderPollDeliversDailyMissionChanges(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original master data")
	}
	holder, err := runtime.NewHolder(path)
	if err != nil {
		t.Fatal(err)
	}
	missions.SetHolder(holder)
	t.Cleanup(func() { missions.SetHolder(nil) })
	previousDay := gametime.StartOfDayMillis() - 1
	users := &badgeUsers{saved: *store.SeedUserState(1, "badge-test", previousDay, model.DefaultPlatform)}
	info := &grpc.UnaryServerInfo{FullMethod: pb.NotificationService_GetHeaderNotification_FullMethodName}
	track := NewMissionInterceptor(users, oneSession{})
	diff := NewDiffInterceptor(users, oneSession{})
	header := func(context.Context, any) (any, error) {
		return &pb.GetHeaderNotificationResponse{GiftNotReceiveCount: 2}, nil
	}
	var firstLoginCount int32
	for poll := 0; poll < 2; poll++ {
		stream := &badgeStream{}
		ctx := grpc.NewContextWithServerTransportStream(signedIn(context.Background()), stream)
		resp, err := diff(ctx, &emptypb.Empty{}, info, func(ctx context.Context, req any) (any, error) {
			return track(ctx, req, info, header)
		})
		if err != nil {
			t.Fatal(err)
		}
		badges := resp.(*pb.GetHeaderNotificationResponse)
		if badges.GiftNotReceiveCount != 2 || users.loads != 0 || users.updates != poll+1 {
			t.Fatalf("poll %d: gifts=%d, full reads=%d, updates=%d", poll, badges.GiftNotReceiveCount, users.loads, users.updates)
		}
		trailer := stream.trailer.Get("x-apb-update-user-data-names")
		if poll == 0 {
			firstLoginCount = users.saved.Login.TotalLoginCount
			if users.saved.Login.LastLoginDatetime <= previousDay || badges.DiffUserData["IUserLogin"] == nil || badges.DiffUserData["IUserMission"] == nil {
				t.Fatal("daily rollover missing from saved progress or response")
			}
			if len(trailer) != 1 || !strings.Contains(","+trailer[0]+",", ",IUserMission,") {
				t.Fatalf("missing mission update in trailer %v", trailer)
			}
		} else if users.saved.Login.TotalLoginCount != firstLoginCount || badges.DiffUserData["IUserLogin"] != nil {
			t.Fatalf("repeated poll registered another login: %v", trailer)
		}
	}
}

func TestMemoirSettingConfirmationIncludesDailyMissionChanges(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original master data")
	}
	holder, err := runtime.NewHolder(path)
	if err != nil {
		t.Fatal(err)
	}
	missions.SetHolder(holder)
	t.Cleanup(func() { missions.SetHolder(nil) })
	previousDay := gametime.StartOfDayMillis() - 1
	users := &badgeUsers{saved: *store.SeedUserState(1, "memoir-test", previousDay, model.DefaultPlatform)}
	quests := service.NewQuestServiceServer(users, oneSession{}, holder)
	info := &grpc.UnaryServerInfo{FullMethod: pb.QuestService_SetAutoSaleSetting_FullMethodName}
	track := NewMissionInterceptor(users, oneSession{})
	diff := NewDiffInterceptor(users, oneSession{})
	confirm := func(ctx context.Context, req any) (any, error) {
		return quests.SetAutoSaleSetting(ctx, req.(*pb.SetAutoSaleSettingRequest))
	}
	var loginCount int32
	for i, items := range []map[int32]string{{2: "1,3"}, {2: "1,3"}, nil} {
		stream := &badgeStream{}
		ctx := grpc.NewContextWithServerTransportStream(signedIn(context.Background()), stream)
		resp, err := diff(ctx, &pb.SetAutoSaleSettingRequest{AutoSaleSettingItem: items}, info, func(ctx context.Context, req any) (any, error) {
			return track(ctx, req, info, confirm)
		})
		if err != nil {
			t.Fatal(err)
		}
		if users.loads != 0 || users.updates != i+1 {
			t.Fatalf("confirmation %d made %d full reads and %d updates", i, users.loads, users.updates)
		}
		delta := resp.(*pb.SetAutoSaleSettingResponse).GetDiffUserData()
		names := strings.Join(stream.trailer.Get("x-apb-update-user-data-names"), ",")
		settingsChanged := i != 1
		if (delta["IUserAutoSaleSettingDetail"] != nil) != settingsChanged || strings.Contains(names, "IUserAutoSaleSettingDetail") != settingsChanged {
			t.Fatalf("unexpected settings diff on confirmation %d: %s", i, names)
		}
		if i == 0 {
			loginCount = users.saved.Login.TotalLoginCount
			if delta["IUserLogin"] == nil || delta["IUserMission"] == nil || users.saved.Login.LastLoginDatetime <= previousDay {
				t.Fatal("confirmation omitted the new day's login or missions")
			}
		} else if delta["IUserLogin"] != nil || users.saved.Login.TotalLoginCount != loginCount {
			t.Fatal("confirming settings registered the same login twice")
		}
		if len(items) != len(users.saved.AutoSaleSettings) {
			t.Fatal("confirmation did not save the selected settings")
		}
	}
}
