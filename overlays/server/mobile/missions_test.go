package mobile

import (
	"context"
	"database/sql"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/types/known/emptypb"
	_ "modernc.org/sqlite"
)

// Bunker's mission tracking and added handlers through the real server and
// interceptors. Needs LUNAR_TEST_MASTER (patched master data) and
// LUNAR_TEST_SAVE (a game.db with a player); the save is copied.
func TestMissionsEndToEnd(t *testing.T) {
	master, save := os.Getenv("LUNAR_TEST_MASTER"), os.Getenv("LUNAR_TEST_SAVE")
	if master == "" || save == "" {
		t.Skip("set LUNAR_TEST_MASTER and LUNAR_TEST_SAVE")
	}
	root, top := t.TempDir(), t.TempDir()
	data := filepath.Join(top, "saves")
	os.MkdirAll(data, 0700)
	// LUNAR_TEST_ARCHIVE (optional): an Archive database, for names on the details page.
	if archive := os.Getenv("LUNAR_TEST_ARCHIVE"); archive != "" {
		a, err := os.ReadFile(archive)
		if err != nil {
			t.Fatal(err)
		}
		os.MkdirAll(filepath.Join(top, "archive"), 0700)
		os.WriteFile(filepath.Join(top, "archive", "archive.db"), a, 0600)
	}
	os.MkdirAll(filepath.Join(root, "assets/release"), 0700)
	os.MkdirAll(filepath.Join(root, "assets/revisions/0/android"), 0700)
	b, err := os.ReadFile(master)
	if err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(root, "assets/release", MasterName), b, 0600)
	os.WriteFile(filepath.Join(root, "assets/revisions/0/android/list.bin"), []byte{0x08, 0x01}, 0600)
	s, err := os.ReadFile(save)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(data, "game.db"), s, 0600); err != nil {
		t.Fatal(err)
	}
	// The save is copied without its version file, so startup snapshots it.
	previous := currentBackupDir()
	SetBackupDir(t.TempDir())
	t.Cleanup(func() { SetBackupDir(previous) })
	useTestPorts(t)
	if err := Start(data, root); err != nil {
		t.Fatal(err)
	}
	defer Stop()

	conn, err := grpc.NewClient(local(8003), grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	var uuid string
	if err := func() error {
		db, err := sql.Open("sqlite", filepath.Join(data, "game.db"))
		if err != nil {
			return err
		}
		defer db.Close()
		return db.QueryRow("SELECT uuid FROM users ORDER BY user_id LIMIT 1").Scan(&uuid)
	}(); err != nil {
		t.Fatal(err)
	}
	ctx = signedIn(t, ctx, conn, uuid)
	missions := pb.NewMissionServiceClient(conn)

	// Walking in the Cage counts for "Walk N km in The Cage"; the first request also backfills.
	upd, err := missions.UpdateMissionProgress(ctx, &pb.UpdateMissionProgressRequest{
		CageMeasurableValues: &pb.CageMeasurableValues{RunningDistanceMeters: 5000, MamaTappedCount: 50},
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := upd.DiffUserData["IUserMission"]; !ok {
		t.Fatalf("no IUserMission in the diff: %v", keys(upd.DiffUserData))
	}

	db, err := sql.Open("sqlite", filepath.Join(data, "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	var cleared []int32
	rows, err := db.Query(`SELECT mission_id FROM user_missions WHERE mission_progress_status_type = 2`)
	if err != nil {
		t.Fatal(err)
	}
	for rows.Next() {
		var id int32
		rows.Scan(&id)
		cleared = append(cleared, id)
	}
	rows.Close()
	t.Logf("%d missions cleared after the first request", len(cleared))
	if len(cleared) == 0 {
		t.Fatal("nothing cleared")
	}

	got, err := missions.ReceiveMissionRewardsById(ctx, &pb.ReceiveMissionRewardsByIdRequest{MissionId: cleared})
	if err != nil {
		t.Fatal(err)
	}
	if len(got.ReceivedPossession) == 0 || got.DiffUserData["IUserMission"] == nil {
		t.Fatalf("rewards: %d, diff %v", len(got.ReceivedPossession), keys(got.DiffUserData))
	}
	t.Logf("received %d rewards; diff tables %v", len(got.ReceivedPossession), keys(got.DiffUserData))

	if _, err := missions.ReceiveMissionPassRewards(ctx, &pb.ReceiveMissionPassRewardsRequest{MissionPassId: 10012}); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewRewardServiceClient(conn).ReceiveMissionPassRemainingReward(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewRewardServiceClient(conn).ReceiveLabyrinthSeasonReward(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewIndividualPopServiceClient(conn).GetUnreadPop(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewPortalCageServiceClient(conn).GetDropItem(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	friends := pb.NewFriendServiceClient(conn)
	if _, err := friends.BulkCheerFriend(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	// Bunker's offline friends: a recommended computer player accepts at once.
	recommended, err := friends.SearchRecommendedUsers(ctx, &emptypb.Empty{})
	if err != nil || len(recommended.Users) == 0 {
		t.Fatalf("recommended users: %v %v", err, recommended.GetUsers())
	}
	if _, err := friends.SendFriendRequest(ctx, &pb.SendFriendRequestRequest{PlayerId: recommended.Users[0].PlayerId}); err != nil {
		t.Fatal(err)
	}
	list, err := friends.GetFriendList(ctx, &pb.GetFriendListRequest{})
	if err != nil {
		t.Fatal(err)
	}
	befriended := false
	for _, f := range list.FriendUser {
		befriended = befriended || f.PlayerId == recommended.Users[0].PlayerId
	}
	if !befriended {
		t.Fatalf("%s is not a friend after the request: %+v", recommended.Users[0].UserName, list.FriendUser)
	}

	quest := pb.NewQuestServiceClient(conn)
	// The day's set pays only once its quests are cleared (one set a day in the
	// patched master data); none of them is cleared yet.
	if _, err := quest.ReceiveDailyQuestGroupCompleteReward(ctx, &emptypb.Empty{}); status.Code(err) != codes.FailedPrecondition {
		t.Fatalf("daily set reward before its quests: %v", err)
	}

	// The first cleared quest that takes skip tickets (story quests take none).
	questRows, err := db.Query(`SELECT quest_id FROM user_quests WHERE clear_count > 0 ORDER BY quest_id`)
	if err != nil {
		t.Fatal(err)
	}
	var skippable []int32
	for questRows.Next() {
		var id int32
		if err := questRows.Scan(&id); err != nil {
			t.Fatal(err)
		}
		skippable = append(skippable, id)
	}
	questRows.Close()
	var questId int32
	var skip *pb.SkipQuestBulkResponse
	for _, id := range skippable {
		r, err := quest.SkipQuestBulk(ctx, &pb.SkipQuestBulkRequest{SkipQuestInfo: []*pb.SkipQuestInfo{{QuestId: id, SkipCount: 2}}, UserDeckNumber: 1})
		if err == nil {
			questId, skip = id, r
			break
		}
	}
	if skip == nil {
		t.Fatalf("no skippable quest of %d could be skipped", len(skippable))
	}
	if skip.DiffUserData["IUserQuest"] == nil {
		t.Fatalf("bulk skip changed no quest: %v", keys(skip.DiffUserData))
	}
	t.Logf("bulk skip of quest %d: diff tables %v", questId, keys(skip.DiffUserData))

	var costumeId int32
	if err := db.QueryRow(`SELECT costume_id FROM user_costumes LIMIT 1`).Scan(&costumeId); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewCostumeServiceClient(conn).RegisterLevelBonusConfirmed(ctx, &pb.RegisterLevelBonusConfirmedRequest{CostumeId: costumeId, Level: 99}); err != nil {
		t.Fatal(err)
	}
	if _, err := quest.SetQuestSceneChoice(ctx, &pb.SetQuestSceneChoiceRequest{QuestSceneId: 1113, ChoiceNumber: 2, QuestFlowType: 1}); err != nil {
		t.Fatal(err)
	}

	user, err := pb.NewDataServiceClient(conn).GetUserData(ctx, &pb.UserDataGetRequest{TableName: []string{
		"IUserMissionPassPoint", "IUserQuestSceneChoice", "IUserQuestSceneChoiceHistory", "IUserCostumeLevelBonusReleaseStatus", "IUserEventQuestDailyGroupCompleteReward",
	}})
	if err != nil {
		t.Fatal(err)
	}
	for table, json := range user.UserDataJson {
		t.Logf("%s: %.200s", table, json)
	}
	if user.UserDataJson["IUserQuestSceneChoice"] == "[]" || user.UserDataJson["IUserEventQuestDailyGroupCompleteReward"] == "[]" {
		t.Fatal("story choice or daily set reward missing from the user data")
	}
	// The game's Rates page shows the rates from Pod Programs > Summon rates.
	os.WriteFile(filepath.Join(data, "gacha_rates.json"), []byte(`{"fourStarPercent":12,"threeStarPercent":20,"fourStarCostumeShare":50,"threeStarCostumeShare":50,"featuredPercent":35,"stepUpBoost":true,"multiMinRarity":3}`), 0600)
	resp, err := http.Get("http://" + local(8080) + "/gacha-rate?gachaId=1&tab=Rate")
	if err != nil {
		t.Fatal(err)
	}
	page, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if !strings.Contains(string(page), "<td>★4 costume</td><td>6%</td>") {
		t.Fatalf("rates page does not show the saved rates: %.400s", page)
	}
	// The banner's Details button lists its costs and items with their rates.
	resp, err = http.Get("http://" + local(8080) + "/web/en/gacha-details?gachaId=45&userId=1")
	if err != nil {
		t.Fatal(err)
	}
	page, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	for _, want := range []string{"<h2>Cost</h2>", "3,000 gems", "1 guaranteed ★3 or higher", "<h2>Exchange</h2>", "<h2>Featured</h2>", "<h2>All items</h2>"} {
		if !strings.Contains(string(page), want) {
			t.Fatalf("details page has no %q: %.600s", want, page)
		}
	}
	if os.Getenv("LUNAR_TEST_ARCHIVE") != "" && !strings.Contains(string(page), "NieR:Automata Crossover Summons Vol. 1") {
		t.Fatalf("details page has no banner name: %.400s", page)
	}
	if out := os.Getenv("LUNAR_TEST_DETAILS_OUT"); out != "" {
		os.WriteFile(out, page, 0600)
	}
}

func keys(m map[string]*pb.DiffData) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	return out
}
