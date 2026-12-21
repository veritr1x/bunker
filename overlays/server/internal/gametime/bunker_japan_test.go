package gametime

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

// A Japanese loop starts on the same Wednesday grid 23 weeks before Global's,
// opens at the Japanese launch (18 February 2021, 03:00 UTC) and ends with
// Global's loop.
func TestJapaneseTimeline(t *testing.T) {
	if JapanLaunch != rfc(t, "2021-02-17T02:00:00Z") || JapanLaunch+JapanFirstSummons != rfc(t, "2021-02-18T03:00:00Z") {
		t.Fatalf("Japanese launch %d", JapanLaunch)
	}
	if JapanLaunch+JapanLoopWeeks*weekMillis != Launch+LoopWeeks*weekMillis {
		t.Fatal("the Japanese loop should end with Global's")
	}
	var c Calendar
	raw := `{"version":1,"loop":1,"loopStart":` + itoa(JapanLaunch+300*weekMillis) + `,"speed":1,"launch":` + itoa(JapanLaunch) + `,"weeks":167}`
	if err := json.Unmarshal([]byte(raw), &c); err != nil {
		t.Fatal(err)
	}
	if !c.Japanese() || c.Weeks() != 167 || c.End() != c.LoopStart+167*weekMillis || c.FirstSummonsAfter() != JapanFirstSummons {
		t.Fatalf("Japanese calendar read as %+v", c)
	}
	defer SetCalendar(nil)
	SetCalendar(&c)
	if CalendarOffset() != 300*weekMillis || !JapaneseCalendar() {
		t.Fatalf("offset %d", CalendarOffset())
	}
	c.OriginalDates = true
	if ViewOffset() != 300*weekMillis {
		t.Fatalf("view offset %d", ViewOffset())
	}
	var global Calendar
	if global.Japanese() || global.Weeks() != LoopWeeks || global.LaunchTime() != Launch || global.FirstSummonsAfter() != FirstSummons {
		t.Fatal("a calendar without a timeline should be Global's")
	}
	if (*Calendar)(nil).Japanese() {
		t.Fatal("no calendar is not Japanese")
	}
}

// A Japanese calendar started before Japan's timeline was added replays Global's timeline until its
// loop ends; the next loop, which Pod Programs built on Japan's, takes Japan's
// launch and length from nextLaunch and nextWeeks.
func TestStartNextLoopMovesToTheJapaneseTimeline(t *testing.T) {
	dir := t.TempDir()
	master := filepath.Join(dir, "master.bin.e")
	os.WriteFile(master, []byte("loop1"), 0600)
	os.WriteFile(filepath.Join(dir, NextName), []byte("loop2"), 0600)
	path := filepath.Join(dir, "calendar.json")
	start := Launch + 280*weekMillis
	c := &Calendar{Loop: 2, LoopStart: start, Speed: 1, Next: NextName, NextLoop: 3, NextLaunch: JapanLaunch, NextWeeks: JapanLoopWeeks}
	if c.End() != start+LoopWeeks*weekMillis {
		t.Fatal("the legacy loop keeps Global's length")
	}
	got, err := StartNextLoop(path, master, c, c.End())
	if err != nil || got.Loop != 3 || got.LoopStart != c.End() || !got.Japanese() || got.Weeks() != JapanLoopWeeks ||
		got.NextLaunch != 0 || got.NextWeeks != 0 {
		t.Fatalf("next loop: %+v %v", got, err)
	}
	if (got.LoopStart-got.LaunchTime())%weekMillis != 0 {
		t.Fatal("the Japanese loop's offset is not whole weeks")
	}
	saved, err := LoadCalendar(path)
	if err != nil || !saved.Japanese() || saved.LoopStart != got.LoopStart {
		t.Fatalf("saved %+v %v", saved, err)
	}
	// A loop opens at Japan's first summons, 25 hours in.
	moved, err := OpenAtFirstSummons(path, saved, saved.LoopStart+21*3600000)
	if err != nil || moved.JumpMillis != dayMillis {
		t.Fatalf("not moved to the Japanese first summons: %+v %v", moved, err)
	}
	// Back to Global (master data switched to Global's): no timeline fields.
	os.WriteFile(filepath.Join(dir, NextName), []byte("loop4"), 0600)
	saved.Next, saved.NextLoop, saved.NextLaunch, saved.NextWeeks = NextName, 4, Launch, LoopWeeks
	back, err := StartNextLoop(path, master, saved, saved.End())
	if err != nil || back.Japanese() || back.LaunchMillis != 0 || back.LoopWeekCount != 0 || back.LoopStart != saved.End() {
		t.Fatalf("back to Global: %+v %v", back, err)
	}
}

func itoa(v int64) string {
	b, _ := json.Marshal(v)
	return string(b)
}
