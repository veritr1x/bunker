package mobile

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/protobuf/types/known/emptypb"
)

// The calendar runs four weeks ahead and is turned off again, between two starts
// of the real server. The player collected this week's Arena reward and this
// season's on the later date: both can still be paid when the week and the
// season really end, and stamina and battle points count from now on.
func TestArenaAfterTheCalendarIsTurnedOff(t *testing.T) {
	master := os.Getenv("LUNAR_TEST_MASTER")
	if master == "" {
		t.Skip("set LUNAR_TEST_MASTER")
	}
	root, data := t.TempDir(), t.TempDir()
	os.MkdirAll(filepath.Join(root, "assets/release"), 0700)
	os.MkdirAll(filepath.Join(root, "assets/revisions/0/android"), 0700)
	b, err := os.ReadFile(master)
	if err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(root, "assets/release", MasterName), b, 0600)
	os.WriteFile(filepath.Join(root, "assets/revisions/0/android/list.bin"), []byte{0x08, 0x01}, 0600)
	useTestPorts(t)
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	signUp := true
	// play starts the server weeksAhead of the real date, signs in and stops it again.
	play := func(weeksAhead int64, visit func(context.Context, *grpc.ClientConn)) {
		t.Helper()
		calendar := filepath.Join(data, "calendar.json")
		if weeksAhead == 0 {
			check(os.RemoveAll(calendar))
		} else {
			check(os.WriteFile(calendar, fmt.Appendf(nil, `{"version":1,"loop":1,"loopStart":%d,"weeks":2000,"jumpMillis":%d,"speed":1}`,
				gametime.Launch, weeksAhead*7*24*3600*1000), 0600))
		}
		check(Start(data, root))
		defer Stop()
		conn, err := grpc.NewClient(local(8003), grpc.WithTransportCredentials(insecure.NewCredentials()))
		check(err)
		defer conn.Close()
		ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
		defer cancel()
		if signUp {
			_, err := pb.NewUserServiceClient(conn).RegisterUser(ctx, &pb.RegisterUserRequest{Uuid: "calendar-off"})
			check(err)
		}
		visit(signedIn(t, ctx, conn, "calendar-off"), conn)
		signUp = false
	}
	quest := func(ctx context.Context, conn *grpc.ClientConn) {
		t.Helper()
		quests := pb.NewQuestServiceClient(conn)
		_, err := quests.StartMainQuest(ctx, &pb.StartMainQuestRequest{QuestId: 2, IsMainFlow: true, UserDeckNumber: 1})
		check(err)
		_, err = quests.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: 2, IsMainFlow: true})
		check(err)
	}
	fight := func(ctx context.Context, conn *grpc.ClientConn) {
		t.Helper()
		arena := pb.NewPvpServiceClient(conn)
		_, err := arena.GetTopData(ctx, &emptypb.Empty{})
		check(err)
		list, err := arena.GetMatchingList(ctx, &emptypb.Empty{})
		check(err)
		opponent := list.Matching[0].PlayerId
		_, err = arena.StartBattle(ctx, &pb.StartBattleRequest{OpponentPlayerId: opponent, UseDeckNumber: 1})
		check(err)
		_, err = arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: opponent, IsVictory: true})
		check(err)
	}
	collect := func(ctx context.Context, conn *grpc.ClientConn) *pb.ReceivePvpRewardResponse {
		t.Helper()
		r, err := pb.NewRewardServiceClient(conn).ReceivePvpReward(ctx, &emptypb.Empty{})
		check(err)
		return r
	}
	weekly := func(r *pb.ReceivePvpRewardResponse) bool {
		return r.WeeklyGradeResult != nil || r.WeeklyRankResult != nil
	}
	// The game's own copy of a status table.
	type status struct {
		StaminaUpdateDatetime          int64
		LatestRewardReceivePvpSeasonId int32
	}
	shown := func(ctx context.Context, conn *grpc.ClientConn, table string) status {
		t.Helper()
		r, err := pb.NewDataServiceClient(conn).GetUserData(ctx, &pb.UserDataGetRequest{TableName: []string{table}})
		check(err)
		var rows []status
		if err := json.Unmarshal([]byte(r.UserDataJson[table]), &rows); err != nil || len(rows) != 1 {
			t.Fatalf("%s: %v %.200s", table, err, r.UserDataJson[table])
		}
		return rows[0]
	}

	var season int32 // the one running now: it lasts four weeks
	play(0, func(ctx context.Context, conn *grpc.ClientConn) {
		// The starter equipment and the deck the first Arena visit copies, as in TestArenaEndToEnd.
		quest(ctx, conn)
		_, err := pb.NewTutorialServiceClient(conn).SetTutorialProgress(ctx, &pb.SetTutorialProgressRequest{TutorialType: int32(model.TutorialTypeMenuFirst), ProgressPhase: 20})
		check(err)
		fight(ctx, conn)
	})
	play(4, func(ctx context.Context, conn *grpc.ClientConn) {
		r := collect(ctx, conn)
		if !weekly(r) || r.SeasonRankResult == nil {
			t.Fatalf("rewards on the later date: %v, want the week's and the season's", r)
		}
		season = r.SeasonRankResult.TargetSeasonId
		quest(ctx, conn)
		fight(ctx, conn)
	})
	play(0, func(ctx context.Context, conn *grpc.ClientConn) {
		for _, table := range []string{"IUserStatus", "IUserPvpStatus"} {
			if at := time.UnixMilli(shown(ctx, conn, table).StaminaUpdateDatetime); at.After(time.Now()) {
				t.Errorf("%s counts from %v, which is still to come", table, at)
			}
		}
		if shown(ctx, conn, "IUserPvpStatus").LatestRewardReceivePvpSeasonId == season {
			t.Errorf("season %d is running again, but the game will not ask for its reward", season)
		}
		if weekly(collect(ctx, conn)) {
			t.Error("a weekly reward before the week is over")
		}
		fight(ctx, conn)
	})
	play(1, func(ctx context.Context, conn *grpc.ClientConn) {
		if !weekly(collect(ctx, conn)) {
			t.Error("the week after the calendar was turned off pays no reward")
		}
		if weekly(collect(ctx, conn)) {
			t.Error("the week pays twice")
		}
	})
}
