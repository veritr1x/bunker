package questflow

import (
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// These introductions run inside the main story's event scripts. Their
// unlock conditions either have no scene or give a cutoff, not the trigger.
// Scene 17 opens the bird help and finishes Mama's conversation separately.
// The client waits for the latter before accepting taps on ANY hidden bird.
//
// Only include introductions on the story path. Optional interactions such as
// the library books (1903–1905) and menu tutorials must remain available.
var storyEventTutorials = []struct {
	scene    int32
	tutorial model.TutorialType
	phase    int32
}{
	{5, model.TutorialTypeCage, 10},
	{17, model.TutorialTypeBlackBird, 10},
	{17, model.TutorialTypeBlackBirdCharacter1, 10},
	{110, model.TutorialTypeExplore, 20},
	// Sun and Moon use separate scenes for the same introductions.
	{630, model.TutorialTypeSmartPhoneFirst, 10},
	{1230, model.TutorialTypeSmartPhoneFirst, 10},
	{651, model.TutorialTypePhotoFirst, 10},
	{1251, model.TutorialTypePhotoFirst, 10},
	{731, model.TutorialTypeBlackBirdSistersFirst, 10},
	{1331, model.TutorialTypeBlackBirdSistersFirst, 10},
}

// A clear of the containing quest proves the introduction is behind us,
// including on saves from older jumps. A replay or a jump to the start of
// that quest alone doesn't count. Never claim an ornament or grant an item.
func (h *QuestHandler) finishStoryEventTutorials(user *store.UserState, nowMillis int64) {
	for _, event := range storyEventTutorials {
		scene, ok := h.SceneById[event.scene]
		if !ok {
			continue
		}
		q := user.Quests[scene.QuestId]
		if q.ClearCount == 0 && q.QuestStateType != model.UserQuestStateTypeCleared {
			continue
		}
		id := int32(event.tutorial)
		cur := user.Tutorials[id]
		if cur.ProgressPhase >= event.phase {
			continue
		}
		cur.TutorialType, cur.ProgressPhase, cur.LatestVersion = id, event.phase, nowMillis
		user.Tutorials[id] = cur
	}
}
