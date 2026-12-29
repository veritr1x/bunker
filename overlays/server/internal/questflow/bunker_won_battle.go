package questflow

import (
	"log"
	"slices"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// With no quest in progress the game starts from the main story's scene
// (Story.ApplyNewestMainScene reads IUserMainQuestMainFlowStatus), and it
// enters a battle scene as it would a field: no StartMainQuest, the finish
// sent with isMainFlow false, and then a black screen with no further request.
//
// 150 main-story quests show their full result on the battle and go on to a
// field (quest 33: battle 215, then field 277). A win keeps the story on the
// result's scene until the game reports the next one (HandleQuestFinish), a
// few seconds after the win screen. A game closed on that screen therefore
// started in the won battle, could not leave it, and started there again
// every time: neither a win nor a retire of that battle moved the story.
//
// So the story never rests on a won battle: it goes on to the scene the game
// enters next.

// StepPastWonBattle moves a main story that stands on a won battle, with no
// quest in progress, to the quest's next scene, and reports whether it did.
// It runs after every main quest finish and at sign-in, for saves that
// earlier versions left there.
func (h *QuestHandler) StepPastWonBattle(user *store.UserState, nowMillis int64) bool {
	if h == nil || h.QuestCatalog == nil {
		return false
	}
	m := &user.MainQuest
	if m.ProgressQuestSceneId != 0 || m.SavedContext.Active {
		return false // a quest is in progress: the game starts from it
	}
	battle, ok := h.SceneById[m.CurrentQuestSceneId]
	if !ok || model.QuestSceneType(battle.QuestSceneType) != model.QuestSceneTypeField || user.Quests[battle.QuestId].ClearCount == 0 {
		return false
	}
	scenes := h.SceneIdsByQuestId[battle.QuestId]
	at := slices.Index(scenes, battle.QuestSceneId)
	if at < 0 || at+1 >= len(scenes) {
		return false
	}
	next := scenes[at+1]
	m.CurrentQuestSceneId = next
	if h.isSceneAhead(next, m.HeadQuestSceneId) {
		// The first arrival, as when the game reports the scene
		// (HandleMainFlowSceneProgress).
		m.HeadQuestSceneId = next
		h.applySceneGrants(user, next, nowMillis)
	}
	m.IsReachedLastQuestScene = next == h.getChapterLastSceneId(battle.QuestId)
	m.LatestVersion = nowMillis
	log.Printf("[questflow] user %d: the main story goes on from the won battle %d (quest %d) to scene %d", user.UserId, battle.QuestSceneId, battle.QuestId, next)
	return true
}
