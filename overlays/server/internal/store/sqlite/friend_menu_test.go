package sqlite

import (
	"context"
	"errors"
	"path/filepath"
	"reflect"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestLoadFriendMenuMatchesFullSave(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	id, err := s.CreateUser("friends", model.DefaultPlatform)
	if err != nil {
		t.Fatal(err)
	}

	// Old exports used UTC midnight as the day key. Keep the same
	// converted day and support history that the full player read returns.
	_, err = db.Exec(`UPDATE user_bunker_ext SET data = ?
		WHERE user_id = ?`, `{"friends":{"friends":[12,42],"sent":[42],"received":[12],"day":1704067200000,"totalSent":5},"pvp":{"point":765}}`, id)
	if err != nil {
		t.Fatal(err)
	}
	check := func() (store.FriendState, int32) {
		t.Helper()
		full, err := s.LoadUser(id)
		if err != nil {
			t.Fatal(err)
		}
		friends, point, err := s.LoadFriendMenu(id)
		if err != nil || !reflect.DeepEqual(full.Ext.Friends, friends) || full.Ext.Pvp.Point != point {
			t.Fatalf("friend menu got %+v, %d, %v, want %+v, %d", friends, point, err, full.Ext.Friends, full.Ext.Pvp.Point)
		}
		return friends, point
	}
	if friends, point := check(); len(friends.Friends) != 2 || friends.TotalSent != 5 || point != 765 {
		t.Fatal("saved contacts, support or Arena score missing")
	}
	if _, err := db.Exec("DELETE FROM user_bunker_ext WHERE user_id = ?", id); err != nil {
		t.Fatal(err)
	}
	check()
	if _, _, err := s.LoadFriendMenu(id + 1); !errors.Is(err, store.ErrNotFound) {
		t.Fatalf("missing player: %v", err)
	}
}
