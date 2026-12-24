package mobile

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/types/known/emptypb"
)

// The Arena against computer players through the real server and
// interceptors. Use a fresh player so a previously saved defense deck,
// streak or attack log cannot change what the first visit returns.
func TestArenaEndToEnd(t *testing.T) {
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
	// Earn the starter equipment and let the menu tutorial build quest
	// deck 1. The first Arena visit should copy it to the defense deck.
	if _, err := pb.NewUserServiceClient(conn).RegisterUser(ctx, &pb.RegisterUserRequest{Uuid: "arena-test"}); err != nil {
		t.Fatal(err)
	}
	ctx = signedIn(t, ctx, conn, "arena-test")
	quest := pb.NewQuestServiceClient(conn)
	if _, err := quest.StartMainQuest(ctx, &pb.StartMainQuestRequest{QuestId: 2, IsMainFlow: true, UserDeckNumber: 1}); err != nil {
		t.Fatal(err)
	}
	if _, err := quest.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: 2, IsMainFlow: true}); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewTutorialServiceClient(conn).SetTutorialProgress(ctx, &pb.SetTutorialProgressRequest{
		TutorialType: int32(model.TutorialTypeMenuFirst), ProgressPhase: 20,
	}); err != nil {
		t.Fatal(err)
	}
	arena := pb.NewPvpServiceClient(conn)

	top, err := arena.GetTopData(ctx, &emptypb.Empty{})
	if err != nil {
		t.Fatal(err)
	}
	if top.CurrentSeasonId == 0 || top.Rank == 0 {
		t.Fatalf("top data: %+v", top)
	}
	if top.DiffUserData["IUserDeck"] == nil || top.DiffUserData["IUserPvpDefenseDeck"] == nil {
		t.Fatalf("first visit makes no Arena deck: %v", keys(top.DiffUserData))
	}
	if _, err := pb.NewDeckServiceClient(conn).SetPvpDefenseDeck(ctx, &pb.SetPvpDefenseDeckRequest{UserDeckNumber: 1, DeckPower: &pb.DeckPower{Power: 1234}}); err != nil {
		t.Fatal(err)
	}
	list, err := arena.GetMatchingList(ctx, &emptypb.Empty{})
	if err != nil {
		t.Fatal(err)
	}
	if len(list.Matching) != 3 || list.Matching[0].Name == "" || list.Matching[0].DeckPower == 0 || len(list.Matching[0].DeckMainWeaponAttributeType) != 3 {
		t.Fatalf("matching list: %+v", list.Matching)
	}
	refreshed, err := arena.UpdateMatchingList(ctx, &emptypb.Empty{})
	if err != nil || len(refreshed.Matching) != 3 || refreshed.DiffUserData["IUserPvpStatus"] == nil {
		t.Fatalf("refresh: %v %+v %v", err, refreshed.GetMatching(), keys(refreshed.GetDiffUserData()))
	}
	opponent := refreshed.Matching[0]
	start, err := arena.StartBattle(ctx, &pb.StartBattleRequest{OpponentPlayerId: opponent.PlayerId, UseDeckNumber: 1})
	if err != nil {
		t.Fatal(err)
	}
	if len(start.OpponentDeckCharacter) != 3 || start.OpponentDeckCharacter[0].GetCostume().GetCostumeId() == 0 || start.OpponentDeckCharacter[0].GetMainWeapon().GetWeaponId() == 0 {
		t.Fatalf("opponent deck: %+v", start.OpponentDeckCharacter)
	}
	finish, err := arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: opponent.PlayerId, IsVictory: true})
	if err != nil {
		t.Fatal(err)
	}
	if finish.AfterPvpPoint <= finish.BeforePvpPoint || finish.PvpGradeOneMatchRewardId == 0 || finish.PvpGradeGroupId == 0 {
		t.Fatalf("finish: %+v", finish)
	}
	t.Logf("beat %s: points %d -> %d, rank %d -> %d, reward %d", opponent.Name, finish.BeforePvpPoint, finish.AfterPvpPoint, finish.BeforeRank, finish.AfterRank, finish.PvpGradeOneMatchRewardId)
	if finish.DiffUserData["IUserConsumableItem"] == nil && finish.DiffUserData["IUserMaterial"] == nil {
		t.Fatalf("win reward not paid: %v", keys(finish.DiffUserData))
	}
	// Three new opponents after the battle, near the new rank and free of charge.
	ids := func(list []*pb.MatchingOpponent) []int64 {
		out := make([]int64, len(list))
		for i, o := range list {
			out[i] = o.PlayerId
		}
		return out
	}
	battlePoints := func() string {
		r, err := pb.NewDataServiceClient(conn).GetUserData(ctx, &pb.UserDataGetRequest{TableName: []string{"IUserPvpStatus"}})
		if err != nil {
			t.Fatal(err)
		}
		_, rest, _ := strings.Cut(r.UserDataJson["IUserPvpStatus"], `"staminaMilliValue":`)
		value, _, _ := strings.Cut(rest, ",")
		return value
	}
	renewed := func(before []*pb.MatchingOpponent, rank int32) []*pb.MatchingOpponent {
		t.Helper()
		points := battlePoints()
		r, err := arena.GetMatchingList(ctx, &emptypb.Empty{})
		if err != nil || len(r.Matching) != 3 {
			t.Fatalf("list after a battle: %v %+v", err, r.GetMatching())
		}
		for _, o := range r.Matching {
			if slices.Contains(ids(before), o.PlayerId) {
				t.Fatalf("%s is still on the list: %v, then %v", o.Name, ids(before), ids(r.Matching))
			}
			if o.Rank < rank-600 || o.Rank > rank+600 {
				t.Fatalf("%s is rank %d, far from the player's %d", o.Name, o.Rank, rank)
			}
		}
		if now := battlePoints(); points == "" || now != points {
			t.Fatalf("the new list cost battle points: %q, then %q", points, now)
		}
		return r.Matching
	}
	next := renewed(refreshed.Matching, finish.AfterRank)

	ranking, err := arena.GetRanking(ctx, &pb.GetRankingRequest{RankFrom: 1})
	if err != nil || len(ranking.RankingUser) == 0 || ranking.RankingUser[0].Rank != 1 || ranking.RankingPosition != finish.AfterRank {
		t.Fatalf("ranking: %v %+v", err, ranking)
	}
	around, err := arena.GetRanking(ctx, &pb.GetRankingRequest{RankFrom: ranking.RankingPosition - 2})
	if err != nil {
		t.Fatal(err)
	}
	foundSelf := false
	for _, r := range around.RankingUser {
		foundSelf = foundSelf || r.PvpPoint == finish.AfterPvpPoint && r.Rank == finish.AfterRank && r.PlayerId < 1_000_000
	}
	if !foundSelf {
		t.Fatalf("player not in the ranking around rank %d: %+v", ranking.RankingPosition, around.RankingUser[:3])
	}
	result, err := arena.GetSeasonResult(ctx, &emptypb.Empty{})
	if err != nil || result.AttackWinCount != 1 || result.AttackPvpPoint != finish.AfterPvpPoint /* upstream: total less defence gains */ {
		t.Fatalf("season result: %v %+v", err, result)
	}
	attacks, err := arena.GetAttackLogList(ctx, &emptypb.Empty{})
	if err != nil || len(attacks.AttackLog) != 1 || !attacks.AttackLog[0].IsVictory || attacks.AttackLog[0].Name != opponent.Name || len(attacks.AttackLog[0].DeckCostumeId) != 3 {
		t.Fatalf("attack log: %v %+v", err, attacks.GetAttackLog())
	}
	if _, err := arena.GetDefenseLogList(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}
	if _, err := pb.NewRewardServiceClient(conn).ReceivePvpReward(ctx, &emptypb.Empty{}); err != nil {
		t.Fatal(err)
	}

	users := pb.NewUserServiceClient(conn)
	cpu, err := users.GetUserProfile(ctx, &pb.GetUserProfileRequest{PlayerId: opponent.PlayerId})
	if err != nil || cpu.Name != opponent.Name || len(cpu.LatestUsedDeck.GetDeckCharacter()) != 3 || cpu.PvpInfo.GetCurrentGradeId() == 0 {
		t.Fatalf("computer player profile: %v %+v", err, cpu)
	}
	if cpu.Level <= 1 || cpu.LatestUsedDeck.GetPower() <= 0 {
		t.Fatalf("computer player level %d, power %d", cpu.Level, cpu.LatestUsedDeck.GetPower())
	}
	me, err := users.GetUserProfile(ctx, &pb.GetUserProfileRequest{})
	if err != nil || me.PvpInfo.GetCurrentRank() != finish.AfterRank || me.PvpInfo.GetCurrentGradeId() == 0 {
		t.Fatalf("own profile Arena info: %v %+v", err, me.GetPvpInfo())
	}
	// Play history: every counter; the Arena match just played counts.
	history := me.GetGamePlayHistory().GetHistoryItem()
	if len(history) != 29 || history[18].HistoryItemId != 19 || history[18].Count < 1 {
		t.Fatalf("play history: %v", history)
	}
	// The pedometer's walk distance (play history 13) adds up what the cage reports.
	if _, err := pb.NewMissionServiceClient(conn).UpdateMissionProgress(ctx, &pb.UpdateMissionProgressRequest{CageMeasurableValues: &pb.CageMeasurableValues{RunningDistanceMeters: 75}}); err != nil {
		t.Fatal(err)
	}
	if note, err := users.GetUserGamePlayNote(ctx, &pb.GetUserGamePlayNoteRequest{GamePlayHistoryTypeId: 13}); err != nil || note.ProgressValue < 75 {
		t.Fatalf("walk distance: %v %+v", err, note)
	}

	tables, err := pb.NewDataServiceClient(conn).GetUserData(ctx, &pb.UserDataGetRequest{TableName: []string{"IUserPvpStatus", "IUserPvpDefenseDeck", "IUserPvpWeeklyResult"}})
	if err != nil {
		t.Fatal(err)
	}
	for table, json := range tables.UserDataJson {
		t.Logf("%s: %.300s", table, json)
	}
	if !strings.Contains(tables.UserDataJson["IUserPvpStatus"], `"winStreakCount":1`) || !strings.Contains(tables.UserDataJson["IUserPvpDefenseDeck"], `"userDeckNumber":1`) {
		t.Fatal("Arena tables do not show the battle or the defense deck")
	}

	// A lost battle renews the list too. A finish without a battle leaves it.
	if _, err := arena.StartBattle(ctx, &pb.StartBattleRequest{OpponentPlayerId: next[1].PlayerId, UseDeckNumber: 1}); err != nil {
		t.Fatalf("fight a new opponent: %v", err)
	}
	lost, err := arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: next[1].PlayerId})
	if err != nil || lost.AfterPvpPoint > lost.BeforePvpPoint {
		t.Fatalf("defeat: %v %+v", err, lost)
	}
	last := renewed(next, lost.AfterRank)
	if _, err := arena.FinishBattle(ctx, &pb.FinishBattleRequest{OpponentPlayerId: last[0].PlayerId, IsVictory: true}); err != nil {
		t.Fatal(err)
	}
	if same, err := arena.GetMatchingList(ctx, &emptypb.Empty{}); err != nil || !slices.Equal(ids(same.Matching), ids(last)) {
		t.Fatalf("the list changed without a battle: %v %v, then %v", err, ids(last), ids(same.GetMatching()))
	}
}

// signedIn signs uuid in and returns ctx carrying its session key, as the
// game sends it: the server refuses game calls without one.
func signedIn(t *testing.T, ctx context.Context, conn *grpc.ClientConn, uuid string) context.Context {
	t.Helper()
	r, err := pb.NewUserServiceClient(conn).Auth(ctx, &pb.AuthUserRequest{Uuid: uuid})
	if err != nil {
		t.Fatal(err)
	}
	return metadata.NewOutgoingContext(ctx, metadata.Pairs("x-apb-session-key", r.SessionKey))
}
