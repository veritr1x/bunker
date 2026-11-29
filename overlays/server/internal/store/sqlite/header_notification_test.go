package sqlite

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestLoadHeaderNotification(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	id, err := s.CreateUser("header", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	other, err := s.CreateUser("other", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`INSERT INTO user_gifts (user_id, user_gift_uuid, is_received, expiration_datetime)
		VALUES (?, 'no-date', 0, NULL), (?, 'zero', 0, 0), (?, 'expires-now', 0, 100),
		(?, 'future', 0, 101), (?, 'expired', 0, 99), (?, 'received', 1, NULL), (?, 'other', 0, NULL)`,
		id, id, id, id, id, id, other); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`UPDATE user_notification SET gift_not_receive_count = 99,
		friend_request_receive_count = 3, is_exist_unread_information = 1 WHERE user_id = ?`, id); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		now   int64
		count int32
	}{{100, 4}, {101, 3}, {102, 2}} {
		got, err := s.LoadHeaderNotification(id, tc.now)
		want := store.NotificationState{GiftNotReceiveCount: tc.count, FriendRequestReceiveCount: 3, IsExistUnreadInformation: true}
		if err != nil || got != want {
			t.Fatalf("at %d got %+v, %v, want %+v", tc.now, got, err, want)
		}
	}
	if _, err := db.Exec("DELETE FROM user_notification WHERE user_id = ?", other); err != nil {
		t.Fatal(err)
	}
	got, err := s.LoadHeaderNotification(other, 100)
	if err != nil || got != (store.NotificationState{GiftNotReceiveCount: 1}) {
		t.Fatalf("player without a notification row: %+v, %v", got, err)
	}
	if _, err := s.LoadHeaderNotification(other+1, 100); !errors.Is(err, store.ErrNotFound) {
		t.Fatalf("missing player: %v", err)
	}
}
