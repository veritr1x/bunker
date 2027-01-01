package lunarbase

import (
	"fmt"
	"strings"
	"testing"

	"lunar-tear/server/internal/store"
)

// Pod Programs › Mission Editor: missions are completed as claimable or as
// claimed, and reset; a cleared mission is not completed a second time.
func TestSetMissions(t *testing.T) {
	path := storySave(t)
	base := fmt.Sprintf(`"db_path":%q,"user_id":1`, path)
	run := func(status int, missions string) int {
		t.Helper()
		applied, _ := storyRun(t, fmt.Sprintf(`{"action":"set_missions",%s,"mission_edit":{"status":%d,"missions":[%s]}}`, base, status, missions))
		return applied
	}
	mission := func(id int32) (store.UserMissionState, bool) {
		rec, ok := setItemsUser(t, path).Missions[id]
		return rec, ok
	}

	if n := run(2, `{"id":31,"target":1},{"id":33,"target":5}`); n != 2 {
		t.Fatalf("completed %d", n)
	}
	rec, _ := mission(33)
	if rec.ProgressValue != 5 || rec.MissionProgressStatusType != 2 || rec.ClearDatetime == 0 || rec.StartDatetime == 0 || rec.LatestVersion == 0 {
		t.Fatalf("claimable: %+v", rec)
	}

	// Completing as claimed leaves the one waiting to be claimed alone.
	if n := run(9, `{"id":33,"target":5},{"id":34,"target":1}`); n != 1 {
		t.Fatalf("completed %d", n)
	}
	if rec, _ := mission(33); rec.MissionProgressStatusType != 2 {
		t.Fatalf("a claimable mission became %d", rec.MissionProgressStatusType)
	}
	if rec, _ := mission(34); rec.MissionProgressStatusType != 9 || rec.ProgressValue != 1 {
		t.Fatalf("claimed: %+v", rec)
	}

	// Reset: back to nothing done; a mission the save never had stays out of it.
	if n := run(1, `{"id":33},{"id":34},{"id":99}`); n != 2 {
		t.Fatalf("reset %d", n)
	}
	if rec, _ := mission(34); rec.MissionProgressStatusType != 1 || rec.ProgressValue != 0 || rec.ClearDatetime != 0 {
		t.Fatalf("reset: %+v", rec)
	}
	if _, ok := mission(99); ok {
		t.Fatal("reset made a row for a mission never started")
	}
	if n := run(1, `{"id":33}`); n != 0 {
		t.Fatalf("a second reset changed %d", n)
	}
	if n := run(2, `{"id":33,"target":5}`); n != 1 {
		t.Fatalf("a reset mission was not completed again: %d", n)
	}

	for _, tc := range []struct{ raw, want string }{
		{`{"action":"set_missions",` + base + `}`, "missions list is empty"},
		{`{"action":"set_missions",` + base + `,"mission_edit":{"status":3,"missions":[{"id":31,"target":1}]}}`, "unsupported mission status"},
		{`{"action":"set_missions",` + base + `,"mission_edit":{"status":2,"missions":[{"id":0,"target":1}]}}`, "mission id required"},
		{`{"action":"set_missions",` + base + `,"mission_edit":{"status":2,"missions":[{"id":35}]}}`, "mission target required"},
	} {
		ok, msg := actionReply(t, tc.raw)
		if ok || !strings.Contains(msg, tc.want) {
			t.Fatalf("%s: ok %v error %q, want %q", tc.raw, ok, msg, tc.want)
		}
	}
	if _, ok := mission(35); ok {
		t.Fatal("a refused edit changed the save")
	}
}

// Reset pass: a pass's points and claimed levels go with its missions; other
// passes, and a premium pass bought, are kept.
func TestResetMissionPass(t *testing.T) {
	path := storySave(t)
	db, st, err := openDB(path)
	if err != nil {
		t.Fatal(err)
	}
	_, err = st.UpdateUser(1, func(u *store.UserState) {
		u.Ext.EnsureMaps()
		for _, id := range []int32{10011, 10012} {
			u.Ext.MissionPass[id] = store.MissionPassPointState{MissionPassId: id, Point: 1500, PremiumRewardReceivedLevel: 15, NoPremiumRewardReceivedLevel: 15, LatestVersion: 7}
		}
		u.PremiumItems[10012] = 5
		u.Missions[2002401] = store.UserMissionState{MissionId: 2002401, ProgressValue: 3, MissionProgressStatusType: 9, ClearDatetime: 6, LatestVersion: 7}
	})
	db.Close()
	if err != nil {
		t.Fatal(err)
	}
	base := fmt.Sprintf(`"db_path":%q,"user_id":1`, path)
	reset := `{"action":"set_missions",` + base + `,"mission_edit":{"status":1,"pass":10012,"missions":[{"id":2002401}]}}`

	if n, _ := storyRun(t, reset); n != 2 {
		t.Fatalf("reset changed %d", n)
	}
	u := setItemsUser(t, path)
	if p, ok := u.Ext.MissionPass[10012]; ok {
		t.Fatalf("the pass kept %+v", p)
	}
	if rec := u.Missions[2002401]; rec.MissionProgressStatusType != 1 || rec.ProgressValue != 0 || rec.ClearDatetime != 0 {
		t.Fatalf("its mission: %+v", rec)
	}
	if p := u.Ext.MissionPass[10011]; p.Point != 1500 || p.NoPremiumRewardReceivedLevel != 15 {
		t.Fatalf("another pass changed: %+v", p)
	}
	if u.PremiumItems[10012] != 5 {
		t.Fatal("the premium pass was taken")
	}
	if n, _ := storyRun(t, reset); n != 0 {
		t.Fatalf("a second reset changed %d", n)
	}
	// A pass with points and no mission to reset.
	if n, _ := storyRun(t, `{"action":"set_missions",`+base+`,"mission_edit":{"status":1,"pass":10011}}`); n != 1 {
		t.Fatalf("points alone: changed %d", n)
	}

	for _, edit := range []string{`{"status":2,"pass":10012,"missions":[{"id":31,"target":1}]}`, `{"status":1,"pass":-1}`} {
		if ok, msg := actionReply(t, `{"action":"set_missions",`+base+`,"mission_edit":`+edit+`}`); ok || !strings.Contains(msg, "can only be reset") {
			t.Fatalf("%s: ok %v error %q", edit, ok, msg)
		}
	}
}
