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
