package sqlite

import (
	"context"
	"database/sql"
	"errors"
	"maps"
	"path/filepath"
	"reflect"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestMemoirSettingsRefreshesPersistedMissionKeys(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	uid, err := s.CreateUser("missions", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	const first int32 = 8100000
	if _, err := db.Exec(`CREATE UNIQUE INDEX imported_mission_values ON user_missions(user_id, progress_value)
		WHERE mission_id >= 8100000`); err != nil {
		t.Fatal(err)
	}
	update := func(fn func(*store.UserState)) store.UserState {
		t.Helper()
		u, err := s.UpdateUser(uid, fn)
		if err != nil {
			t.Fatal(err)
		}
		disk, err := New(db, time.Now).loadStored(uid)
		if err != nil || !maps.Equal(u.Missions, disk.Missions) {
			t.Fatal("mission snapshot diverged from the saved rows", err)
		}
		return u
	}
	update(func(u *store.UserState) {
		u.AutoSaleSettings[1] = store.AutoSaleSettingState{PossessionAutoSaleItemType: 1, PossessionAutoSaleItemValue: "1"}
		for i := int32(0); i < 1001; i++ {
			u.Missions[first+i] = store.UserMissionState{ProgressValue: i}
		}
	})
	u := update(func(u *store.UserState) {
		clear(u.AutoSaleSettings)
		delete(u.Missions, first+1)
		// This also evicts the previous owner of progress value zero.
		u.Missions[first+1001] = store.UserMissionState{ProgressValue: 0}
	})
	for _, id := range []int32{first, first + 1} {
		if _, found := u.Missions[id]; found {
			t.Fatalf("deleted mission %d stayed in the snapshot", id)
		}
	}
	if u.Missions[first+1001].MissionId != first+1001 {
		t.Fatal("the replacement did not retain its persisted mission ID")
	}
}

func TestCollectionSnapshot(t *testing.T) {
	path := filepath.Join(t.TempDir(), "game.db")
	db, err := database.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	create := func(name string) int64 {
		t.Helper()
		id, err := s.CreateUser(name, model.ClientPlatform{})
		if err != nil {
			t.Fatal(err)
		}
		return id
	}
	load := func(id int64) store.UserState {
		t.Helper()
		u, err := s.loadStored(id)
		if err != nil {
			t.Fatal(err)
		}
		return u
	}
	exec := func(db *sql.DB, query string, args ...any) {
		t.Helper()
		if _, err := db.Exec(query, args...); err != nil {
			t.Fatal(err)
		}
	}
	first, second := create("first"), create("second")
	_, err = s.UpdateUser(first, func(u *store.UserState) {
		u.Materials[1234] = 10
		u.DeckParts["test"] = []string{"part"}
		u.Gacha.BannerStates[9876] = store.GachaBannerState{GachaId: 9876, BoxDrewCounts: map[int32]int32{2: 3}}
		u.Gifts.NotReceived = append(u.Gifts.NotReceived, store.NotReceivedGiftState{
			UserGiftUuid: "snapshot-test", GiftCommon: store.GiftCommonState{EquipmentData: []byte{7, 8}},
		})
	})
	if err != nil {
		t.Fatal(err)
	}
	u := load(first)
	cached := s.collections.Load()
	if cached == nil || cached.version.userID != first {
		t.Fatal("read did not cache collections")
	}
	warm := load(first)
	if s.collections.Load() != cached || !reflect.DeepEqual(warm, u) {
		t.Fatal("warm read changed stored data or missed the cache")
	}
	warm.Materials[1234]++
	warm.DeckParts["test"][0] = "different"
	warm.Gacha.BannerStates[9876].BoxDrewCounts[2]++
	for _, g := range warm.Gifts.NotReceived {
		if g.UserGiftUuid == "snapshot-test" {
			g.GiftCommon.EquipmentData[0]++
		}
	}
	if !reflect.DeepEqual(load(first), u) {
		t.Fatal("mutating a result changed a later read")
	}
	if got, err := s.loadStored(-1); !errors.Is(err, store.ErrNotFound) || !reflect.DeepEqual(got, store.UserState{}) || s.collections.Load() != cached {
		t.Fatal("missing user changed the cached save", err)
	}
	if other := load(second); other.UserId != second || other.Materials[1234] == 10 || other.DeckParts["test"] != nil {
		t.Fatal("read collections from another user")
	}
	changed := "UPDATE user_materials SET count=? WHERE user_id=? AND material_id=1234"
	load(first)
	exec(db, changed, 11, first)
	if load(first).Materials[1234] != 11 {
		t.Fatal("same-connection write did not invalidate the cache")
	}
	foreign, err := database.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer foreign.Close()
	// A writer may commit after the reader sampled its version. The read
	// transaction must still see data from that version, even on a cold miss.
	tx, err := db.BeginTx(context.Background(), &sql.TxOptions{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback()
	version, ok := readCollectionVersion(tx, first)
	if !ok {
		t.Fatal("could not identify the read transaction")
	}
	exec(foreign, changed, 12, first)
	held, err := readUserCollections(&saveRead{Tx: tx}, first)
	if err != nil || held.Materials[1234] != 11 {
		t.Fatalf("mixed read transaction: count=%d, error=%v", held.Materials[1234], err)
	}
	if err := tx.Commit(); err != nil {
		t.Fatal(err)
	}
	if load(first).Materials[1234] != 12 || s.collections.Load().version == version {
		t.Fatal("external commit reused stale data")
	}
	cached = s.collections.Load()
	exec(db, "CREATE INDEX snapshot_material_count ON user_materials(count)")
	if load(first).Materials[1234] != 12 || s.collections.Load() == cached {
		t.Fatal("local DDL did not invalidate the cache")
	}
	cached = s.collections.Load()
	db.SetMaxIdleConns(0)
	db.SetMaxIdleConns(1)
	if load(first).Materials[1234] != 12 || s.collections.Load().version.connection == cached.version.connection {
		t.Fatal("reopened connection reused a previous connection's version")
	}
	// A malformed row fails the load and is not cached, so the next read
	// queries SQLite again.
	cached = s.collections.Load()
	exec(db, changed, "malformed", first)
	if _, err := s.loadStored(first); err == nil {
		t.Fatal("loaded a save with a malformed row")
	}
	if s.collections.Load() != cached {
		t.Fatal("cached a failed row conversion")
	}
	exec(db, changed, 13, first)
	if load(first).Materials[1234] != 13 {
		t.Fatal("failed to read repaired data")
	}
}

func TestMemoirSettingWritesPreserveCollectionSnapshot(t *testing.T) {
	path := filepath.Join(t.TempDir(), "game.db")
	db, err := database.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	id, err := s.CreateUser("memoirs", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	update := func(fn func(*store.UserState)) store.UserState {
		t.Helper()
		user, err := s.UpdateUser(id, fn)
		if err != nil {
			t.Fatal(err)
		}
		return user
	}
	read := func() store.UserState {
		t.Helper()
		user, err := s.loadStored(id)
		if err != nil {
			t.Fatal(err)
		}
		return user
	}
	setting := func(key int32, value string) store.AutoSaleSettingState {
		return store.AutoSaleSettingState{PossessionAutoSaleItemType: key, PossessionAutoSaleItemValue: value}
	}
	update(func(u *store.UserState) { u.Materials[1234] = 10 })
	initial := read()
	base := s.collections.Load()
	wanted := map[int32]store.AutoSaleSettingState{1: setting(1, "20,40"), 2: setting(2, "1,3")}
	changed := update(func(u *store.UserState) { u.AutoSaleSettings = maps.Clone(wanted) })
	next := s.collections.Load()
	if next == base || !maps.Equal(base.user.AutoSaleSettings, initial.AutoSaleSettings) {
		t.Fatal("settings write did not publish a new immutable snapshot")
	}
	delete(changed.AutoSaleSettings, 1)
	if got := read(); s.collections.Load() != next || !maps.Equal(got.AutoSaleSettings, wanted) || got.Materials[1234] != 10 {
		t.Fatal("warm read lost the saved settings or another collection")
	}
	update(func(u *store.UserState) { u.AutoSaleSettings = maps.Clone(wanted) })
	if s.collections.Load() != next {
		t.Fatal("no-op confirmation replaced the snapshot")
	}
	update(func(u *store.UserState) { clear(u.AutoSaleSettings) })
	off := s.collections.Load()
	if off == next || len(read().AutoSaleSettings) != 0 || s.collections.Load() != off {
		t.Fatal("turning off auto-sale did not cache the deletion")
	}
	changed = update(func(u *store.UserState) {
		u.AutoSaleSettings = maps.Clone(wanted)
		u.Materials[1234]++
	})
	if s.collections.Load() == off || changed.Materials[1234] != 11 {
		t.Fatal("settings confirmation did not reload the mixed collection write")
	}
	if got := read(); !maps.Equal(got.AutoSaleSettings, wanted) || got.Materials[1234] != 11 {
		t.Fatal("mixed write lost a collection")
	}
	// A daily rollover can write missions, the login row, and the extension
	// document in the same transaction as this confirmation.
	prior := s.collections.Load()
	const mission int32 = 714013
	changed = update(func(u *store.UserState) {
		clear(u.AutoSaleSettings)
		u.Missions[mission] = store.UserMissionState{MissionId: 99, ProgressValue: 3}
		u.Login.TotalLoginCount++
		u.Ext.MissionsVersion++
	})
	daily := s.collections.Load()
	if daily == prior || reflect.ValueOf(daily.user.Materials).Pointer() != reflect.ValueOf(prior.user.Materials).Pointer() {
		t.Fatal("daily confirmation reloaded unrelated collections")
	}
	if _, ok := prior.user.Missions[mission]; ok || !maps.Equal(prior.user.AutoSaleSettings, wanted) {
		t.Fatal("daily confirmation changed the previous snapshot")
	}
	got := read()
	if changed.Missions[mission].MissionId != mission || changed.Missions[mission].ProgressValue != 3 ||
		got.Missions[mission] != changed.Missions[mission] || got.Login != changed.Login ||
		!got.Ext.Equal(changed.Ext) || len(got.AutoSaleSettings) != 0 {
		t.Fatal("daily confirmation did not return the stored mission, login and extension")
	}
	// An imported database can redirect the mission delete into a different
	// collection. The response must include the actual changes from its trigger.
	_, err = db.Exec(`CREATE TEMP TRIGGER redirect_daily BEFORE DELETE ON user_missions BEGIN
		UPDATE user_materials SET count=count+1 WHERE user_id=OLD.user_id AND material_id=1234;
		SELECT RAISE(IGNORE); END`)
	if err != nil {
		t.Fatal(err)
	}
	changed = update(func(u *store.UserState) {
		u.AutoSaleSettings = maps.Clone(wanted)
		delete(u.Missions, mission)
	})
	if changed.Missions[mission].ProgressValue != 3 || changed.Materials[1234] != 12 ||
		!maps.Equal(changed.AutoSaleSettings, wanted) {
		t.Fatal("redirected mission write returned stale collections")
	}
	if _, err = db.Exec("DROP TRIGGER redirect_daily"); err != nil {
		t.Fatal(err)
	}
	update(func(u *store.UserState) { u.Materials[1234]-- })
	// This trigger affects the expected number of rows, but changes a material
	// in place of the setting that the user requested.
	_, err = db.Exec(`CREATE TEMP TRIGGER redirect_setting BEFORE DELETE ON user_auto_sale_settings BEGIN
		UPDATE user_materials SET count=count+1 WHERE user_id=OLD.user_id AND material_id=1234;
		SELECT RAISE(IGNORE); END`)
	if err != nil {
		t.Fatal(err)
	}
	read()
	base = s.collections.Load()
	changed = update(func(u *store.UserState) { delete(u.AutoSaleSettings, 2) })
	if s.collections.Load() == base || !maps.Equal(changed.AutoSaleSettings, wanted) || changed.Materials[1234] != 12 {
		t.Fatal("settings confirmation did not use the committed trigger result")
	}
	if got := read(); !maps.Equal(got.AutoSaleSettings, wanted) || got.Materials[1234] != 12 {
		t.Fatal("did not reload the actual result of a trigger")
	}
	if _, err := db.Exec(`CREATE TRIGGER reject_setting BEFORE INSERT ON user_auto_sale_settings BEGIN
		SELECT RAISE(ABORT, 'reject setting'); END`); err != nil {
		t.Fatal(err)
	}
	read()
	base = s.collections.Load()
	_, err = s.UpdateUser(id, func(u *store.UserState) { u.AutoSaleSettings[3] = setting(3, "failed") })
	if err == nil || s.collections.Load() != base {
		t.Fatal("failed transaction published a snapshot", err)
	}
	reopened, err := database.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer reopened.Close()
	durable, err := New(reopened, time.Now).loadStored(id)
	if err != nil || !maps.Equal(durable.AutoSaleSettings, wanted) || durable.Materials[1234] != 12 {
		t.Fatal("reopened save differs from the committed transaction", err)
	}
}
