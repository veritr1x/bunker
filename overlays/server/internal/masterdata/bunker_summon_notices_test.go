package masterdata

import "testing"

// The notice pack's summon map links 416 to 734 (its paid twin's notice) and
// 428 to 839 (438's, Yuletide Snowfall). The rules' own notices win over it
// (service.summonNotice), so these must stay.
func TestSummonsKeepTheirOwnNotices(t *testing.T) {
	file, err := loadSummonRulesFile()
	if err != nil {
		t.Fatal(err)
	}
	for id, notice := range map[int32]int32{416: 733, 428: 801} {
		if got := file.Rules[id].Notice; got != notice {
			t.Errorf("summon %d: notice %d, want %d", id, got, notice)
		}
	}
}
