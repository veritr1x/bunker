package questflow

import (
	"reflect"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestRewindPreservesUnrelatedProgressAndUnclaimedRewards(t *testing.T) {
	h, p := storyFixture()
	// Make the two branches symmetric. Only the first milestone has been reached.
	p.Chapters[3][0].QuestIds = []int32{20, 21}
	p.RouteOf[21] = 3
	u := storyUser()
	if _, err := h.JumpMainStory(u, p, StoryTarget{QuestId: 11, Season2Route: 2}, 1000); err != nil {
		t.Fatal(err)
	}
	// Older saves may have cleared a quest before the paid flag existed.
	q := u.Quests[10]
	q.IsRewardGranted = false
	u.Quests[10] = q
	clearQuest(u, 900)
	u.MainQuest.SavedContext.Active = true
	u.MainQuest.ReplayFlowHeadQuestSceneId = 10
	u.Battle.IsActive = true
	h.SceneChoiceEffectIdByKey = map[masterdata.SceneChoiceKey]int32{
		{QuestSceneId: storyScene(10), QuestFlowType: model.QuestFlowTypeMainFlow, ChoiceNumber: 1}: 20,
	}
	h.SceneChoiceGroupingIdByEffectId = map[int32]int32{20: 2}
	h.HandleSceneChoice(u, storyScene(10), model.QuestFlowTypeMainFlow, 1, 1001)
	before := store.CloneUserState(*u)
	res, err := h.RewindMainStory(u, p, StoryTarget{QuestId: 2}, 1002)
	if err != nil || res.Reset != 3 || res.Carried != 0 || len(res.Grants) != 0 || res.Gems != 0 {
		t.Fatalf("rewind: %+v, %v", res, err)
	}
	if !u.Quests[10].IsRewardGranted || !u.Quests[20].IsRewardGranted || u.Quests[11].IsRewardGranted || u.Quests[21].IsRewardGranted {
		t.Fatalf("incorrect reward flags: %+v", u.Quests)
	}
	if u.MainQuest.SavedContext.Active || u.MainQuest.ReplayFlowHeadQuestSceneId != 0 || u.Battle.IsActive ||
		len(u.QuestSceneChoices) != 0 || u.QuestSceneChoiceHistories[20].ChoiceDatetime != 1001 {
		t.Fatal("stale story state or lost choice history")
	}
	if u.Quests[900] != before.Quests[900] || !reflect.DeepEqual(u.Tutorials, before.Tutorials) || u.Quests[1] != before.Quests[1] {
		t.Fatal("changed an unrelated quest, tutorial or earlier clear")
	}
	// A new reward after the old checkpoint should still pay exactly once.
	h.FirstClearRewardsByGroupId[11] = []masterdata.EntityMQuestFirstClearRewardGroup{
		{QuestFirstClearRewardGroupId: 11, PossessionType: int32(model.PossessionTypeFreeGem), Count: 25},
	}
	next := StoryTarget{QuestId: 31, Season2Route: 2}
	gain, err := h.JumpMainStory(u, p, next, 1003)
	if err != nil || gain.Gems != 25 || u.Gem.FreeGem != before.Gem.FreeGem+25 || len(gain.Grants) != 0 ||
		u.ImportantItems[100001] != 1 || len(u.Companions) != len(before.Companions) {
		t.Fatalf("wrong first-clear payment: %+v, %v", gain, err)
	}
	if _, err := h.RewindMainStory(u, p, StoryTarget{QuestId: 30}, 1004); err != nil || !storyCleared(u.Quests[11]) || storyCleared(u.Quests[30]) {
		t.Fatalf("season 3 rewind changed an earlier season or kept the target clear: %v", err)
	}
}

func TestRewindRefusesUnsafeDestinations(t *testing.T) {
	h, p := storyFixture()
	u := storyUser()
	u.MainQuest.HeadQuestSceneId = storyScene(11)
	clearQuest(u, 10)
	reject := func(target StoryTarget) {
		t.Helper()
		before := store.CloneUserState(*u)
		if _, err := h.RewindMainStory(u, p, target, 1000); err == nil || !reflect.DeepEqual(before, *u) {
			t.Fatalf("accepted or mutated the save on invalid target %+v", target)
		}
	}
	reject(StoryTarget{QuestId: 0})
	reject(StoryTarget{QuestId: 11})
	reject(StoryTarget{QuestId: 30, Season2Route: 2})
	reject(StoryTarget{QuestId: 10, Season2Route: 3})
	reject(StoryTarget{QuestId: 10}) // mismatched route layouts
	p.Chapters[3][0].QuestIds = []int32{20, 21}
	u.QuestAutoOrbit.MaxAutoOrbitCount = 2
	reject(StoryTarget{QuestId: 10})
	u.QuestAutoOrbit.MaxAutoOrbitCount = 0
	u.MainQuest.HeadQuestSceneId = 0
	reject(StoryTarget{QuestId: 10})
	u.MainQuest.HeadQuestSceneId = storyScene(11)
	clear(u.Costumes)
	reject(StoryTarget{QuestId: 10})
}
