package service

import (
	"context"
	"sort"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"

	emptypb "google.golang.org/protobuf/types/known/emptypb"
)

const bigHuntDay = int64(24 * 60 * 60 * 1000)

// bigHuntSetup opens the first Subjugation schedule (three days in) and picks a
// boss quest with one of its battles.
func bigHuntSetup(t *testing.T) (*runtime.Holder, *memUsers, masterdata.BigHuntBossQuestRow, int32) {
	t.Helper()
	holder, users := harness(t)
	schedules := table[masterdata.EntityMBigHuntSchedule]("m_big_hunt_schedule")
	if len(schedules) == 0 {
		t.Fatal("no Subjugation schedule")
	}
	sort.Slice(schedules, func(i, j int) bool { return schedules[i].ChallengeStartDatetime < schedules[j].ChallengeStartDatetime })
	setClock(t, schedules[0].ChallengeStartDatetime+3*bigHuntDay)

	cat := holder.Get().BigHunt
	groups := table[masterdata.EntityMBigHuntQuestGroup]("m_big_hunt_quest_group")
	ids := make([]int32, 0, len(cat.BossQuestById))
	for id := range cat.BossQuestById {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	for _, id := range ids {
		bq := cat.BossQuestById[id]
		for _, g := range groups {
			if g.BigHuntQuestGroupId == bq.BigHuntQuestGroupId {
				if _, ok := cat.QuestById[g.BigHuntQuestId]; ok {
					return holder, users, bq, g.BigHuntQuestId
				}
			}
		}
	}
	t.Fatal("no boss quest with a battle")
	return nil, nil, masterdata.BigHuntBossQuestRow{}, 0
}

func bigHuntAttributes(cat *masterdata.BigHuntCatalog) []int32 {
	seen := map[int32]bool{}
	var attrs []int32
	for _, b := range cat.BossByBossId {
		if !seen[b.AttributeType] {
			seen[b.AttributeType] = true
			attrs = append(attrs, b.AttributeType)
		}
	}
	sort.Slice(attrs, func(i, j int) bool { return attrs[i] < attrs[j] })
	return attrs
}

// The weekly reward pays last week's best scores, once, and only for a week
// the player played; this week's scores wait for next week (Lunar Tear
// 8e5048e).
func TestBigHuntWeeklyRewardPaysLastWeekOnce(t *testing.T) {
	holder, users, _, _ := bigHuntSetup(t)
	cat := holder.Get().BigHunt
	srv := NewRewardServiceServer(users, users, holder, nil)
	ctx := context.Background()
	week := gametime.WeeklyVersion(gametime.NowMillis())
	lastWeek := gametime.WeeklyVersion(week - 1)
	const lastScore, thisScore = int64(1_000_000_000_000), int64(5)

	want := map[[2]int32]int32{}
	for _, attr := range bigHuntAttributes(cat) {
		users.user.BigHuntWeeklyMaxScores[store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: lastWeek, AttributeType: attr}] = store.BigHuntWeeklyMaxScore{MaxScore: lastScore}
		users.user.BigHuntWeeklyMaxScores[store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: week, AttributeType: attr}] = store.BigHuntWeeklyMaxScore{MaxScore: thisScore}
		for _, it := range cat.TierRewards(cat.ResolveActiveWeeklyRewardGroupIdByAttr(attr, lastWeek), lastScore) {
			want[[2]int32{it.PossessionType, it.PossessionId}] += it.Count
		}
	}
	if len(want) == 0 {
		t.Fatal("no weekly reward in the master data")
	}

	// Last week was not played (no weekly status): nothing is paid.
	before := store.CloneUserState(users.user)
	resp, err := srv.ReceiveBigHuntReward(ctx, &emptypb.Empty{})
	if err != nil {
		t.Fatal(err)
	}
	if len(resp.LastWeekWeeklyScoreReward) != 0 || len(resp.WeeklyScoreReward) != 0 || resp.IsReceivedWeeklyScoreReward {
		t.Fatalf("unplayed week paid: %v", resp)
	}
	if users.user.Gem != before.Gem || len(users.user.ConsumableItems) != len(before.ConsumableItems) {
		t.Fatal("unplayed week granted something")
	}
	if _, ok := users.user.BigHuntWeeklyStatuses[lastWeek]; ok {
		t.Fatal("unplayed week marked")
	}

	// Last week was played: its rewards, equal items merged.
	users.user.BigHuntWeeklyStatuses[lastWeek] = store.BigHuntWeeklyStatus{}
	resp, err = srv.ReceiveBigHuntReward(ctx, &emptypb.Empty{})
	if err != nil {
		t.Fatal(err)
	}
	got := map[[2]int32]int32{}
	for _, r := range resp.LastWeekWeeklyScoreReward {
		k := [2]int32{r.PossessionType, r.PossessionId}
		if _, dup := got[k]; dup {
			t.Fatalf("item %v listed twice", k)
		}
		got[k] = r.Count
	}
	if len(got) != len(want) {
		t.Fatalf("paid %v, want %v", got, want)
	}
	for k, n := range want {
		if got[k] != n {
			t.Fatalf("paid %v, want %v", got, want)
		}
	}
	if !resp.IsReceivedWeeklyScoreReward || !users.user.BigHuntWeeklyStatuses[lastWeek].IsReceivedWeeklyReward {
		t.Fatalf("not marked received: %v %+v", resp.IsReceivedWeeklyScoreReward, users.user.BigHuntWeeklyStatuses[lastWeek])
	}
	for _, r := range resp.WeeklyScoreResult {
		if r.BeforeMaxScore != 0 || r.CurrentMaxScore != thisScore || r.AfterMaxScore != lastScore {
			t.Fatalf("score result %v", r)
		}
	}
	if len(resp.WeeklyScoreResult) != len(bigHuntAttributes(cat)) {
		t.Fatalf("%d score results", len(resp.WeeklyScoreResult))
	}

	// Once only.
	resp, err = srv.ReceiveBigHuntReward(ctx, &emptypb.Empty{})
	if err != nil || len(resp.LastWeekWeeklyScoreReward) != 0 || len(resp.WeeklyScoreReward) != 0 {
		t.Fatalf("paid twice: %v %v", resp, err)
	}
}

// A practice (dry-run) battle takes no daily challenge and finishes as a
// retire: no clear, no drops, no score rewards (Lunar Tear a014311).
func TestBigHuntPracticeIsARetire(t *testing.T) {
	holder, users, bq, questId := bigHuntSetup(t)
	srv := NewBigHuntServiceServer(users, users, holder)
	ctx := context.Background()
	quest := holder.Get().BigHunt.QuestById[questId].QuestId

	if _, err := srv.StartBigHuntQuest(ctx, &pb.StartBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId, UserDeckNumber: 1, IsDryRun: true}); err != nil {
		t.Fatal(err)
	}
	if n := users.user.BigHuntStatuses[bq.BigHuntBossQuestId].DailyChallengeCount; n != 0 {
		t.Fatalf("practice took %d daily challenges", n)
	}
	users.user.BigHuntBattleDetail.TotalDamage = 10_000_000
	before := store.CloneUserState(users.user)
	resp, err := srv.FinishBigHuntQuest(ctx, &pb.FinishBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId})
	if err != nil {
		t.Fatal(err)
	}
	if len(resp.ScoreReward) != 0 {
		t.Fatalf("practice paid %v", resp.ScoreReward)
	}
	q := users.user.Quests[quest]
	if q.ClearCount != before.Quests[quest].ClearCount || q.QuestStateType == model.UserQuestStateTypeCleared {
		t.Fatalf("practice cleared the quest: %+v", q)
	}
	if len(users.user.ConsumableItems) != len(before.ConsumableItems) || len(users.user.Materials) != len(before.Materials) {
		t.Fatal("practice dropped items")
	}
	for k, v := range users.user.ConsumableItems {
		if before.ConsumableItems[k] != v {
			t.Fatalf("practice changed item %d: %d -> %d", k, before.ConsumableItems[k], v)
		}
	}

	// A real battle still takes one.
	if _, err := srv.StartBigHuntQuest(ctx, &pb.StartBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId, UserDeckNumber: 1}); err != nil {
		t.Fatal(err)
	}
	if n := users.user.BigHuntStatuses[bq.BigHuntBossQuestId].DailyChallengeCount; n != 1 {
		t.Fatalf("battle took %d daily challenges", n)
	}
}

// A skip with no best score this season is refused before it takes a
// challenge; one with a best score records it as this week's score (Lunar
// Tear a014311).
func TestBigHuntSkipNeedsABestScore(t *testing.T) {
	holder, users, bq, _ := bigHuntSetup(t)
	cat := holder.Get().BigHunt
	srv := NewBigHuntServiceServer(users, users, holder)
	ctx := context.Background()
	now := gametime.NowMillis()

	if _, err := srv.SkipBigHuntQuest(ctx, &pb.SkipBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, SkipCount: 1}); err == nil {
		t.Fatal("skip without a best score allowed")
	}
	if st := users.user.BigHuntStatuses[bq.BigHuntBossQuestId]; st.DailyChallengeCount != 0 {
		t.Fatalf("refused skip took a challenge: %+v", st)
	}

	const best = int64(123_456)
	users.user.BigHuntScheduleMaxScores[store.BigHuntScheduleScoreKey{BigHuntScheduleId: cat.ScheduleAt(now), BigHuntBossId: bq.BigHuntBossId}] = store.BigHuntScheduleMaxScore{MaxScore: best}
	if _, err := srv.SkipBigHuntQuest(ctx, &pb.SkipBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, SkipCount: 1}); err != nil {
		t.Fatal(err)
	}
	if st := users.user.BigHuntStatuses[bq.BigHuntBossQuestId]; st.DailyChallengeCount != 1 {
		t.Fatalf("skip: %+v", st)
	}
	week := gametime.WeeklyVersion(now)
	attr := cat.BossByBossId[bq.BigHuntBossId].AttributeType
	if got := users.user.BigHuntWeeklyMaxScores[store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: week, AttributeType: attr}].MaxScore; got != best {
		t.Fatalf("weekly score after a skip %d, want %d", got, best)
	}
	if _, ok := users.user.BigHuntWeeklyStatuses[week]; !ok {
		t.Fatal("skip did not mark the week played")
	}
}

// A finished battle records the season's best as this week's score, even when
// the battle scored less (Lunar Tear a014311).
func TestBigHuntFinishRecordsTheSeasonBestWeekly(t *testing.T) {
	holder, users, bq, questId := bigHuntSetup(t)
	cat := holder.Get().BigHunt
	srv := NewBigHuntServiceServer(users, users, holder)
	ctx := context.Background()
	now := gametime.NowMillis()

	const best = int64(1_000_000_000)
	users.user.BigHuntScheduleMaxScores[store.BigHuntScheduleScoreKey{BigHuntScheduleId: cat.ScheduleAt(now), BigHuntBossId: bq.BigHuntBossId}] = store.BigHuntScheduleMaxScore{MaxScore: best}
	if _, err := srv.StartBigHuntQuest(ctx, &pb.StartBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId, UserDeckNumber: 1}); err != nil {
		t.Fatal(err)
	}
	users.user.BigHuntBattleDetail.TotalDamage = 100_000
	resp, err := srv.FinishBigHuntQuest(ctx, &pb.FinishBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId})
	if err != nil {
		t.Fatal(err)
	}
	if resp.ScoreInfo.UserScore >= best {
		t.Fatalf("battle scored %d", resp.ScoreInfo.UserScore)
	}
	week := gametime.WeeklyVersion(now)
	attr := cat.BossByBossId[bq.BigHuntBossId].AttributeType
	if got := users.user.BigHuntWeeklyMaxScores[store.BigHuntWeeklyScoreKey{BigHuntWeeklyVersion: week, AttributeType: attr}].MaxScore; got != best {
		t.Fatalf("weekly score %d, want the season best %d", got, best)
	}
	if _, ok := users.user.BigHuntWeeklyStatuses[week]; !ok {
		t.Fatal("battle did not mark the week played")
	}
}

// bigHuntRun starts and finishes one battle of totalDamage.
func bigHuntRun(t *testing.T, srv *BigHuntServiceServer, bq masterdata.BigHuntBossQuestRow, questId int32, users *memUsers, totalDamage int64, retire bool) *pb.FinishBigHuntQuestResponse {
	t.Helper()
	ctx := context.Background()
	if _, err := srv.StartBigHuntQuest(ctx, &pb.StartBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId, UserDeckNumber: 1}); err != nil {
		t.Fatal(err)
	}
	users.user.BigHuntBattleDetail.TotalDamage = totalDamage
	resp, err := srv.FinishBigHuntQuest(ctx, &pb.FinishBigHuntQuestRequest{BigHuntBossQuestId: bq.BigHuntBossQuestId, BigHuntQuestId: questId, IsRetired: retire})
	if err != nil {
		t.Fatal(err)
	}
	return resp
}

// The day's first battle of a boss pays the tier its score reaches; later
// battles that day pay nothing (Lunar Tear a014311).
func TestBigHuntOnlyTheDaysFirstRunPays(t *testing.T) {
	holder, users, bq, questId := bigHuntSetup(t)
	srv := NewBigHuntServiceServer(users, users, holder)
	const damage = int64(1_000_000_000_000)

	if resp := bigHuntRun(t, srv, bq, questId, users, damage, false); len(resp.ScoreReward) == 0 {
		t.Fatalf("first run paid nothing (score %d)", resp.ScoreInfo.UserScore)
	}
	if resp := bigHuntRun(t, srv, bq, questId, users, damage, false); len(resp.ScoreReward) != 0 {
		t.Fatalf("second run paid %v", resp.ScoreReward)
	}

	// The next day the first run pays again.
	setClock(t, gametime.NowMillis()+bigHuntDay)
	if resp := bigHuntRun(t, srv, bq, questId, users, damage, false); len(resp.ScoreReward) == 0 {
		t.Fatal("next day's first run paid nothing")
	}
}

// A retired first battle pays nothing (and uses the day's first attempt).
func TestBigHuntRetireDoesNotPay(t *testing.T) {
	holder, users, bq, questId := bigHuntSetup(t)
	srv := NewBigHuntServiceServer(users, users, holder)
	before := store.CloneUserState(users.user)
	if resp := bigHuntRun(t, srv, bq, questId, users, 1_000_000_000_000, true); len(resp.ScoreReward) != 0 {
		t.Fatalf("retire paid %v", resp.ScoreReward)
	}
	for k, v := range users.user.ConsumableItems {
		if before.ConsumableItems[k] != v {
			t.Fatalf("retire changed item %d: %d -> %d", k, before.ConsumableItems[k], v)
		}
	}
}

// Logging in pays no score tier: only the weekly reward, for last week.
func TestBigHuntLoginPaysNoScoreTier(t *testing.T) {
	holder, users, bq, _ := bigHuntSetup(t)
	cat := holder.Get().BigHunt
	srv := NewRewardServiceServer(users, users, holder, nil)
	users.user.BigHuntScheduleMaxScores[store.BigHuntScheduleScoreKey{BigHuntScheduleId: cat.ScheduleAt(gametime.NowMillis()), BigHuntBossId: bq.BigHuntBossId}] = store.BigHuntScheduleMaxScore{MaxScore: 1_000_000_000_000}
	before := store.CloneUserState(users.user)
	resp, err := srv.ReceiveBigHuntReward(context.Background(), &emptypb.Empty{})
	if err != nil {
		t.Fatal(err)
	}
	if len(resp.LastWeekWeeklyScoreReward) != 0 || len(resp.WeeklyScoreReward) != 0 {
		t.Fatalf("login paid %v", resp)
	}
	if users.user.Gem != before.Gem || len(users.user.ConsumableItems) != len(before.ConsumableItems) || len(users.user.Materials) != len(before.Materials) {
		t.Fatal("login granted something")
	}
	for k, v := range users.user.ConsumableItems {
		if before.ConsumableItems[k] != v {
			t.Fatalf("login changed item %d: %d -> %d", k, before.ConsumableItems[k], v)
		}
	}
}
