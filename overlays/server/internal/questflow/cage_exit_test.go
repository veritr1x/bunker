package questflow

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestMainStoryDoorFromCage(t *testing.T) {
	const scene = 7
	for _, tc := range []struct {
		name                        string
		flow                        model.QuestFlowType
		saved, battle, field, leave bool
	}{
		{"main story", model.QuestFlowTypeMainFlow, false, false, true, true},
		{"menu quest", model.QuestFlowTypeMainFlow, true, false, true, false},
		{"battle", model.QuestFlowTypeMainFlow, false, true, true, false},
		{"other scene", model.QuestFlowTypeMainFlow, false, false, false, false},
		{"sub flow", model.QuestFlowTypeSubFlow, false, false, true, false},
		{"replay", model.QuestFlowTypeReplayFlow, false, false, true, false},
		{"other route", model.QuestFlowTypeAnotherRouteReplayFlow, false, false, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h := testHandler()
			h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: tc.battle}
			h.SceneIdsByQuestId = map[int32][]int32{testQuest: {scene}}
			h.SceneById = map[int32]masterdata.EntityMQuestScene{
				scene: {QuestSceneId: scene, QuestId: testQuest, IsMainFlowQuestTarget: tc.field},
			}
			u := testUser()
			u.MainQuest.CurrentQuestFlowType = int32(tc.flow)
			u.MainQuest.CurrentQuestSceneId = scene
			u.MainQuest.HeadQuestSceneId = scene
			u.MainQuest.SavedContext.Active = tc.saved
			old := store.PortalCageStatusState{IsCurrentProgress: true, LatestVersion: 10, DropItemStartDatetime: 3, CurrentDropItemCount: 2}
			u.PortalCageStatus = old
			h.HandleMainQuestSceneProgress(u, scene)
			if !tc.leave {
				if u.PortalCageStatus != old {
					t.Errorf("unexpected Cage change: %+v", u.PortalCageStatus)
				}
				return
			}
			next := u.PortalCageStatus
			if next.IsCurrentProgress || next.LatestVersion <= old.LatestVersion || next.CurrentDropItemCount != old.CurrentDropItemCount ||
				next.DropItemStartDatetime != old.DropItemStartDatetime {
				t.Fatalf("leaving the Cage: %+v", next)
			}
			if u.MainQuest.CurrentQuestSceneId != scene || u.MainQuest.HeadQuestSceneId != scene {
				t.Fatal("skipped the movie scene")
			}
			h.HandleMainQuestSceneProgress(u, scene)
			if u.PortalCageStatus != next {
				t.Error("visiting the scene again changed the Cage")
			}
		})
	}
}
