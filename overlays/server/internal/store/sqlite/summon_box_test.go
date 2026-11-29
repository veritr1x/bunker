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

func TestLoadSummonBox(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	uid, err := s.CreateUser("box-reader", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	const banner = 329001
	if _, err := s.LoadSummonBox(uid+1, banner); !errors.Is(err, store.ErrNotFound) {
		t.Fatalf("missing player: %v", err)
	}
	box, err := s.LoadSummonBox(uid, banner)
	if err != nil || box.BoxNumber != 0 || len(box.BoxDrewCounts) != 0 {
		t.Fatalf("fresh box: %+v, %v", box, err)
	}
	if _, err := s.UpdateUser(uid, func(u *store.UserState) {
		u.Gacha.BannerStates[banner] = store.GachaBannerState{GachaId: banner, BoxNumber: 3, BoxDrewCounts: map[int32]int32{0: 1, 9: 8}}
		u.Gacha.BannerStates[banner+1] = store.GachaBannerState{GachaId: banner + 1, BoxNumber: 2, BoxDrewCounts: map[int32]int32{0: 5}}
	}); err != nil {
		t.Fatal(err)
	}
	box, err = s.LoadSummonBox(uid, banner)
	if err != nil || box.BoxNumber != 3 || len(box.BoxDrewCounts) != 2 || box.BoxDrewCounts[0] != 1 || box.BoxDrewCounts[9] != 8 {
		t.Fatalf("drawn box: %+v, %v", box, err)
	}
}
