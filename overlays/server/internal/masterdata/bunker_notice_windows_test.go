package masterdata

import (
	"testing"
	"time"
)

// noticeTime reads a notice's Pacific time: the notices say "PST" all year
// and mean UTC-8 (the summons that match their notices match it in summer too).
func noticeTime(t *testing.T, s string) int64 {
	t.Helper()
	at, err := time.ParseInLocation("2006-01-02 15:04", s, time.FixedZone("PST", -8*3600))
	if err != nil {
		t.Fatal(err)
	}
	return at.UnixMilli()
}

// The summons whose windows the audit of 2026-12 corrected keep their
// official notice's window: a start at the minute, an end at the last
// millisecond of the minute it names.
func TestSummonWindowsFollowTheirNotices(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	added := map[int32]newSummon{}
	for _, n := range file.New {
		added[n.Id] = n
	}
	for _, w := range []struct {
		id         int32
		notice     string
		start, end string // PST, as the notice gives them
	}{
		{183, "543", "2022-07-03 02:00", "2022-07-31 17:59"},
		{414, "722", "2022-09-25 18:00", "2022-10-05 17:59"},
		{534001, "723", "2022-09-25 18:00", "2022-10-05 17:59"},
		{540001, "895", "2022-12-31 18:00", "2023-01-15 17:59"},
		{515, "1197", "2023-06-25 18:00", "2023-06-29 17:59"},
		{557001, "1053", "2023-03-30 18:00", "2023-05-07 17:59"},
		{560001, "1051", "2023-03-30 18:00", "2023-05-07 17:59"},
		{572, "1443", "2023-11-16 18:00", "2023-12-02 17:59"}, // with event 507 (notices 1442, 1445)
		{602001, "1444", "2023-11-16 18:00", "2023-12-02 17:59"},
		{612001, "1615", "2024-02-17 18:00", "2024-04-29 21:59"},
	} {
		start, end := noticeTime(t, w.start), noticeTime(t, w.end)+59_999
		if r, ok := file.Rules[w.id]; ok && r.Start != 0 {
			if r.Start != start || r.End != end {
				t.Errorf("summon %d: rule window %d-%d, notice %s says %d-%d", w.id, r.Start, r.End, w.notice, start, end)
			}
			continue
		}
		if n, ok := added[w.id]; ok && n.Start != 0 {
			if n.Start != start || n.End != end {
				t.Errorf("summon %d: window %d-%d, notice %s says %d-%d", w.id, n.Start, n.End, w.notice, start, end)
			}
			continue
		}
		t.Errorf("summon %d: no window of its own", w.id)
	}
}
