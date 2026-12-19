package masterdata

import (
	"testing"

	"lunar-tear/server/internal/gametime"
)

// On Japan's timeline no Global notice window applies and no recovered summon
// runs on its Global window; twins and summons without a window stay.
func TestWithoutGlobalWindows(t *testing.T) {
	file := summonRulesFile{
		Rules: map[int32]summonRule{183: {Start: 10, End: 20, Loops: 12}, 199: {Src: "free"}},
		New: []newSummon{{Id: 534001, Start: 5, End: 6}, {Id: 184, Pair: 183}, {Id: 900, Lineup: 7},
			{Id: 970001, Start: gametime.Launch, End: alwaysOpenEnd}},
	}
	got := withoutGlobalWindows(file)
	if r := got.Rules[183]; r.Start != 0 || r.End != 0 || r.Loops != 12 {
		t.Fatalf("rule 183 kept its Global window or lost its terms: %+v", r)
	}
	if got.Rules[199].Src != "free" {
		t.Fatal("rule 199 lost its terms")
	}
	ids := map[int32]bool{}
	for _, n := range got.New {
		ids[n.Id] = true
		if n.Id == 970001 && n.Start != gametime.JapanLaunch {
			t.Fatalf("the ticket summon opens at %d, not Japan's launch", n.Start)
		}
	}
	if ids[534001] || !ids[184] || !ids[900] || !ids[970001] {
		t.Fatalf("added summons %v", ids)
	}
	if file.Rules[183].Start != 10 || len(file.New) != 4 || file.New[3].Start != gametime.Launch {
		t.Fatal("the shared rules file was changed")
	}
	// With the calendar off the windows are left alone anyway.
	entries := applyNoticeWindows(nil, got.Rules, 0, false)
	if entries != nil {
		t.Fatal("no entries in, none out")
	}
}

// Japan's own event runs (event_runs_jp.json) parse, and give chapter 501
// (Automata's second Japanese event, three runs) its earlier runs.
func TestJapaneseEventRuns(t *testing.T) {
	table, err := ParseEventRuns(eventRunsJapanJSON)
	if err != nil {
		t.Fatal(err)
	}
	if len(table.runs) < 29 || len(table.runs[501]) != 3 || table.runs[501][2] != nil || table.runs[501][0] == nil {
		t.Fatalf("Japanese runs: %d chapters, 501: %v", len(table.runs), table.runs[501])
	}
}
