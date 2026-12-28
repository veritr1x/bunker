package questflow

import (
	"maps"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestRepairMissedBirdIntroduction(t *testing.T) {
	h, _ := storyFixture()
	h.SceneById[17] = masterdata.EntityMQuestScene{QuestSceneId: 17, QuestId: 5}
	u := storyUser()
	u.MainQuest.HeadQuestSceneId = 17
	u.Quests[5] = store.UserQuestState{QuestId: 5, QuestStateType: model.UserQuestStateTypeActive}
	clearQuest(u, 30003) // replay alone is not a main-story clear
	want := maps.Clone(u.Tutorials)
	h.RepairOnGameStart(u, 1)
	if !maps.Equal(u.Tutorials, want) {
		t.Fatalf("skipped an upcoming introduction: %v", u.Tutorials)
	}

	// An older jump left the conversation unset. Preserve existing progress.
	clearQuest(u, 5)
	u.MainQuest.HeadQuestSceneId = 26
	help := store.TutorialProgressState{TutorialType: 6, ProgressPhase: 40, LatestVersion: 1}
	u.Tutorials[6] = help
	u.Tutorials[37] = store.TutorialProgressState{TutorialType: 37, ChoiceId: 3}
	h.RepairOnGameStart(u, 2)
	want[6] = help
	want[37] = store.TutorialProgressState{TutorialType: 37, ProgressPhase: 10, ChoiceId: 3, LatestVersion: 2}
	h.RepairOnGameStart(u, 3)
	if !maps.Equal(u.Tutorials, want) || len(u.CageOrnamentRewards) != 0 {
		t.Fatalf("repair changed progress or claimed a bird: %v, %v", u.Tutorials, u.CageOrnamentRewards)
	}
}
