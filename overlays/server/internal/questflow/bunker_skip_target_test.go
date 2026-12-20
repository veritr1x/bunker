package questflow

import (
	"os"
	"testing"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

const (
	testEventQuest   = 1000200121
	testEventChapter = 2001
	testOtherChapter = 2010
)

// useEventChapters makes testEventQuest a quest of two event chapters of type
// eventType: testEventChapter (open from 100 to 200) and testOtherChapter
// (open from 300 to 400).
func useEventChapters(t *testing.T, h *QuestHandler, eventType int32) {
	t.Helper()
	saved := skipLookupsOf
	t.Cleanup(func() { skipLookupsOf = saved })
	skipLookupsOf = func(*QuestHandler) skipLookups {
		return skipLookups{
			eventChapters: map[int32][]eventChapterSpan{testEventQuest: {
				{id: testEventChapter, start: 100, end: 200},
				{id: testOtherChapter, start: 300, end: 400},
			}},
			extra: map[int32]bool{77: true},
		}
	}
	h.EventQuestTypeByChapterId = map[int32]int32{testEventChapter: eventType, testOtherChapter: eventType}
	h.MainQuestChapterIdByQuestId = map[int32]int32{testQuest: 5}
}

func TestSkipTargetIsTheQuestsOwnKind(t *testing.T) {
	h := testHandler()
	useEventChapters(t, h, eventQuestTypeDungeon)
	event := func(chapter int32) campaign.QuestTarget {
		return campaign.QuestTarget{QuestId: testEventQuest, QuestType: campaign.QuestTypeEventQuest, EventQuestType: eventQuestTypeDungeon, ChapterId: chapter}
	}
	for _, c := range []struct {
		name           string
		quest, chapter int32
		now            int64
		want           campaign.QuestTarget
	}{
		{"the chapter the game names", testEventQuest, testOtherChapter, 150, event(testOtherChapter)},
		{"no chapter named: the open one", testEventQuest, 0, 350, event(testOtherChapter)},
		{"a chapter that does not hold the quest: the open one", testEventQuest, 9999, 150, event(testEventChapter)},
		{"none open: the first", testEventQuest, 0, 250, event(testEventChapter)},
		{"a main-story quest", testQuest, 0, 150, campaign.QuestTarget{QuestId: testQuest, QuestType: campaign.QuestTypeMainQuest, ChapterId: 5}},
		{"a main-story quest whatever chapter is named", testQuest, testEventChapter, 150, campaign.QuestTarget{QuestId: testQuest, QuestType: campaign.QuestTypeMainQuest, ChapterId: 5}},
		{"an extra quest", 77, 0, 150, campaign.QuestTarget{QuestId: 77, QuestType: campaign.QuestTypeExtraQuest}},
		{"a quest of no list", 88, 0, 150, campaign.QuestTarget{QuestId: 88, QuestType: campaign.QuestTypeMainQuest}},
	} {
		if got := h.skipTarget(c.quest, c.chapter, c.now); got != c.want {
			t.Errorf("%s: %+v, want %+v", c.name, got, c.want)
		}
	}
}

// A skipped subquest pays what a clear of it pays: an event quest that is
// neither a guerrilla quest nor a dungeon has no Slab Fragments, which only
// the main story drops on every clear.
func TestSkippedEventQuestPaysAsAnEventQuest(t *testing.T) {
	h := testHandler()
	useEventChapters(t, h, 1)
	h.QuestById[testEventQuest] = masterdata.EntityMQuest{QuestId: testEventQuest, Stamina: 10, IsUsableSkipTicket: true}
	h.MaxStaminaByLevel = map[int32]int32{1: 50}
	u := testUser()
	u.Status.Level = 1
	u.Status.StaminaMilliValue = 50000
	u.ConsumableItems[2003] = 5
	u.Quests[testEventQuest] = store.UserQuestState{QuestId: testEventQuest, QuestStateType: model.UserQuestStateTypeCleared} // skips need a cleared quest

	out, err := h.HandleQuestSkip(u, testEventQuest, testEventChapter, 3, 1, 150)
	if err != nil {
		t.Fatal(err)
	}
	for _, d := range out.DropRewards {
		if d.PossessionId == smallSlabFragment || d.PossessionId == mediumSlabFragment {
			t.Fatalf("an event quest's skip dropped a main-story Slab Fragment: %+v", out.DropRewards)
		}
	}
	if u.Quests[testEventQuest].ClearCount != 3 || u.Status.StaminaMilliValue != 20000 {
		t.Fatalf("clears %d stamina %d", u.Quests[testEventQuest].ClearCount, u.Status.StaminaMilliValue)
	}
}

// On the game data: the Dark Lair's Easy quest (15 stamina) is an EX Character
// Quest, which the half-stamina campaigns target as an event quest. A skip of
// it during one costs the 7 the game shows.
func TestSkipPriceOnTheGameData(t *testing.T) {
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
	campaigns, err := campaign.Load()
	if err != nil {
		t.Fatal(err)
	}
	h := &QuestHandler{QuestCatalog: cat, Campaigns: campaigns}
	const darkLairEasy = 110008
	quest := h.QuestById[darkLairEasy]
	if quest.Stamina != 15 || !quest.IsUsableSkipTicket {
		t.Fatalf("quest %d: %+v", darkLairEasy, quest)
	}
	if n := len(skipLookupsOf(h).eventChapters); n < 2000 {
		t.Fatalf("%d quests have an event chapter", n)
	}
	rows, err := utils.ReadTable[masterdata.EntityMQuestCampaign]("m_quest_campaign")
	if err != nil {
		t.Fatal(err)
	}
	u := testUser()
	halved := 0
	for _, r := range rows {
		target := h.skipTarget(darkLairEasy, 0, r.StartDatetime)
		if target.QuestType != campaign.QuestTypeEventQuest || target.ChapterId == 0 {
			t.Fatalf("target %+v", target)
		}
		switch got := h.staminaWithCampaign(u, quest.Stamina, target, r.StartDatetime); got {
		case 7:
			halved++
		case 15:
		default:
			t.Fatalf("at %d the skip costs %d", r.StartDatetime, got)
		}
		if got := h.staminaWithCampaign(u, quest.Stamina, h.targetForMain(darkLairEasy), r.StartDatetime); got == 7 && halved == 0 {
			t.Fatalf("at %d a main-story target is halved too: the test proves nothing", r.StartDatetime)
		}
	}
	if halved == 0 {
		t.Fatal("no campaign halves the Dark Lair's skip")
	}
}
