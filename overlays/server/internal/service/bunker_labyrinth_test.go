package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/store"
)

func TestLabyrinthSeasonsMoveOn(t *testing.T) {
	holder, users := harness(t)
	laby := holder.Get().Labyrinth
	srv := NewLabyrinthServiceServer(users, users, holder)
	ctx := context.Background()
	const chapter = 801
	seasons := labyrinthSeasons()[chapter]
	if len(seasons) < 2 {
		t.Fatal("labyrinth 801 needs two seasons")
	}
	s1, s2 := seasons[0], seasons[1]
	milestones := laby.SeasonMilestones(chapter)
	if len(milestones) == 0 {
		t.Fatal("no season milestones")
	}

	// Season 1: joining pays nothing.
	setClock(t, s1.StartDatetime+1000)
	resp, err := srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter})
	if err != nil || len(resp.SeasonResult) != 0 || users.user.LabyrinthSeasons[chapter].LastJoinSeasonNumber != s1.SeasonNumber {
		t.Fatalf("join season 1: %v %v %+v", resp, err, users.user.LabyrinthSeasons[chapter])
	}
	// The player climbs: the first milestone's head quest is cleared, a stage clear reward taken.
	head := milestones[0].HeadQuestId
	users.user.Quests[head] = store.UserQuestState{QuestId: head, ClearCount: 1}
	stage := store.LabyrinthStageKey{EventQuestChapterId: chapter, StageOrder: 1}
	users.user.LabyrinthStages[stage] = store.LabyrinthStageState{EventQuestChapterId: chapter, StageOrder: 1, IsReceivedStageClearReward: true, AccumulationRewardReceivedQuestMissionCount: 3}

	// Season 2: season 1's reward is paid once, and the climb starts again.
	setClock(t, s2.StartDatetime+1000)
	resp, err = srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter})
	if err != nil || len(resp.SeasonResult) != 1 || resp.SeasonResult[0].HeadQuestId != head || len(resp.SeasonResult[0].SeasonReward) == 0 {
		t.Fatalf("season 1 reward: %v %v", resp, err)
	}
	st := users.user.LabyrinthSeasons[chapter]
	if st.LastJoinSeasonNumber != s2.SeasonNumber || st.LastSeasonRewardReceivedSeasonNumber != s1.SeasonNumber {
		t.Fatalf("season state %+v", st)
	}
	if users.user.Quests[head].ClearCount != 0 {
		t.Fatal("labyrinth quests not reset for the new season")
	}
	if s := users.user.LabyrinthStages[stage]; s.IsReceivedStageClearReward || s.AccumulationRewardReceivedQuestMissionCount != 3 {
		t.Fatalf("stage state after reset: %+v", s)
	}
	resp, _ = srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter})
	if len(resp.SeasonResult) != 0 {
		t.Fatal("season 1 reward paid twice")
	}
}

// A save made from an official dump was last played seasons ago: opening the
// labyrinth joins the open season with the climb as it was, once. The season
// after that starts it again.
func TestImportedLabyrinthClimbGoesOn(t *testing.T) {
	holder, users := harness(t)
	laby := holder.Get().Labyrinth
	srv := NewLabyrinthServiceServer(users, users, holder)
	ctx := context.Background()
	const chapter = 801
	seasons := labyrinthSeasons()[chapter]
	milestones := laby.SeasonMilestones(chapter)
	if len(seasons) < 3 || len(milestones) == 0 {
		t.Fatal("labyrinth 801 needs three seasons and a milestone")
	}
	s1, s2, s3 := seasons[0], seasons[1], seasons[2]
	head := milestones[0].HeadQuestId
	stage := store.LabyrinthStageKey{EventQuestChapterId: chapter, StageOrder: 1}
	mission := store.QuestMissionKey{QuestId: head, QuestMissionId: 1}
	users.user.LabyrinthSeasons[chapter] = store.LabyrinthSeasonState{EventQuestChapterId: chapter, LastJoinSeasonNumber: s1.SeasonNumber, LastSeasonRewardReceivedSeasonNumber: s1.SeasonNumber}
	users.user.Quests[head] = store.UserQuestState{QuestId: head, ClearCount: 1}
	users.user.QuestMissions[mission] = store.UserQuestMissionState{QuestId: head, QuestMissionId: 1, IsClear: true}
	users.user.LabyrinthStages[stage] = store.LabyrinthStageState{EventQuestChapterId: chapter, StageOrder: 1, IsReceivedStageClearReward: true}
	users.user.Ext.ImportedLabyrinths = map[int32]bool{chapter: true}

	setClock(t, s2.StartDatetime+1000)
	resp, err := srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter})
	if err != nil || len(resp.SeasonResult) != 0 {
		t.Fatalf("joining with the climb: %v %v", resp, err)
	}
	if st := users.user.LabyrinthSeasons[chapter]; st.LastJoinSeasonNumber != s2.SeasonNumber {
		t.Fatalf("season state %+v", st)
	}
	if users.user.Quests[head].ClearCount != 1 || !users.user.QuestMissions[mission].IsClear || !users.user.LabyrinthStages[stage].IsReceivedStageClearReward {
		t.Fatal("the imported climb started again")
	}
	if users.user.Ext.ImportedLabyrinths[chapter] {
		t.Fatal("the import is still to be joined")
	}

	setClock(t, s3.StartDatetime+1000)
	if _, err := srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter}); err != nil {
		t.Fatal(err)
	}
	if users.user.Quests[head].ClearCount != 0 || users.user.LabyrinthStages[stage].IsReceivedStageClearReward {
		t.Fatal("the season after did not start the climb again")
	}
}

// An imported account whose season is still the open one is not joined again,
// and its mark goes all the same: the next season starts the climb over.
func TestImportedLabyrinthInItsOwnSeason(t *testing.T) {
	holder, users := harness(t)
	srv := NewLabyrinthServiceServer(users, users, holder)
	ctx := context.Background()
	const chapter = 801
	seasons := labyrinthSeasons()[chapter]
	head := holder.Get().Labyrinth.SeasonMilestones(chapter)[0].HeadQuestId
	s1, s2 := seasons[0], seasons[1]
	users.user.LabyrinthSeasons[chapter] = store.LabyrinthSeasonState{EventQuestChapterId: chapter, LastJoinSeasonNumber: s1.SeasonNumber, LastSeasonRewardReceivedSeasonNumber: s1.SeasonNumber - 1}
	users.user.Quests[head] = store.UserQuestState{QuestId: head, ClearCount: 1}
	users.user.Ext.ImportedLabyrinths = map[int32]bool{chapter: true}

	setClock(t, s1.StartDatetime+1000)
	if _, err := srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter}); err != nil {
		t.Fatal(err)
	}
	if users.user.Ext.ImportedLabyrinths[chapter] || users.user.Quests[head].ClearCount != 1 {
		t.Fatalf("own season: mark %v, clears %d", users.user.Ext.ImportedLabyrinths[chapter], users.user.Quests[head].ClearCount)
	}
	setClock(t, s2.StartDatetime+1000)
	if _, err := srv.UpdateSeasonData(ctx, &pb.UpdateSeasonDataRequest{EventQuestChapterId: chapter}); err != nil {
		t.Fatal(err)
	}
	if users.user.Quests[head].ClearCount != 0 {
		t.Fatal("the next season did not start the climb again")
	}
}
