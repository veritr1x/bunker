package mobile

import (
	"os"
	"path/filepath"
	"testing"

	"lunar-tear/server/internal/database"
)

func TestAddPlayersFirstImport(t *testing.T) {
	root := t.TempDir()
	live, src := filepath.Join(root, "empty"), filepath.Join(root, "source")
	newSaves(t, src, "first", 1)
	if err := AddPlayers(live, filepath.Join(src, "game.db")); err == "" {
		t.Fatal("first import must not adopt a different device's identity")
	}
	if _, err := os.Stat(filepath.Join(live, "game.db")); !os.IsNotExist(err) {
		t.Fatal("created a save without a local player", err)
	}
}

func TestAddPlayers(t *testing.T) {
	for _, format := range []string{"db", "zip", "previous"} {
		t.Run(format, func(t *testing.T) {
			root := t.TempDir()
			live := filepath.Join(root, "saves")
			old := live + ".before-import"
			newSaves(t, live, "phone", 1)
			newSaves(t, old, "phone", 1)
			for _, dir := range []string{live, old} {
				db, err := database.Open(filepath.Join(dir, "game.db"))
				if err != nil {
					t.Fatal(err)
				}
				if _, err = db.Exec("INSERT INTO sessions VALUES ('key',1,'phone','2030-01-01T00:00:00Z'); INSERT INTO user_gem VALUES(1,0,100)"); err != nil {
					t.Fatal(err)
				}
				if dir == old {
					if _, err = db.Exec("UPDATE user_gem SET free_gem=250; INSERT INTO users(user_id,uuid,player_id) VALUES(2,'second',2),(3,'third',3),(4,'fourth',4),(5,'fifth',5); INSERT INTO friendships VALUES(1,5,1); INSERT INTO user_gem VALUES(5,1,555)"); err != nil {
						t.Fatal(err)
					}
				}
				database.Checkpoint(db)
				db.Close()
			}
			src := filepath.Join(old, "game.db")
			if format == "zip" {
				src = filepath.Join(root, "save.zip")
				zipSaves(t, old, src, "game.db", "auth.key", "auth.db")
			}
			if format == "db" {
				src = filepath.Join(root, "other.db")
				if err := copyFile(filepath.Join(old, "game.db"), src); err != nil {
					t.Fatal(err)
				}
			}
			if err := AddPlayers(live, src); err != "" {
				t.Fatal(err)
			}
			db, err := database.Open(filepath.Join(live, "game.db"))
			if err != nil {
				t.Fatal(err)
			}
			defer db.Close()
			for query, want := range map[string]int{
				"SELECT count(*) FROM users":                             6,
				"SELECT count(distinct player_id) FROM users":            6,
				"SELECT count(*) FROM sessions":                          1,
				"SELECT user_id FROM users WHERE uuid='phone'":           1,
				"SELECT free_gem FROM user_gem WHERE user_id=1":          100,
				"SELECT free_gem FROM user_gem WHERE user_id=2":          250,
				"SELECT free_gem FROM user_gem WHERE user_id=6":          555,
				"SELECT friend_user_id FROM friendships WHERE user_id=2": 6,
				"SELECT count(*) FROM pragma_foreign_key_check":          0,
			} {
				var got int
				if err := db.QueryRow(query).Scan(&got); err != nil || got != want {
					t.Errorf("%s = %d, want %d (%v)", query, got, want, err)
				}
			}
			for _, dir := range []string{old, live + ".before-add"} {
				if _, err := os.Stat(filepath.Join(dir, "game.db")); err != nil {
					t.Fatal(err)
				}
			}
		})
	}
}

func TestAddPlayersRepeatImport(t *testing.T) {
	root := t.TempDir()
	live := filepath.Join(root, "saves")
	newSaves(t, live, "phone", 7)
	dump := filepath.Join(root, "userdata.zip")
	zipDump(t, dump, map[string]string{
		"IUser":        `[{"UserId":1740000000000000001,"PlayerId":326000000001,"OsType":2,"PlatformType":2,"RegisterDatetime":1627525248000,"GameStartDatetime":1627525339000}]`,
		"IUserProfile": `[{"UserId":1740000000000000001,"Name":"Mama"}]`,
	})
	for i := 0; i < 2; i++ {
		if err := AddPlayers(live, dump); err != "" {
			t.Fatal(err)
		}
	}
	db, err := database.Open(filepath.Join(live, "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	var players, original, imported int
	err = db.QueryRow(`SELECT count(*), count(*) FILTER (WHERE u.uuid='phone' AND u.player_id=7),
 count(DISTINCT u.uuid) FILTER (WHERE p.name='Mama')
 FROM users u LEFT JOIN user_profile p USING (user_id)`).Scan(&players, &original, &imported)
	if err != nil || players != 3 || original != 1 || imported != 2 {
		t.Fatalf("got %d players, %d original, %d imported (%v)", players, original, imported, err)
	}
}

func TestAddPlayersInvalidBackup(t *testing.T) {
	root := t.TempDir()
	live := filepath.Join(root, "saves")
	newSaves(t, live, "phone", 1)
	src := filepath.Join(root, "bad.zip")
	os.WriteFile(src, []byte("junk"), 0600)
	if AddPlayers(live, src) == "" || player(t, live) != "phone/1" {
		t.Fatal("bad backup changed local player")
	}
}
