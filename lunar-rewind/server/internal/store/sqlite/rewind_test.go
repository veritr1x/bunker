package sqlite

import (
	"context"
	"path/filepath"
	"reflect"
	"testing"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestRewindRequiresWorkingBackup(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	users := New(db, nil)
	id, err := users.CreateUser("rollback", model.DefaultPlatform)
	if err != nil {
		t.Fatal(err)
	}
	before, err := users.LoadUser(id)
	if err != nil {
		t.Fatal(err)
	}
	move := func(u *store.UserState) error { u.MainQuest.HeadQuestSceneId = 601; return nil }
	if err := users.RewindStory(id, move); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec("CREATE TRIGGER reject_backup BEFORE INSERT ON bunker_rewind_backups BEGIN SELECT RAISE(ABORT, 'failed write'); END"); err != nil {
		t.Fatal(err)
	}
	if err := users.RewindStory(id, func(u *store.UserState) error { u.MainQuest.HeadQuestSceneId = 1201; return nil }); err == nil {
		t.Fatal("rewound without a backup")
	}
	if current, err := users.LoadUser(id); err != nil || current.MainQuest.HeadQuestSceneId != 601 {
		t.Fatalf("failed edit changed the save: %v", err)
	}
	if err := users.RestoreRewind(id); err != nil {
		t.Fatal(err)
	}
	if current, err := users.LoadUser(id); err != nil || !reflect.DeepEqual(before, current) {
		t.Fatalf("failed edit lost original backup: %v", err)
	}
}
