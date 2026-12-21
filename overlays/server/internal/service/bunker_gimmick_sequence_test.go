package service

import (
	"context"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// sequenceUsers is memUsers with the one-row fast path, counting full loads.
type sequenceUsers struct {
	*memUsers
	loads, updates int
	full           bool // the save is at the row cap
}

func (s *sequenceUsers) LoadUser(id int64) (store.UserState, error) {
	s.loads++
	return s.memUsers.LoadUser(id)
}

func (s *sequenceUsers) UpdateUser(id int64, mutate func(*store.UserState)) (store.UserState, error) {
	s.updates++
	return s.memUsers.UpdateUser(id, mutate)
}

func (s *sequenceUsers) EnsureGimmickSequence(_ int64, scheduleId, sequenceId int32, maxRows int) (bool, bool, error) {
	if s.full {
		return false, false, nil
	}
	key := store.GimmickSequenceKey{GimmickSequenceScheduleId: scheduleId, GimmickSequenceId: sequenceId}
	if _, ok := s.user.Gimmick.Sequences[key]; ok {
		return false, true, nil
	}
	s.user.Gimmick.Sequences[key] = store.GimmickSequenceState{Key: key}
	return true, true, nil
}

// UpdateSequence (sent for each sequence while a map loads) adds its row
// without loading the save, and sends the game the new row itself.
func TestUpdateSequenceWritesOneRow(t *testing.T) {
	ctx := context.Background()
	req := &pb.UpdateSequenceRequest{GimmickSequenceScheduleId: 7, GimmickSequenceId: 70}
	check := func(name string, resp *pb.UpdateSequenceResponse, wantRow bool) {
		t.Helper()
		d := resp.DiffUserData["IUserGimmickSequence"]
		if got := d != nil && strings.Contains(d.UpdateRecordsJson, `"gimmickSequenceId":70`); got != wantRow {
			t.Fatalf("%s: diff %v, want the row %v", name, resp.DiffUserData, wantRow)
		}
		if wantRow && len(resp.DiffUserData) != 1 {
			t.Fatalf("%s: diff has other tables: %v", name, resp.DiffUserData)
		}
	}

	fast := &sequenceUsers{memUsers: newMemUsers()}
	srv := NewGimmickServiceServer(fast, fast, nil)
	resp, err := srv.UpdateSequence(ctx, req)
	if err != nil {
		t.Fatal(err)
	}
	check("new row", resp, true)
	resp, _ = srv.UpdateSequence(ctx, req)
	check("existing row", resp, false)
	if fast.loads != 0 || fast.updates != 0 {
		t.Fatalf("fast path loaded the save %d times, updated %d", fast.loads, fast.updates)
	}

	// At the row cap, or without the fast path, the full update runs.
	full := &sequenceUsers{memUsers: newMemUsers(), full: true}
	resp, err = NewGimmickServiceServer(full, full, nil).UpdateSequence(ctx, req)
	if err != nil {
		t.Fatal(err)
	}
	check("full save", resp, true)
	if full.updates != 1 {
		t.Fatalf("full save: %d updates", full.updates)
	}
	plain := newMemUsers()
	resp, _ = NewGimmickServiceServer(plain, plain, nil).UpdateSequence(ctx, req)
	check("plain store", resp, true)
	resp, _ = NewGimmickServiceServer(plain, plain, nil).UpdateSequence(ctx, req)
	check("plain store again", resp, false)
}

// A schedule keeps the step the player reached: an imported Hidden Story at
// its last, cleared step gets no uncleared first step beside it (which
// reopened it on cleared maps), and a stray one from before is dropped.
func TestSequenceSchedulesKeepTheStepReached(t *testing.T) {
	k := func(sched, seq int32) store.GimmickSequenceKey {
		return store.GimmickSequenceKey{GimmickSequenceScheduleId: sched, GimmickSequenceId: seq}
	}
	u := store.SeedUserState(1, "map", 0, model.DefaultPlatform)
	u.Gimmick.Sequences = map[store.GimmickSequenceKey]store.GimmickSequenceState{
		k(1, 13): {Key: k(1, 13), IsGimmickSequenceCleared: true}, // imported: last step, cleared
		k(2, 23): {Key: k(2, 23), IsGimmickSequenceCleared: true}, // cleared, with a stray first step
		k(2, 21): {Key: k(2, 21)},
		k(3, 32): {Key: k(3, 32)}, // part way along
		k(4, 41): {Key: k(4, 41)}, // no longer eligible
	}
	pruned, added := syncSequenceSchedules(u, []store.GimmickSequenceKey{k(1, 11), k(2, 21), k(3, 31), k(5, 51)})
	want := []store.GimmickSequenceKey{k(1, 13), k(2, 23), k(3, 32), k(5, 51)}
	if pruned != 2 || added != 1 || len(u.Gimmick.Sequences) != len(want) {
		t.Fatalf("pruned %d added %d: %v", pruned, added, u.Gimmick.Sequences)
	}
	for _, key := range want {
		if _, ok := u.Gimmick.Sequences[key]; !ok {
			t.Fatalf("missing %v: %v", key, u.Gimmick.Sequences)
		}
	}
}
