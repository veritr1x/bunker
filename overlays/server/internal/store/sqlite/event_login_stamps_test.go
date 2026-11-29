package sqlite

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestEventLoginStampPersistsWithoutOtherExtensionChanges(t *testing.T) {
	path := filepath.Join(t.TempDir(), "game.db")
	db, err := database.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	users := New(db, time.Now)
	id, err := users.CreateUser("weekly-calendar", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	// Finish any one-off upgrades before the event card becomes the only change.
	if _, err := users.UpdateUser(id, func(*store.UserState) {}); err != nil {
		t.Fatal(err)
	}
	card := store.UserLoginBonusState{LoginBonusId: 2, CurrentPageNumber: 1, LatestRewardReceiveDatetime: gametime.NowMillis()}
	for _, stamp := range []int32{1, 2} {
		card.CurrentStampNumber = stamp
		if _, err := users.UpdateUser(id, func(u *store.UserState) {
			if u.Ext.EventLoginBonuses == nil {
				u.Ext.EventLoginBonuses = map[int32]store.UserLoginBonusState{}
			}
			u.Ext.EventLoginBonuses[card.LoginBonusId] = card
		}); err != nil {
			t.Fatal(err)
		}
		reopened, err := database.Open(path)
		if err != nil {
			t.Fatal(err)
		}
		user, err := New(reopened, time.Now).LoadUser(id)
		reopened.Close()
		if err != nil || user.Ext.EventLoginBonuses[card.LoginBonusId] != card {
			t.Fatalf("reopened event card after stamp %d: %+v, %v", stamp, user.Ext.EventLoginBonuses, err)
		}
	}
}
