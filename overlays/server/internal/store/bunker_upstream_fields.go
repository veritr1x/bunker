package store

// upgradeToUpstreamFields moves save data Bunker 2.7.0 and earlier kept in
// ExtState to the fields upstream Lunar Tear has since added for the same
// tables, which its code now reads and writes: campaigns, story choices,
// replay-flow rewards, level bonuses seen and the daily set reward. Each
// moves once; ExtState's copy is cleared. An official account imported into
// ExtState (userdump) moves the same way on its first load.
func upgradeToUpstreamFields(u *UserState) {
	e := &u.Ext
	u.EnsureMaps()
	if c := e.Beginner; c.CampaignId != 0 {
		if u.BeginnerCampaign.BeginnerCampaignId == 0 {
			u.BeginnerCampaign = BeginnerCampaignState{BeginnerCampaignId: c.CampaignId, CampaignRegisterDatetime: c.Datetime, LatestVersion: c.Datetime}
		}
		e.Beginner = CampaignJoinState{}
	}
	if c := e.Comeback; c.CampaignId != 0 {
		if u.ComebackCampaign.ComebackCampaignId == 0 || u.ComebackCampaign.ComebackDatetime < c.Datetime {
			u.ComebackCampaign = ComebackCampaignState{ComebackCampaignId: c.CampaignId, ComebackDatetime: c.Datetime, LatestVersion: c.Datetime}
		}
		e.Comeback = CampaignJoinState{}
	}
	for grouping, c := range e.SceneChoices {
		if _, ok := u.QuestSceneChoices[grouping]; !ok {
			u.QuestSceneChoices[grouping] = QuestSceneChoice{QuestSceneChoiceEffectId: c.QuestSceneChoiceEffectId, LatestVersion: c.LatestVersion}
		}
	}
	e.SceneChoices = nil
	for effect, at := range e.SceneChoiceHistory {
		if _, ok := u.QuestSceneChoiceHistories[effect]; !ok {
			u.QuestSceneChoiceHistories[effect] = QuestSceneChoiceHistory{ChoiceDatetime: at, LatestVersion: at}
		}
	}
	e.SceneChoiceHistory = nil
	for group, at := range e.ReplayFlowRewards {
		if _, ok := u.QuestReplayFlowRewardGroups[group]; !ok {
			u.QuestReplayFlowRewardGroups[group] = QuestReplayFlowRewardGroup{ReceiveDatetime: at, LatestVersion: at}
		}
	}
	e.ReplayFlowRewards = nil
	for costume, level := range e.LevelBonusConfirmed {
		u.CostumeLevelBonusSeenLevels[costume] = max(u.CostumeLevelBonusSeenLevels[costume], level)
	}
	e.LevelBonusConfirmed = nil
	if r := e.DailyGroupReward; r.LastRewardReceiveDatetime != 0 {
		if u.DailyGroupReward.LastRewardReceiveDatetime < r.LastRewardReceiveDatetime {
			u.DailyGroupReward = r
		}
		e.DailyGroupReward = DailyGroupRewardState{}
	}
}
