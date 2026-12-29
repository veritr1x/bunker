package questflow

import (
	"os"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A quest as most main-story quests are laid out (150 of them, such as quest
// 33: fields 117 and 214, battle 215 with the full result, field 277).
const (
	wonField  int32 = 100 // the field before the battle
	wonBattle int32 = 101
	wonAfter  int32 = 102 // the field after it
	wonLast   int32 = 103
)

func wonBattleHandler() *QuestHandler {
	h := testHandler()
	h.QuestById[testQuest] = masterdata.EntityMQuest{QuestId: testQuest, IsCountedAsQuest: true}
	h.SceneIdsByQuestId = map[int32][]int32{testQuest: {wonField, wonBattle, wonAfter, wonLast}}
	h.SceneById = map[int32]masterdata.EntityMQuestScene{
		wonField: {QuestId: testQuest, QuestSceneId: wonField, SortOrder: 1, QuestSceneType: int32(model.QuestSceneTypeTower)},
		wonBattle: {QuestId: testQuest, QuestSceneId: wonBattle, SortOrder: 2, QuestSceneType: int32(model.QuestSceneTypeField),
			QuestResultType: int32(model.QuestResultTypeFullResult)},
		wonAfter: {QuestId: testQuest, QuestSceneId: wonAfter, SortOrder: 3, QuestSceneType: int32(model.QuestSceneTypeTower)},
		wonLast:  {QuestId: testQuest, QuestSceneId: wonLast, SortOrder: 4, QuestSceneType: int32(model.QuestSceneTypeTower)},
	}
	return h
}

func storyAt(t *testing.T, user *store.UserState, scene int32) {
	t.Helper()
	if m := user.MainQuest; m.CurrentQuestSceneId != scene || m.HeadQuestSceneId != scene {
		t.Fatalf("the main story stands on scene %d (head %d), want %d", m.CurrentQuestSceneId, m.HeadQuestSceneId, scene)
	}
}

// The game starts from the main story's scene when no quest is in progress.
// A win left it on the battle until the game reported the next field, so a
// game closed on the win screen started in the won battle again, could not
// leave it (a black screen after every finish) and started there every time.
func TestWinLeavesTheStoryPastItsBattle(t *testing.T) {
	h := wonBattleHandler()
	h.SceneGrantsBySceneId = map[int32][]masterdata.EntityMUserQuestSceneGrantPossession{
		wonAfter: {{QuestSceneId: wonAfter, PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 100001, Count: 1}},
	}
	user := testUser()
	weapons := len(user.Weapons)
	h.HandleMainFlowSceneProgress(user, wonField, 1000)
	h.HandleQuestStart(user, testQuest, false, true, 1, 2000)
	h.HandleMainQuestSceneProgress(user, wonBattle)
	h.HandleQuestFinish(user, testQuest, false, false, 3000)
	storyAt(t, user, wonAfter)
	if user.MainQuest.ProgressQuestSceneId != 0 {
		t.Fatalf("a quest is still in progress on scene %d", user.MainQuest.ProgressQuestSceneId)
	}
	// What the field after the battle gives comes with it, once.
	h.HandleMainFlowSceneProgress(user, wonAfter, 4000)
	storyAt(t, user, wonAfter)
	if got := len(user.Weapons) - weapons; got != 1 {
		t.Fatalf("the field after the battle gave its weapon %d times, want once", got)
	}
	h.HandleMainFlowSceneProgress(user, wonLast, 5000)
	storyAt(t, user, wonLast)
}

// A save an earlier version left on a won battle: the game enters the battle
// with no quest started, and neither a win nor a retire moved the story.
func TestFinishMovesASaveOffAWonBattle(t *testing.T) {
	for _, retired := range []bool{false, true} {
		h := wonBattleHandler()
		user := testUser()
		user.MainQuest.CurrentQuestSceneId, user.MainQuest.HeadQuestSceneId = wonBattle, wonBattle
		user.Quests[testQuest] = store.UserQuestState{QuestId: testQuest, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 1, IsRewardGranted: true}
		h.HandleMainQuestSceneProgress(user, wonBattle)
		h.HandleQuestFinish(user, testQuest, retired, false, 3000)
		storyAt(t, user, wonAfter)
	}
}

func TestStepPastWonBattle(t *testing.T) {
	stuck := func() *store.UserState {
		user := testUser()
		user.MainQuest.CurrentQuestSceneId, user.MainQuest.HeadQuestSceneId = wonBattle, wonBattle
		user.Quests[testQuest] = store.UserQuestState{QuestId: testQuest, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 1}
		return user
	}
	h := wonBattleHandler()

	user := stuck()
	if !h.StepPastWonBattle(user, 1000) {
		t.Fatal("a save on a won battle was left there")
	}
	storyAt(t, user, wonAfter)
	if h.StepPastWonBattle(user, 2000) {
		t.Fatal("moved a save that stands on a field")
	}
	storyAt(t, user, wonAfter)

	// The story has been further already: only the scene to start from moves.
	user = stuck()
	user.MainQuest.HeadQuestSceneId = wonLast
	if !h.StepPastWonBattle(user, 1000) || user.MainQuest.CurrentQuestSceneId != wonAfter || user.MainQuest.HeadQuestSceneId != wonLast {
		t.Fatalf("current/head %d/%d, want %d/%d", user.MainQuest.CurrentQuestSceneId, user.MainQuest.HeadQuestSceneId, wonAfter, wonLast)
	}

	for name, change := range map[string]func(*store.UserState){
		"the battle is not won yet": func(u *store.UserState) {
			u.Quests[testQuest] = store.UserQuestState{QuestId: testQuest, QuestStateType: model.UserQuestStateTypeActive}
		},
		"the quest is being played":   func(u *store.UserState) { u.MainQuest.ProgressQuestSceneId = wonBattle },
		"a menu quest is in progress": func(u *store.UserState) { u.MainQuest.SavedContext.Active = true },
		"the story stands on a field": func(u *store.UserState) {
			u.MainQuest.CurrentQuestSceneId, u.MainQuest.HeadQuestSceneId = wonField, wonField
		},
		"no scene yet": func(u *store.UserState) { u.MainQuest.CurrentQuestSceneId, u.MainQuest.HeadQuestSceneId = 0, 0 },
	} {
		user := stuck()
		change(user)
		before := user.MainQuest
		if h.StepPastWonBattle(user, 1000) || user.MainQuest != before {
			t.Errorf("%s: the story was moved to scene %d", name, user.MainQuest.CurrentQuestSceneId)
		}
	}

	// A battle that ends its quest has no scene to go on to.
	h.SceneIdsByQuestId[testQuest] = []int32{wonField, wonBattle}
	user = stuck()
	if h.StepPastWonBattle(user, 1000) {
		t.Fatalf("moved past a quest's last scene to %d", user.MainQuest.CurrentQuestSceneId)
	}

	var none *QuestHandler
	if none.StepPastWonBattle(stuck(), 1000) {
		t.Fatal("moved a save with no quest data")
	}
}

// On the game data: no main-story win leaves the story on a battle. Quest 33
// is the reported one (the game was closed on its win screen).
func TestNoWinLeavesTheStoryOnABattleOnTheGameData(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	parts, err := masterdata.LoadPartsCatalog()
	if err != nil {
		t.Fatal(err)
	}
	cat, err := masterdata.LoadQuestCatalog(parts)
	if err != nil {
		t.Fatal(err)
	}
	h := testHandler()
	h.QuestCatalog = cat
	battles := 0
	for questId, quest := range cat.QuestById {
		if _, main := cat.RouteIdByQuestId[questId]; !main || !isMainQuestPlayable(quest) {
			continue
		}
		scenes := cat.SceneIdsByQuestId[questId]
		for i, id := range scenes {
			scene := cat.SceneById[id]
			if model.QuestSceneType(scene.QuestSceneType) != model.QuestSceneTypeField || model.QuestResultType(scene.QuestResultType) == model.QuestResultTypeNone {
				continue
			}
			battles++
			user := testUser()
			if i > 0 {
				user.MainQuest.CurrentQuestSceneId, user.MainQuest.HeadQuestSceneId = scenes[i-1], scenes[i-1]
			}
			h.HandleQuestStart(user, questId, false, true, 1, 1000)
			h.HandleMainQuestSceneProgress(user, id)
			h.HandleQuestFinish(user, questId, false, false, 2000)
			at := cat.SceneById[user.MainQuest.CurrentQuestSceneId]
			if model.QuestSceneType(at.QuestSceneType) == model.QuestSceneTypeField || at.QuestId != questId || at.SortOrder <= scene.SortOrder {
				t.Errorf("quest %d: a win in battle %d leaves the story on scene %d (type %d, quest %d)", questId, id, at.QuestSceneId, at.QuestSceneType, at.QuestId)
			}
			if questId == 33 && (id != 215 || user.MainQuest.CurrentQuestSceneId != 277 || user.MainQuest.HeadQuestSceneId != 277) {
				t.Errorf("quest 33: battle %d left the story on %d (head %d), want battle 215 and scene 277", id, user.MainQuest.CurrentQuestSceneId, user.MainQuest.HeadQuestSceneId)
			}
		}
	}
	if battles < 150 {
		t.Fatalf("%d battles with a result in the main story, want at least 150", battles)
	}
}
