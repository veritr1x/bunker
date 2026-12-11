package questflow

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

func TestFinishBeforePostBattleFieldScenes(t *testing.T) {
	const first, result, bridge, ending int32 = 100, 101, 102, 103
	for _, tc := range []struct {
		name     string
		kind     model.QuestResultType
		progress int32
		want     int32
		last     bool // the quest is its chapter's last
	}{
		{"half result followed by field scenes", model.QuestResultTypeHalfResult, result, result, false},
		{"full result followed by field scenes", model.QuestResultTypeFullResult, result, result, false},
		{"ordinary finish", model.QuestResultTypeFullResult, ending, ending, false},
		{"non-result progress", model.QuestResultTypeNone, result, ending, false},
		{"missing progress", model.QuestResultTypeFullResult, 0, ending, false},
		{"another quest's result", model.QuestResultTypeFullResult, 99, ending, false},
		// Quest 61 (scene 211, then 261): the game enters no scene after this result.
		{"full result of a chapter's last quest", model.QuestResultTypeFullResult, result, ending, true},
		{"half result of a chapter's last quest", model.QuestResultTypeHalfResult, result, result, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h := testHandler()
			h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true}
			h.SceneIdsByQuestId = map[int32][]int32{testQuest: {first, result, bridge, ending}}
			h.SceneById = map[int32]masterdata.EntityMQuestScene{
				first:  {QuestId: testQuest, QuestSceneId: first, SortOrder: 1},
				result: {QuestId: testQuest, QuestSceneId: result, SortOrder: 2, QuestResultType: int32(tc.kind)},
				bridge: {QuestId: testQuest, QuestSceneId: bridge, SortOrder: 3},
				ending: {QuestId: testQuest, QuestSceneId: ending, SortOrder: 4},
				99:     {QuestId: testQuest + 1, QuestSceneId: 99, QuestResultType: int32(tc.kind)},
			}
			if tc.last {
				h.ChapterLastSceneByQuestId = map[int32]int32{testQuest: ending}
			}
			user := testUser()
			user.MainQuest.CurrentQuestSceneId = first
			user.MainQuest.HeadQuestSceneId = first
			user.MainQuest.ProgressQuestSceneId = tc.progress
			h.HandleQuestFinish(user, testQuest, false, false, 1000)
			if got := user.Quests[testQuest].ClearCount; got != 1 {
				t.Fatalf("clear count = %d, want 1", got)
			}
			if m := user.MainQuest; m.CurrentQuestSceneId != tc.want || m.HeadQuestSceneId != tc.want || m.IsReachedLastQuestScene != (tc.want == ending) {
				t.Fatalf("field current/head after victory = %d/%d (last scene reached %v), want %d", m.CurrentQuestSceneId, m.HeadQuestSceneId, m.IsReachedLastQuestScene, tc.want)
			}
			if tc.want == result {
				for _, next := range []int32{bridge, ending} {
					h.HandleMainFlowSceneProgress(user, next, 2000)
					m := user.MainQuest
					if m.CurrentQuestSceneId != next || m.HeadQuestSceneId != next || m.IsReachedLastQuestScene != (next == ending) {
						t.Fatalf("after scene %d: current/head %d/%d, last scene reached %v", next, m.CurrentQuestSceneId, m.HeadQuestSceneId, m.IsReachedLastQuestScene)
					}
				}
			}
		})
	}
}
