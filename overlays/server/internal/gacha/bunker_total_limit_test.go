package gacha

import (
	"testing"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func totalLimitEntry() store.GachaCatalogEntry {
	return store.GachaCatalogEntry{
		GachaId: 199, GachaModeType: model.GachaModeBasic, GachaAutoResetType: model.GachaAutoResetNone,
		PricePhases: []store.GachaPricePhaseEntry{{
			PhaseId: 1991, PriceType: model.PriceTypeGem, Price: 0, DrawCount: 1, LimitExecCount: 22,
		}},
	}
}

// A whole-run limit (summon 199) ignores the per-day counts saved before it
// and then counts every draw, across days, up to its limit.
func TestTotalLimitCountsFromZeroThenForTheWholeRun(t *testing.T) {
	masterdata.SetPhaseRulesForTest(map[int32]masterdata.PhaseRule{1991: {Total: true}})
	defer masterdata.SetPhaseRulesForTest(nil)
	entry := totalLimitEntry()
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	user.Ext.GachaExec = map[int32]store.GachaExecState{1991: {Count: 22, Day: gametime.StartOfDay(gametime.NowMillis())}}
	if got := ExecCount(user, entry, 1991); got != 0 {
		t.Fatalf("a per-day count carried over: %d", got)
	}
	if _, err := testHandler().HandleDraw(user, entry, 1991, 1); err != nil {
		t.Fatal(err)
	}
	if st := user.Ext.GachaExec[1991]; st.Count != 1 || !st.Total {
		t.Fatalf("after one draw: %+v", st)
	}
	// A count from an earlier day still counts.
	user.Ext.GachaExec[1991] = store.GachaExecState{Count: 21, Day: 1, Total: true}
	if _, err := testHandler().HandleDraw(user, entry, 1991, 1); err != nil {
		t.Fatal(err)
	}
	if _, err := testHandler().HandleDraw(user, entry, 1991, 1); err == nil {
		t.Fatal("a 23rd draw went through")
	}
}

// A daily free summon still starts again each day.
func TestDailyLimitStillResets(t *testing.T) {
	masterdata.SetPhaseRulesForTest(nil)
	entry := totalLimitEntry()
	entry.GachaAutoResetType = model.GachaAutoResetDaily
	entry.PricePhases[0].LimitExecCount = 1
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	user.Ext.GachaExec = map[int32]store.GachaExecState{1991: {Count: 1, Day: 1}}
	if got := ExecCount(user, entry, 1991); got != 0 {
		t.Fatalf("yesterday's draw counted: %d", got)
	}
	user.Ext.GachaExec[1991] = store.GachaExecState{Count: 1, Day: gametime.StartOfDay(gametime.NowMillis())}
	if got := ExecCount(user, entry, 1991); got != 1 {
		t.Fatalf("today's draw: %d", got)
	}
}
