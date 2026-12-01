package missions

import (
	"strings"
	"testing"
)

// "Story quests" are the main story: the game gives "Clear 50 story quests"
// the condition of "Clear a main quest 50 times" (option group 4), not the
// Character Quests' (event type 6).
func TestStoryQuestsAreMainQuests(t *testing.T) {
	rules, err := loadRules()
	if err != nil {
		t.Fatal(err)
	}
	for _, id := range []int32{900501, 900502, 900503, 900504, 900505, 10101004} {
		r := rules.legacy[id]
		if r.Quest == nil || !r.Quest.Main || len(r.Quest.EventTypes) > 0 {
			t.Errorf("mission %d counts %+v, not the main quests", id, r.Quest)
		}
	}
	sheets, err := loadPanelSheets()
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, s := range sheets {
		for _, pg := range s.Pages {
			for _, p := range pg.Panels {
				if !strings.HasSuffix(p.Text, "story quests") {
					continue
				}
				found = true
				if p.Rule.Quest == nil || !p.Rule.Quest.Main {
					t.Errorf("%s, %q counts %+v, not the main quests", s.Name, p.Text, p.Rule.Quest)
				}
			}
		}
	}
	if !found {
		t.Error("no story quest panel")
	}
}
