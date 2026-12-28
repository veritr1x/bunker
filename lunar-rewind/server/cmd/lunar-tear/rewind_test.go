package main

import (
	"context"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"reflect"
	"testing"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/types/known/emptypb"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/interceptor"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"
)

// Run the actual authenticated service and the plain server's quest handlers.
// Each direction uses a separate player in the same server database.
func TestRemoteRewind(t *testing.T) {
	for _, env := range []string{"BUNKER_TEST_MASTER", "BUNKER_TEST_MASTER_JP"} {
		t.Run(env, func(t *testing.T) {
			path := os.Getenv(env)
			if path == "" {
				t.Skip("set " + env + " to test with game data")
			}
			holder, err := runtime.NewHolder(path)
			if err != nil {
				t.Fatal(err)
			}
			p, err := masterdata.LoadStoryPath()
			if err != nil {
				t.Fatal(err)
			}
			db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
			if err != nil {
				t.Fatal(err)
			}
			defer db.Close()
			if err := migrations.Up(context.Background(), db); err != nil {
				t.Fatal(err)
			}
			users := sqlite.New(db, nil)
			users.SetUserUpdateHook(holder.EvaluateMissions)
			listen, err := net.Listen("tcp", "127.0.0.1:0")
			if err != nil {
				t.Fatal(err)
			}
			srv := grpc.NewServer(grpc.ChainUnaryInterceptor(interceptor.NewSessionInterceptor(users), interceptor.NewDiffInterceptor(users, users)))
			registerServices(srv, listen.Addr().String(), "", "", users, holder, false)
			go srv.Serve(listen)
			defer srv.Stop()
			conn, err := grpc.NewClient(listen.Addr().String(), grpc.WithTransportCredentials(insecure.NewCredentials()))
			if err != nil {
				t.Fatal(err)
			}
			defer conn.Close()
			client := pb.NewStoryRewindClient(conn)
			quests := pb.NewQuestServiceClient(conn)
			load := func(id int64) store.UserState {
				t.Helper()
				u, err := users.LoadUser(id)
				if err != nil {
					t.Fatal(err)
				}
				return u
			}
			session := func(name string) context.Context {
				t.Helper()
				s, err := users.CreateSession(name, time.Hour)
				if err != nil {
					t.Fatal(err)
				}
				return metadata.AppendToOutgoingContext(context.Background(), "x-apb-session-key", s.SessionKey)
			}
			otherID, err := users.CreateUser("bystander", model.DefaultPlatform)
			if err != nil {
				t.Fatal(err)
			}
			bystander := load(otherID)
			for _, played := range []int32{2, 3} {
				t.Run(fmt.Sprintf("route_%d_to_%d", played, 5-played), func(t *testing.T) {
					name := fmt.Sprintf("player-%d", played)
					id, err := users.CreateUser(name, model.DefaultPlatform)
					if err != nil {
						t.Fatal(err)
					}
					h := holder.Get().QuestHandler
					other := 5 - played
					target := &pb.RewindTarget{Quest: p.Chapters[other][0].QuestIds[0], Route: other}
					// Pay real rewards once on the original path through Season 3.
					paid := 0
					_, err = users.UpdateUser(id, func(u *store.UserState) {
						u.Costumes["starter"] = store.CostumeState{CostumeId: 10100, UserCostumeUuid: "starter"}
						u.Materials[50] = 42
						for _, ch := range p.Chapters[played] {
							for _, q := range ch.QuestIds {
								h.HandleQuestStart(u, q, false, true, 1, 1000)
								gain := h.HandleQuestFinish(u, q, false, false, 1001)
								paid += len(gain.FirstClearRewards)
							}
						}
						for _, q := range []int32{500, 501} {
							h.HandleQuestStart(u, q, false, true, 1, 1100)
							h.HandleQuestFinish(u, q, false, false, 1101)
						}
						h.HandleMainFlowSceneProgress(u, p.FirstScene[502], 1200)
					})
					if err != nil {
						t.Fatal(err)
					}
					before := load(id)
					if paid == 0 || before.MainQuest.MainQuestSeasonId != 3 || before.Gem.FreeGem == 0 {
						t.Fatalf("invalid original route: %d, %+v", paid, before.MainQuest)
					}
					if _, err := client.Preview(context.Background(), target); err == nil {
						t.Fatal("unauthenticated preview")
					}
					ctx := session(name)
					review, err := client.Preview(ctx, target)
					if err != nil {
						t.Fatal(err)
					}
					if review.ResetCount != 64 || review.Carried != 0 || !reflect.DeepEqual(before, load(id)) {
						t.Fatalf("preview %v changed save or counted wrong clears", review)
					}
					apply := &pb.RewindConfirmation{Target: target, Ticket: review.Ticket}
					if _, err := client.Apply(session("bystander"), apply); err == nil {
						t.Fatal("cross-player ticket worked")
					}
					if _, err := client.Apply(ctx, &pb.RewindConfirmation{Target: &pb.RewindTarget{Quest: 1}, Ticket: review.Ticket}); err == nil {
						t.Fatal("changed a reviewed destination")
					}
					if _, err := users.UpdateUser(id, func(u *store.UserState) { u.MainQuest.HeadQuestSceneId = p.FirstScene[501] }); err != nil {
						t.Fatal(err)
					}
					if _, err := client.Apply(ctx, apply); err == nil {
						t.Fatal("stale confirmation worked")
					}
					if _, err := users.UpdateUser(id, func(u *store.UserState) { u.MainQuest = before.MainQuest }); err != nil {
						t.Fatal(err)
					}
					review, err = client.Preview(ctx, target)
					if err != nil {
						t.Fatal(err)
					}
					apply.Ticket = review.Ticket
					before = load(id)
					if _, err := client.Apply(session(name), apply); err != nil {
						t.Fatal(err)
					}
					if _, err := client.Apply(ctx, apply); err == nil {
						t.Fatal("same confirmation worked twice")
					}
					after := load(id)
					if after.MainQuest.HeadQuestSceneId != p.FirstScene[target.Quest] || after.MainQuest.CurrentMainQuestRouteId != other || after.MainQuest.MainQuestSeasonId != 2 || after.MainQuest.CurrentQuestFlowType != int32(model.QuestFlowTypeMainFlow) {
						t.Fatal(after.MainQuest)
					}
					expected := before
					expected.MainQuest, expected.Quests, expected.QuestMissions, expected.PortalCageStatus = after.MainQuest, after.Quests, after.QuestMissions, after.PortalCageStatus
					if !reflect.DeepEqual(expected, after) {
						t.Fatal("inventory or unrelated player fields changed")
					}
					ctx = session(name)
					receipts, err := client.Receipts(ctx, &emptypb.Empty{})
					if err != nil || len(receipts.GetQuest()) != 126 {
						t.Fatalf("wanted both sets of 62 paid quests plus 2 in Season 3, got %d (%v)", len(receipts.GetQuest()), err)
					}
					count := 0
					for _, ch := range p.Chapters[other] {
						for _, q := range ch.QuestIds {
							if _, err := quests.StartMainQuest(ctx, &pb.StartMainQuestRequest{QuestId: q, IsMainFlow: true, UserDeckNumber: 1}); err != nil {
								t.Fatal(err)
							}
							if _, err := quests.UpdateMainFlowSceneProgress(ctx, &pb.UpdateMainFlowSceneProgressRequest{QuestSceneId: p.FirstScene[q]}); err != nil {
								t.Fatal(err)
							}
							finish, err := quests.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: q, IsMainFlow: true})
							if err != nil {
								t.Fatal(err)
							}
							if len(finish.FirstClearReward)+len(finish.MissionClearReward)+len(finish.MissionClearCompleteReward)+len(finish.ReplayFlowFirstClearReward) != 0 {
								t.Fatalf("quest %d paid twice: %v %v %v", q, finish.FirstClearReward, finish.MissionClearReward, finish.MissionClearCompleteReward)
							}
							count++
						}
					}
					end := load(id)
					if count != 62 || end.Gem != before.Gem || len(end.Weapons) != len(before.Weapons) || len(end.Costumes) != len(before.Costumes) || h.SeasonRoutesFor(&end)[2] != other {
						t.Fatalf("wrong route or extra rewards: %d quests, gems %v -> %v", count, before.Gem, end.Gem)
					}
					if !reflect.DeepEqual(bystander, load(otherID)) {
						t.Fatal("other player changed")
					}
					if err := users.RestoreRewind(id); err != nil {
						t.Fatal(err)
					}
					if !reflect.DeepEqual(before, load(id)) {
						t.Fatal("backup did not restore the original player")
					}
				})
			}
		})
	}
}
