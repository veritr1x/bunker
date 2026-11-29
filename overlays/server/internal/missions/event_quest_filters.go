package missions

import "lunar-tear/server/internal/store"

// These master conditions previously accepted every event quest. Use the full
// condition so a mission ID reused by another regional master is unaffected.
var eventQuestFilters = map[ruleCondition]QuestFilter{
	{1, 1, 200001, 0}:   {Event: true, Diff: []int32{1}},
	{1, 1, 200002, 0}:   {Event: true, Diff: []int32{2}},
	{1, 1, 200003, 0}:   {Event: true, Diff: []int32{3}},
	{1, 2, 193, 0}:      {Event: true, Diff: []int32{1}},
	{1, 2, 194, 0}:      {Event: true, Diff: []int32{2}},
	{1, 2, 195, 0}:      {Event: true, Diff: []int32{3}},
	{1, 340, 200007, 0}: {Event: true, Diff: []int32{1}},
	{1, 340, 200008, 0}: {Event: true, Diff: []int32{2}},
	{1, 340, 200009, 0}: {Event: true, Diff: []int32{3}},
	{1, 2, 213, 0}:      {Event: true, Diff: []int32{1}},
	{1, 2, 214, 0}:      {Event: true, Diff: []int32{2}},
	{1, 2, 215, 0}:      {Event: true, Diff: []int32{3}},

	// Record: City of Discontent and its reissue.
	{1, 2, 233, 0}:      {EventChapters: []int32{505}, Diff: []int32{1}},
	{1, 2, 234, 0}:      {EventChapters: []int32{505}, Diff: []int32{2}},
	{1, 2, 235, 0}:      {EventChapters: []int32{505}, Diff: []int32{3}},
	{1, 236, 236, 0}:    {EventChapters: []int32{505}},
	{1, 901253, 233, 0}: {EventChapters: []int32{505}, Diff: []int32{1}},
	{1, 901253, 234, 0}: {EventChapters: []int32{505}, Diff: []int32{2}},
	{1, 901253, 235, 0}: {EventChapters: []int32{505}, Diff: []int32{3}},
	{1, 901256, 236, 0}: {EventChapters: []int32{505}},

	// Record: A Distant Peak has two chapter IDs in the Global master.
	{1, 25001, 575, 0}: {EventChapters: []int32{549, 581}, Diff: []int32{1}, Order: 10},
	{1, 25002, 576, 0}: {EventChapters: []int32{549, 581}, Diff: []int32{4}, Order: 5},
	{1, 25003, 577, 0}: {EventChapters: []int32{549, 581}},
	{1, 25004, 577, 0}: {EventChapters: []int32{549, 581}},
	{1, 25005, 577, 0}: {EventChapters: []int32{549, 581}},
}

func matchesEventChapter(chapters []int32, chapter int32) bool {
	// android_calendar.COPY_STEP separates successive runs of the same chapter.
	const runStep = 10_000_000
	return contains(chapters, chapter) || (chapter >= runStep && contains(chapters, chapter%runStep))
}

// Rerun copies mirror the family's clears. Count each family once.
func (cat *Catalog) earnedEventClears(u *store.UserState, filter *QuestFilter) int64 {
	counts := make(map[int32]int32)
	for quest, state := range u.Quests {
		if state.ClearCount > 0 && cat.QuestMatches(filter, quest) {
			original := store.OriginalQuest(quest)
			counts[original] = max(counts[original], state.ClearCount)
		}
	}
	var earned int64
	for _, count := range counts {
		earned += int64(count)
	}
	return earned
}

// A corrected rule only narrows eligibility. Retain earned, unpaid progress,
// up to the value already recorded.
func (cat *Catalog) reconcileEventQuest(u *store.UserState, m *Mission, rec store.UserMissionState, now int64) {
	earned := cat.earnedEventClears(u, m.Rule.Quest)
	if earned < int64(rec.ProgressValue) {
		rec.ProgressValue = int32(earned)
		rec.ClearDatetime = 0
		rec.MissionProgressStatusType = StatusInProgress
		rec.LatestVersion = now
		u.Missions[m.MissionId] = rec
	}
}
