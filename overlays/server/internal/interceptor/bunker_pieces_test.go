package interceptor

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"

	"google.golang.org/grpc"
)

// The tenth piece makes its whole item wherever it comes from, and the reply
// carries the conversion (IUserPossessionAutoConvert): a changed row is what
// opens the game's Automatic Conversion window. A gift, a mission or a quest
// changes nothing else in ExtState, unlike a daily summon.
func TestTenthPieceTellsTheGame(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original master data")
	}
	holder, err := runtime.NewHolder(path)
	if err != nil {
		t.Fatal(err)
	}
	service.InitBunker(holder)
	t.Cleanup(func() { missions.SetHolder(nil) })
	const piece, whole = 501002, 312003 // Piece: Black Pearl

	var missionId, questId int32
	for id, m := range missions.Current().ById {
		if r := missions.Current().Rewards[m.MissionRewardId]; len(r) == 1 && r[0].PossessionId == piece && r[0].Count == 1 {
			missionId = id
		}
	}
	quests := holder.Get().QuestHandler
	for id, q := range quests.QuestById {
		if q.QuestFirstClearRewardGroupId == 400012 { // one piece
			questId = id
		}
	}
	if missionId == 0 || questId == 0 {
		t.Fatalf("mission %d, quest %d: the game data has no such rewards", missionId, questId)
	}

	for _, c := range []struct {
		name, method string
		req          any
		setup        func(*store.UserState)
		handler      func(store.UserRepository) grpc.UnaryHandler
	}{
		{"gift", pb.GiftService_ReceiveGift_FullMethodName, &pb.ReceiveGiftRequest{UserGiftUuid: []string{"piece"}},
			func(u *store.UserState) {
				u.Gifts.NotReceived = []store.NotReceivedGiftState{{UserGiftUuid: "piece",
					GiftCommon: store.GiftCommonState{PossessionType: int32(model.PossessionTypeMaterial), PossessionId: piece, Count: 1}}}
			},
			func(users store.UserRepository) grpc.UnaryHandler {
				return func(ctx context.Context, req any) (any, error) {
					return service.NewGiftServiceServer(users, oneSession{}, holder).ReceiveGift(ctx, req.(*pb.ReceiveGiftRequest))
				}
			}},
		{"mission", pb.MissionService_ReceiveMissionRewardsById_FullMethodName, &pb.ReceiveMissionRewardsByIdRequest{MissionId: []int32{missionId}},
			func(u *store.UserState) {
				u.Missions[missionId] = store.UserMissionState{MissionId: missionId, MissionProgressStatusType: missions.StatusClear}
			},
			func(users store.UserRepository) grpc.UnaryHandler {
				return func(ctx context.Context, req any) (any, error) {
					return service.NewMissionServiceServer(users, oneSession{}, holder).ReceiveMissionRewardsById(ctx, req.(*pb.ReceiveMissionRewardsByIdRequest))
				}
			}},
		{"quest", pb.QuestService_FinishEventQuest_FullMethodName, &pb.FinishEventQuestRequest{QuestId: questId},
			func(u *store.UserState) { quests.HandleEventQuestStart(u, 0, questId, false, 1, gametime.NowMillis()) },
			func(users store.UserRepository) grpc.UnaryHandler {
				return func(ctx context.Context, req any) (any, error) {
					return service.NewQuestServiceServer(users, oneSession{}, holder).FinishEventQuest(ctx, req.(*pb.FinishEventQuestRequest))
				}
			}},
	} {
		t.Run(c.name, func(t *testing.T) {
			db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
			if err != nil {
				t.Fatal(err)
			}
			defer db.Close()
			if err := migrations.Up(context.Background(), db); err != nil {
				t.Fatal(err)
			}
			users := sqlite.New(db, time.Now)
			uid, err := users.CreateUser("pieces", model.ClientPlatform{})
			if err != nil {
				t.Fatal(err)
			}
			if _, err := users.UpdateUser(uid, func(u *store.UserState) {
				// A save already in play: its mission rules are up to date.
				missions.Current().ReceiveMissions(u, quests.Granter, nil, gametime.NowMillis())
				c.setup(u)
				u.Materials[piece] = 9
			}); err != nil {
				t.Fatal(err)
			}

			info := &grpc.UnaryServerInfo{FullMethod: c.method}
			stream := &badgeStream{}
			ctx := grpc.NewContextWithServerTransportStream(signedIn(context.Background()), stream)
			resp, err := NewDiffInterceptor(users, oneSession{})(ctx, c.req, info, func(ctx context.Context, req any) (any, error) {
				return NewMissionInterceptor(users, oneSession{})(ctx, req, info, c.handler(users))
			})
			if err != nil {
				t.Fatal(err)
			}
			saved, err := users.LoadUser(uid)
			if err != nil {
				t.Fatal(err)
			}
			if saved.Materials[piece] != 0 || saved.Materials[whole] != 1 {
				t.Fatalf("%d pieces and %d whole items, want 0 and 1", saved.Materials[piece], saved.Materials[whole])
			}
			row := resp.(diffUserDataGetter).GetDiffUserData()["IUserPossessionAutoConvert"]
			if row == nil || !strings.Contains(row.UpdateRecordsJson, `"toPossessionId":312003`) {
				t.Fatalf("the reply has no conversion: %v", row)
			}
			if names := strings.Join(stream.trailer.Get("x-apb-update-user-data-names"), ","); !strings.Contains(names, "IUserPossessionAutoConvert") {
				t.Fatalf("the trailer does not name the conversion: %s", names)
			}
			if len(saved.Ext.AutoConverts) != 1 || saved.Ext.AutoConverts[0].FromCount != 10 {
				t.Fatalf("saved conversions %+v", saved.Ext.AutoConverts)
			}
		})
	}
}
