package masterdata

import "testing"

// Every level of every event summon, the refilling last one included, has
// Featured Items: an empty Lv. 7 page showed nothing but its art.
func TestEveryEventSummonLevelHasFeaturedItems(t *testing.T) {
	loadTestMaster(t)
	AddEventSummons(nil)
	eventSummons.RLock()
	events := eventSummons.file.Events
	eventSummons.RUnlock()
	if len(events) == 0 {
		t.Fatal("no event summons")
	}
	for _, e := range events {
		for i, l := range e.Levels {
			n := 0
			for _, p := range l.Items {
				if p.Main {
					n++
				}
			}
			if n == 0 {
				t.Errorf("summon %d level %d features nothing", e.Base, i+1)
			}
		}
	}
}

// The rebuilt last level features its rare prizes, not gold or the common
// materials, and none becomes a target.
func TestLastLevelFeaturesItsRarePrizes(t *testing.T) {
	f := eventSummonsFile{Events: []EventSummon{{Base: 302001, Levels: []EventLevel{
		{Items: []BoxPrize{{Type: 2, Id: 1, Stock: 1, Main: true, Target: true}}},
		{Items: []BoxPrize{
			{Type: 6, Id: 1, Count: 1000, Stock: 30},
			{Type: 6, Id: 3002, Count: 1, Stock: 1},
			{Type: 12, Count: 10, Stock: 5},
			{Type: 5, Id: 100004, Count: 1, Stock: 53},
		}},
	}}}}
	got := withFeaturedLastLevels(f).Events[0].Levels[1].Items
	want := []bool{false, true, true, false}
	for i, p := range got {
		if p.Main != want[i] || p.Target {
			t.Errorf("prize %d (%d/%d): main %v target %v", i, p.Type, p.Id, p.Main, p.Target)
		}
	}
	if f.Events[0].Levels[1].Items[1].Main {
		t.Error("the input changed")
	}
}
