package sqlite

import (
	"context"
	"database/sql"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func openLoadTestStore(t *testing.T) (*sql.DB, *SQLiteStore, int64) {
	t.Helper()
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	uid, err := s.CreateUser("load-test", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	return db, s, uid
}

func countRows(t *testing.T, db *sql.DB, table string, uid int64) int {
	t.Helper()
	var n int
	if err := db.QueryRow(`SELECT count(*) FROM "`+table+`" WHERE user_id = ?`, uid).Scan(&n); err != nil {
		t.Fatal(err)
	}
	return n
}

// A row that cannot be read fails the load, and an update then writes
// nothing: before, the partial save went back and the gifts (rewritten
// whole) could be erased.
func TestLoadUserFailsOnCorruptRow(t *testing.T) {
	cases := []struct{ name, corrupt, repair string }{
		{"map table", `INSERT INTO user_materials (user_id, material_id, count) VALUES (?, 999001, 'bad')`,
			`DELETE FROM user_materials WHERE user_id = ? AND material_id = 999001`},
		{"one-row table", `UPDATE user_gem SET paid_gem = 'bad' WHERE user_id = ?`,
			`UPDATE user_gem SET paid_gem = 0 WHERE user_id = ?`},
		{"bunker extension", `UPDATE user_bunker_ext SET data = '{"friends":' WHERE user_id = ?`,
			`UPDATE user_bunker_ext SET data = '{}' WHERE user_id = ?`},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			db, s, uid := openLoadTestStore(t)
			if _, err := s.UpdateUser(uid, func(u *store.UserState) {
				for i := 0; i < 3; i++ {
					u.Gifts.NotReceived = append(u.Gifts.NotReceived, store.NotReceivedGiftState{
						GiftCommon:   store.GiftCommonState{PossessionType: 1, PossessionId: 1, Count: 1, GrantDatetime: 1},
						UserGiftUuid: "gift-" + strconv.Itoa(i),
					})
				}
			}); err != nil {
				t.Fatal(err)
			}
			if _, err := s.LoadUser(uid); err != nil { // warm the collection cache
				t.Fatal(err)
			}
			if _, err := db.Exec(c.corrupt, uid); err != nil {
				t.Fatal(err)
			}
			if _, err := s.LoadUser(uid); err == nil {
				t.Fatal("LoadUser succeeded on a corrupt save")
			}
			if _, err := s.UpdateUser(uid, func(u *store.UserState) { u.Gem.FreeGem += 5 }); err == nil {
				t.Fatal("UpdateUser succeeded on a corrupt save")
			}
			if n := countRows(t, db, "user_gifts", uid); n != 3 {
				t.Fatalf("%d gifts left, want 3", n)
			}
			if _, err := db.Exec(c.repair, uid); err != nil {
				t.Fatal(err)
			}
			u, err := s.LoadUser(uid)
			if err != nil {
				t.Fatal(err)
			}
			if len(u.Gifts.NotReceived) != 3 {
				t.Fatalf("%d gifts loaded after repair, want 3", len(u.Gifts.NotReceived))
			}
		})
	}
}

// Older databases and new players may lack a one-row table's row: the
// load keeps that part's defaults.
func TestLoadUserMissingOneRowTables(t *testing.T) {
	db, s, uid := openLoadTestStore(t)
	for _, table := range []string{"user_status", "user_battle", "user_quest_auto_orbit",
		"user_big_hunt_state", "user_gacha", "user_bunker_ext"} {
		if _, err := db.Exec(`DELETE FROM "`+table+`" WHERE user_id = ?`, uid); err != nil {
			t.Fatal(err)
		}
	}
	u, err := s.LoadUser(uid)
	if err != nil {
		t.Fatal(err)
	}
	if u.Status.Level != 0 || u.Battle.IsActive {
		t.Fatalf("missing rows did not load as defaults: %+v", u.Status)
	}
	if _, err := s.UpdateUser(uid, func(u *store.UserState) { u.Gem.FreeGem++ }); err != nil {
		t.Fatal(err)
	}
}

func TestSessionKeysRandom(t *testing.T) {
	_, s, uid := openLoadTestStore(t)
	a, err := s.CreateSession("load-test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	b, err := s.CreateSession("load-test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	if a.SessionKey == b.SessionKey {
		t.Fatal("two sessions got the same key")
	}
	for _, k := range []string{a.SessionKey, b.SessionKey} {
		if strings.Contains(k, strconv.FormatInt(uid, 10)) || strings.HasPrefix(k, "session_") {
			t.Fatalf("session key %q is built from the user", k)
		}
		if id, err := s.ResolveUserId(k); err != nil || id != uid {
			t.Fatalf("key %q resolves to %d, %v", k, id, err)
		}
	}
}

// Replacing a player clears every table that references users, including
// those the hand-kept list missed.
func TestImportUserOverExistingUser(t *testing.T) {
	db, s, uid := openLoadTestStore(t)
	if _, err := s.CreateSession("load-test", time.Hour); err != nil {
		t.Fatal(err)
	}
	u, err := s.UpdateUser(uid, func(u *store.UserState) {
		k := store.DeckKey{DeckType: model.DeckType(1), UserDeckNumber: 1}
		u.TripleDecks[k] = store.TripleDeckState{DeckType: k.DeckType, UserDeckNumber: 1, Name: "t", DeckNumber01: 1}
		u.CostumeLotteryEffects[store.CostumeLotteryEffectKey{UserCostumeUuid: "c", SlotNumber: 1}] =
			store.CostumeLotteryEffectState{UserCostumeUuid: "c", SlotNumber: 1, OddsNumber: 2}
		u.CostumeLotteryEffectPending["c"] = store.CostumeLotteryEffectPendingState{UserCostumeUuid: "c", SlotNumber: 1, OddsNumber: 3}
		u.BigHuntBattleDetail.CostumeBattleInfo = []store.BigHuntCostumeBattleInfo{{WaveIndex: 1, CostumeId: 2, TotalDamage: 3}}
	})
	if err != nil {
		t.Fatal(err)
	}
	tables := []string{"user_triple_decks", "user_costume_lottery_effects",
		"user_costume_lottery_effect_pending", "user_big_hunt_costume_battle_infos"}
	for _, table := range tables {
		if countRows(t, db, table, uid) == 0 {
			t.Fatalf("setup wrote no %s rows", table)
		}
	}
	if err := s.ImportUser(&u); err != nil {
		t.Fatal(err)
	}
	for _, table := range tables {
		if n := countRows(t, db, table, uid); n != 1 {
			t.Fatalf("%s has %d rows after import, want 1", table, n)
		}
	}
	if n := countRows(t, db, "sessions", uid); n != 0 {
		t.Fatalf("%d sessions survived the import", n)
	}
	got, err := s.LoadUser(uid)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.TripleDecks) != 1 || len(got.CostumeLotteryEffectPending) != 1 {
		t.Fatal("imported rows not loaded back")
	}

	// Every user table is one the import clears.
	tx, err := db.Begin()
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback()
	refs, err := userReferences(tx)
	if err != nil {
		t.Fatal(err)
	}
	cleared := map[string]bool{}
	for _, r := range refs {
		cleared[r.table] = true
	}
	rows, err := tx.Query(`SELECT m.name FROM sqlite_master m, pragma_table_info(m.name) c
		WHERE m.type = 'table' AND m.name <> 'users' AND c.name = 'user_id'`)
	if err != nil {
		t.Fatal(err)
	}
	defer rows.Close()
	for rows.Next() {
		var name string
		if err := rows.Scan(&name); err != nil {
			t.Fatal(err)
		}
		if !cleared[name] {
			t.Errorf("%s has a user_id column but no foreign key to users, so ImportUser leaves its rows", name)
		}
	}
}

// _txlock=immediate applies to write transactions only: a read-only one
// still begins while another connection holds the write lock.
func TestReadOnlyTxBesideWriter(t *testing.T) {
	db, s, uid := openLoadTestStore(t)
	writer, err := db.Begin()
	if err != nil {
		t.Fatal(err)
	}
	defer writer.Rollback()
	done := make(chan error, 1)
	go func() {
		_, err := s.LoadUser(uid)
		done <- err
	}()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("read-only load waited for the writer")
	}
}
