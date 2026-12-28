package questflow

import (
	"errors"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Shared by Bunker's local editor and the optional Lunar Tear extension.
var ErrNoOpening = errors.New("play the game's opening first")

type StoryTarget struct {
	QuestId int32
	// 2 or 3; 0 picks the save's own season-2 route, else 2. A save still in
	// season 2 may switch; one already in season 3 keeps the route it finished.
	Season2Route int32
}

type JumpResult struct {
	Cleared        []int32       // quests this jump cleared, in order
	Grants         []RewardGrant // items given (first clears, starter grants, companion), gems excluded
	Gems           int32
	Reset, Carried int // cleared quests reset, earlier quests carried over when changing routes
}

// season2RouteOf is the season-2 route the save has taken: its head's, else
// the one it finished, else one with a cleared quest; 0 if none.
func season2RouteOf(user *store.UserState, p *masterdata.StoryPath) int32 {
	head := p.SceneQuest[user.MainQuest.HeadQuestSceneId]
	if p.SeasonOf(head) == 2 {
		return p.RouteOf[head]
	}
	for _, r := range p.Seasons[2] {
		if cs := p.Chapters[r]; len(cs) > 0 {
			if last := cs[len(cs)-1].QuestIds; len(last) > 0 && user.Quests[last[len(last)-1]].ClearCount > 0 {
				return r
			}
		}
	}
	for _, r := range p.Seasons[2] {
		for _, c := range p.Chapters[r] {
			for _, q := range c.QuestIds {
				if user.Quests[q].ClearCount > 0 {
					return r
				}
			}
		}
	}
	return 0
}

func setStoryPosition(user *store.UserState, p *masterdata.StoryPath, quest int32, nowMillis int64) {
	m := &user.MainQuest
	m.CurrentQuestFlowType = int32(model.QuestFlowTypeMainFlow)
	m.CurrentMainQuestRouteId = p.RouteOf[quest]
	m.MainQuestSeasonId = p.SeasonOf(quest)
	m.CurrentQuestSceneId = p.FirstScene[quest]
	m.HeadQuestSceneId = p.FirstScene[quest]
	m.IsReachedLastQuestScene = false
	m.ProgressQuestSceneId, m.ProgressHeadQuestSceneId, m.ProgressQuestFlowType = 0, 0, 0
	m.SavedContext = store.SavedQuestContext{}
	m.LatestVersion = nowMillis
	if user.SideStoryActiveProgress.CurrentSideStoryQuestId != 0 {
		user.SideStoryActiveProgress = store.SideStoryActiveProgress{LatestVersion: nowMillis}
	}
	user.PortalCageStatus.IsCurrentProgress = false
	user.PortalCageStatus.LatestVersion = nowMillis
}
