package questflow

import (
	"os"
	"testing"
	"time"

	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/store"
)

// A new player's beginner campaign starts when they clear its unlock quest,
// not at their next game start (Lunar Tear 6444aa0). Runs on real game data.
func TestBeginnerCampaignStartsOnTheUnlockClear(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	now := time.Date(2023, 6, 1, 0, 0, 0, 0, time.UTC).UnixMilli()
	u := &store.UserState{RegisterDatetime: now - 1000}
	u.EnsureMaps()

	joinBeginnerOnClear(u, now)
	if u.Ext.Beginner.CampaignId != 0 {
		t.Fatalf("joined before the unlock quest was cleared: %+v", u.Ext.Beginner)
	}

	u.Quests[1] = store.UserQuestState{QuestId: 1, ClearCount: 1}
	joinBeginnerOnClear(u, now)
	if u.Ext.Beginner.CampaignId == 0 || u.Ext.Beginner.Datetime != now {
		t.Fatalf("clearing quest 1 did not start the campaign at the clear: %+v", u.Ext.Beginner)
	}

	joinBeginnerOnClear(u, now+5000)
	if u.Ext.Beginner.Datetime != now {
		t.Fatalf("a later clear restarted the campaign: %+v", u.Ext.Beginner)
	}
}
