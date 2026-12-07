package missions

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/utils"
)

// japaneseMaster reports whether the loaded master data is Japan's
// (20240405123139.bin.e): login bonus 2, each game's launch bonus, ended on
// 2021-03-31 in Japan and opened in July 2021 in Global. The same rule as
// service's. Call after the master is loaded.
func japaneseMaster(t *testing.T) bool {
	t.Helper()
	rows, err := utils.ReadTable[masterdata.EntityMLoginBonus]("m_login_bonus")
	if err != nil {
		t.Fatal(err)
	}
	for _, b := range rows {
		if b.LoginBonusId == 2 {
			return b.StartDatetime < 1617235200000
		}
	}
	return false
}
