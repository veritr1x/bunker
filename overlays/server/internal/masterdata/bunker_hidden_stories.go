package masterdata

import (
	"maps"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A report is paid by sequence, while its condition belongs to a marker.
// Bind both to the schedule so another (easier) marker can't pay this reward.
type hiddenStory struct {
	schedule     gimmickScheduleEntry
	marker       GimmickOrnamentRef
	clear        *gimmickCondition
	previousItem int32
}

func hiddenStories(schedules []gimmickScheduleEntry, types map[int32]model.GimmickType, conditions map[int32]*gimmickCondition, rewards map[int32][]SequenceReward) (map[int32]hiddenStory, []int32) {
	stories := make(map[int32]hiddenStory)
	refs, chains := LoadGimmickOrnamentRefs(), LoadGimmickSequenceChains()
	for _, s := range schedules {
		if types[s.FirstSequenceId] != model.GimmickTypeReport {
			continue
		}
		var previous int32
		for _, seq := range chains[s.FirstSequenceId] {
			if len(refs[seq]) != 1 || types[seq] != model.GimmickTypeReport {
				break
			}
			ref := refs[seq][0]
			stories[seq] = hiddenStory{s, ref, conditions[ref.GimmickId], previous}
			for _, r := range rewards[seq] {
				if r.PossessionType == int32(model.PossessionTypeImportantItem) {
					previous = r.PossessionId
				}
			}
		}
	}
	items, _ := readGimmickTable[EntityMImportantItem]("m_important_item", "Hidden Stories")
	var ids []int32
	for _, item := range items {
		if item.ReportId != 0 {
			ids = append(ids, item.ImportantItemId)
		}
	}
	return stories, ids
}

// ShowHiddenStories changes only the Library snapshot sent on sign-in. No
// mission, inventory, collection reward or save export is modified by the mod.
func (c *GimmickCatalog) ShowHiddenStories(user *store.UserState) {
	items := make(map[int32]int32, len(user.ImportantItems)+len(c.reportItems))
	maps.Copy(items, user.ImportantItems)
	for _, id := range c.reportItems {
		items[id] = max(items[id], 1)
	}
	user.ImportantItems = items
}

func (c *GimmickCatalog) CanClaimStory(u *store.UserState, schedule, sequence, marker, ornament int32, now int64) bool {
	story, ok := c.stories[sequence]
	if !ok {
		return c.GimmickType(marker) != model.GimmickTypeReport
	}
	s := story.schedule
	if s.ScheduleId != schedule || story.marker.GimmickId != marker || story.marker.OrnamentIndex != ornament || now < s.StartDatetime ||
		(s.EndDatetime != 0 && now >= s.EndDatetime) {
		return false
	}
	if s.RequiredQuestId != 0 && u.Quests[s.RequiredQuestId].QuestStateType != model.UserQuestStateTypeCleared {
		return false
	}
	if story.previousItem != 0 && u.ImportantItems[story.previousItem] == 0 {
		return false
	}
	return story.clear.storyMet(u)
}

// Both editions use mission clears, individual quest mission clears and
// conjunctions of the two. Never infer a clear from an unknown condition.
func (c *gimmickCondition) storyMet(u *store.UserState) bool {
	if c == nil {
		return false
	}
	v := c.values
	switch model.EvaluateConditionFunctionType(c.funcType) {
	case model.EvaluateConditionFunctionTypeRecursion:
		if c.evalType != evalTypeAnd || len(v) == 0 || len(c.subs) != len(v) {
			return false
		}
		for _, sub := range c.subs {
			if !sub.storyMet(u) {
				return false
			}
		}
		return true
	case model.EvaluateConditionFunctionTypeQuestMissionClear:
		return c.evalType == evalTypeIdContain && len(v) == 2 && u.QuestMissions[store.QuestMissionKey{QuestId: int32(v[0]), QuestMissionId: int32(v[1])}].IsClear
	case model.EvaluateConditionFunctionTypeMissionClear:
		if c.evalType != evalTypeIdContain || len(v) != 1 {
			return false
		}
		status := model.MissionProgressStatusType(u.Missions[int32(v[0])].MissionProgressStatusType)
		return status == model.MissionProgressStatusTypeClear || status == model.MissionProgressStatusTypeRewardReceived
	}
	return false
}
