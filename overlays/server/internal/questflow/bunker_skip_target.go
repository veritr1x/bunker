package questflow

import (
	"log"
	"sync"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/utils"
)

// Bunker: a skip is priced and paid as a clear of the quest's own kind. The
// skip took every quest for a main-story one, so on a subquest it missed the
// campaigns the game applies (half stamina, drop rate, bonus drops) and an
// earlier run's own drops: the game showed the campaign's stamina price and
// the skip asked for the full one.

// eventChapterSpan is an event chapter holding a quest and when it is open.
type eventChapterSpan struct {
	id         int32
	start, end int64
}

// skipLookups tells a quest's kind from its id alone.
type skipLookups struct {
	eventChapters map[int32][]eventChapterSpan // quest -> its event chapters, by chapter id
	extra         map[int32]bool               // the extra quests
}

// skipLookupsOf is the lookups of the handler's game data. Replaced in tests.
var skipLookupsOf = func(h *QuestHandler) skipLookups { return loadSkipLookups(h.QuestCatalog) }

var (
	skipLookupsMu    sync.Mutex
	skipLookupsCache = map[*masterdata.QuestCatalog]skipLookups{}
)

// loadSkipLookups reads the event and extra quest tables once per loaded
// catalog (a reload builds a new catalog).
func loadSkipLookups(cat *masterdata.QuestCatalog) skipLookups {
	skipLookupsMu.Lock()
	defer skipLookupsMu.Unlock()
	if l, ok := skipLookupsCache[cat]; ok {
		return l
	}
	l := skipLookups{eventChapters: map[int32][]eventChapterSpan{}, extra: map[int32]bool{}}
	chapters, err := utils.ReadTable[masterdata.EntityMEventQuestChapter]("m_event_quest_chapter")
	if err != nil {
		log.Printf("[SkipTarget] read m_event_quest_chapter: %v", err)
	}
	groups, err := utils.ReadTable[masterdata.EntityMEventQuestSequenceGroup]("m_event_quest_sequence_group")
	if err != nil {
		log.Printf("[SkipTarget] read m_event_quest_sequence_group: %v", err)
	}
	sequences, err := utils.ReadTable[masterdata.EntityMEventQuestSequence]("m_event_quest_sequence")
	if err != nil {
		log.Printf("[SkipTarget] read m_event_quest_sequence: %v", err)
	}
	extras, err := utils.ReadTable[masterdata.EntityMExtraQuestGroup]("m_extra_quest_group")
	if err != nil {
		log.Printf("[SkipTarget] read m_extra_quest_group: %v", err)
	}
	sequenceQuests := map[int32][]int32{}
	for _, s := range sequences {
		sequenceQuests[s.EventQuestSequenceId] = append(sequenceQuests[s.EventQuestSequenceId], s.QuestId)
	}
	groupSequences := map[int32][]int32{}
	for _, g := range groups {
		groupSequences[g.EventQuestSequenceGroupId] = append(groupSequences[g.EventQuestSequenceGroupId], g.EventQuestSequenceId)
	}
	sort := func(spans []eventChapterSpan, add eventChapterSpan) []eventChapterSpan {
		i := len(spans)
		for i > 0 && spans[i-1].id > add.id {
			i--
		}
		if i > 0 && spans[i-1].id == add.id {
			return spans
		}
		spans = append(spans, eventChapterSpan{})
		copy(spans[i+1:], spans[i:])
		spans[i] = add
		return spans
	}
	for _, ch := range chapters {
		span := eventChapterSpan{id: ch.EventQuestChapterId, start: ch.StartDatetime, end: ch.EndDatetime}
		for _, seq := range groupSequences[ch.EventQuestSequenceGroupId] {
			for _, q := range sequenceQuests[seq] {
				l.eventChapters[q] = sort(l.eventChapters[q], span)
			}
		}
	}
	for _, e := range extras {
		l.extra[e.QuestId] = true
	}
	skipLookupsCache = map[*masterdata.QuestCatalog]skipLookups{cat: l}
	return l
}

// skipTarget is the campaign target of a skip of questId. The game names the
// chapter it skips the quest in (questChapterId); a quest in several event
// chapters is taken in that one, else in the one open now, else in the first.
func (h *QuestHandler) skipTarget(questId, questChapterId int32, nowMillis int64) campaign.QuestTarget {
	if _, ok := h.MainQuestChapterIdByQuestId[questId]; ok {
		return h.targetForMain(questId)
	}
	lookups := skipLookupsOf(h)
	chapters := lookups.eventChapters[questId]
	if len(chapters) == 0 {
		if lookups.extra[questId] {
			return h.targetForExtra(questId)
		}
		return h.targetForMain(questId)
	}
	for _, c := range chapters {
		if c.id == questChapterId {
			return h.targetForEvent(c.id, questId)
		}
	}
	for _, c := range chapters {
		if c.start <= nowMillis && nowMillis < c.end {
			return h.targetForEvent(c.id, questId)
		}
	}
	return h.targetForEvent(chapters[0].id, questId)
}
