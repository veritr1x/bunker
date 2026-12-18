package userdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// The client's first load stops on a table sent as null; empty tables must be [].
func TestNoTableIsNull(t *testing.T) {
	user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	for name, js := range FullClientTableMap(*user) {
		if js == "null" || js == "" {
			t.Errorf("%s is %q", name, js)
		}
	}
}

// Replay-flow rewards paid and the game's past conversions are sent as the game kept them.
func TestReplayRewardAndConversionTables(t *testing.T) {
	before := store.SeedUserState(7, "u", 0, model.DefaultPlatform)
	if got := projectTable("IUserQuestReplayFlowRewardGroup", *before) + projectTable("IUserPossessionAutoConvert", *before); got != "[][]" {
		t.Fatalf("a new player has %s", got)
	}
	after := store.CloneUserState(*before)
	after.Ext.ReplayFlowRewards = map[int32]int64{30002: 2000, 30001: 1000}
	after.Ext.AutoConverts = []store.AutoConvertState{{PossessionType: 5, PossessionId: 501001, FromCount: 10,
		ToPossessionType: 5, ToPossessionId: 322002, ToCount: 1, ConvertDatetime: 3000, LatestVersion: 91}}
	want := `[{"latestVersion":1000,"questReplayFlowRewardGroupId":30001,"receiveDatetime":1000,"userId":7},` +
		`{"latestVersion":2000,"questReplayFlowRewardGroupId":30002,"receiveDatetime":2000,"userId":7}]`
	if got := projectTable("IUserQuestReplayFlowRewardGroup", after); got != want {
		t.Errorf("replay rewards: %s", got)
	}
	want = `[{"convertDatetime":3000,"fromCount":10,"latestVersion":91,"possessionId":501001,"possessionType":5,` +
		`"toCount":1,"toPossessionId":322002,"toPossessionType":5,"userId":7}]`
	if got := projectTable("IUserPossessionAutoConvert", after); got != want {
		t.Errorf("conversions: %s", got)
	}
	changed := false
	for _, table := range bunkerChangedTables(before, &after) {
		changed = changed || table == "IUserQuestReplayFlowRewardGroup"
	}
	if !changed || bunkerKeyFields("IUserQuestReplayFlowRewardGroup") == nil {
		t.Error("a reward paid in a request is not sent with it")
	}
}
