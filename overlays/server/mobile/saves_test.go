package mobile

import (
	"archive/zip"
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/migrations"
)

const testKey = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"

// newSaves writes a saves folder with one player, as the server would. The
// uuid is the game's ID on that device; marker tells the players apart.
func newSaves(t *testing.T, dir, uuid string, marker int) {
	t.Helper()
	os.MkdirAll(dir, 0700)
	db, e := database.Open(filepath.Join(dir, "game.db"))
	if e != nil {
		t.Fatal(e)
	}
	if e = migrations.Up(context.Background(), db); e != nil {
		t.Fatal(e)
	}
	if _, e = db.Exec("INSERT INTO users (user_id, uuid, player_id) VALUES (1, ?, ?)", uuid, marker); e != nil {
		t.Fatal(e)
	}
	database.Checkpoint(db)
	db.Close()
	auth, e := database.Open(filepath.Join(dir, "auth.db"))
	if e != nil {
		t.Fatal(e)
	}
	auth.Exec("CREATE TABLE accounts (name TEXT)")
	database.Checkpoint(auth)
	auth.Close()
	for _, suffix := range []string{"-wal", "-shm"} {
		os.Remove(filepath.Join(dir, "game.db"+suffix))
		os.Remove(filepath.Join(dir, "auth.db"+suffix))
	}
	os.WriteFile(filepath.Join(dir, "auth.key"), []byte(testKey), 0600)
}

// zipSaves packs files from dir under a folder, like the iOS export does.
func zipSaves(t *testing.T, dir, target string, names ...string) {
	t.Helper()
	f, _ := os.Create(target)
	w := zip.NewWriter(f)
	for _, name := range names {
		data, e := os.ReadFile(filepath.Join(dir, name))
		if e != nil {
			t.Fatal(e)
		}
		part, _ := w.Create("lunar-tear-saves-20261003/" + name)
		part.Write(data)
	}
	part, _ := w.Create("lunar-tear-saves-20261003/README.txt")
	part.Write([]byte("readme"))
	w.Close()
	f.Close()
}

// player returns the save's only player as "uuid/marker".
func player(t *testing.T, dir string) string {
	t.Helper()
	db, e := database.Open(filepath.Join(dir, "game.db"))
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	var uuid string
	var marker int
	if e = db.QueryRow("SELECT uuid, player_id FROM users").Scan(&uuid, &marker); e != nil {
		t.Fatal(e)
	}
	return fmt.Sprintf("%s/%d", uuid, marker)
}

func TestImportSavesFromExport(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves, backup := filepath.Join(root, "saves"), filepath.Join(root, "backup")
	newSaves(t, saves, "this-device", 1)
	os.WriteFile(filepath.Join(saves, "game.db-wal"), []byte("stale"), 0600)
	newSaves(t, backup, "other-device", 2)
	archive := filepath.Join(root, "backup.zip")
	zipSaves(t, backup, archive, "game.db", "auth.db", "auth.key")
	if e := ImportSaves(saves, archive); e != "" {
		t.Fatal(e)
	}
	// The imported player now answers to this device's game ID.
	if got := player(t, saves); got != "this-device/2" {
		t.Fatalf("player %q", got)
	}
	if got := player(t, saves+".before-import"); got != "this-device/1" {
		t.Fatalf("previous save %q", got)
	}
	if _, e := os.Stat(saves + ".importing"); !os.IsNotExist(e) {
		t.Fatal("staging folder left behind")
	}
}

func TestImportBareGameKeepsSignIn(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves, backup := filepath.Join(root, "saves"), filepath.Join(root, "backup")
	newSaves(t, saves, "this-device", 1)
	newSaves(t, backup, "this-device", 2) // A backup from this same install.
	os.WriteFile(filepath.Join(saves, "auth.key"), []byte(strings.Repeat("ab", 32)), 0600)
	if e := ImportSaves(saves, filepath.Join(backup, "game.db")); e != "" {
		t.Fatal(e)
	}
	if got := player(t, saves); got != "this-device/2" {
		t.Fatalf("player %q", got)
	}
	if key, _ := os.ReadFile(filepath.Join(saves, "auth.key")); string(key) != strings.Repeat("ab", 32) {
		t.Fatal("sign-in key was not kept")
	}
}

func TestImportKeepsLocalContentAndSettings(t *testing.T) {
	for _, format := range []string{"game.db", "backup.zip"} {
		t.Run(format, func(t *testing.T) {
			Stop()
			root := t.TempDir()
			saves, backup := filepath.Join(root, "saves"), filepath.Join(root, "backup")
			newSaves(t, saves, "here", 1)
			newSaves(t, backup, "there", 2)
			files := map[string]string{
				"calendar.json":  `{"loop":1,"loopStart":1796781600000,"jumpMillis":604800000,"speed":3.5,"speedSince":1796803200000,"originalDates":true,"next":"calendar-next.bin","nextLoop":2}`,
				"day-start.json": `{"pressedRealMillis":1797238301783}`, "client-days.reset": "",
				"mods.json": "{}", "voice_language.asked": "yes",
				"platforms/ios/controller.conf": "ios", "platforms/windows/display.conf": "windows",
			}
			if format == "backup.zip" {
				delete(files, "calendar.json")
				files["content.json"] = `{"summons":{"mode":"choose","open":[12,45]}}`
				files["summon-list.json"] = `{"summons":[],"homes":[12,45],"paid":[]}`
			}
			for name, value := range files {
				p := filepath.Join(saves, name)
				if err := os.MkdirAll(filepath.Dir(p), 0700); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(p, []byte(value), 0600); err != nil {
					t.Fatal(err)
				}
			}
			source := filepath.Join(backup, format)
			if format == "backup.zip" {
				for _, name := range []string{"calendar.json", "content.json", "mods.json"} {
					if err := os.WriteFile(filepath.Join(backup, name), []byte("foreign"), 0600); err != nil {
						t.Fatal(err)
					}
				}
				zipSaves(t, backup, source, "game.db", "auth.db", "auth.key", "calendar.json", "content.json", "mods.json")
			}
			if problem := ImportSaves(saves, source); problem != "" {
				t.Fatal(problem)
			}
			if got := player(t, saves); got != "here/2" {
				t.Fatalf("wrong player %q", got)
			}
			for name, want := range files {
				for _, dir := range []string{saves, saves + ".before-import"} {
					if got, err := os.ReadFile(filepath.Join(dir, name)); err != nil || string(got) != want {
						t.Errorf("%s/%s = %q, %v, want local settings", dir, name, got, err)
					}
				}
			}
			if format == "backup.zip" {
				if _, err := os.Stat(filepath.Join(saves, "calendar.json")); !os.IsNotExist(err) {
					t.Error("import enabled the backup's calendar")
				}
			}
		})
	}
}

func TestImportStopsIfLocalCalendarCannotBePreserved(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves, backup := filepath.Join(root, "saves"), filepath.Join(root, "backup")
	newSaves(t, saves, "here", 1)
	newSaves(t, backup, "there", 2)
	if err := os.Mkdir(filepath.Join(saves, "calendar.json"), 0700); err != nil {
		t.Fatal(err)
	}
	if problem := ImportSaves(saves, filepath.Join(backup, "game.db")); !strings.Contains(problem, "calendar.json") {
		t.Fatalf("expected a calendar error, got %q", problem)
	}
	if got := player(t, saves); got != "here/1" {
		t.Fatalf("failed import replaced the local save with %s", got)
	}
}

func TestImportSavesRejectsBadBackups(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves, good := filepath.Join(root, "saves"), filepath.Join(root, "good")
	newSaves(t, saves, "this-device", 1)
	newSaves(t, good, "other-device", 2)
	empty := filepath.Join(root, "empty")
	os.MkdirAll(empty, 0700)
	db, _ := database.Open(filepath.Join(empty, "game.db"))
	migrations.Up(context.Background(), db)
	database.Checkpoint(db)
	db.Close()
	os.WriteFile(filepath.Join(root, "notes.txt"), []byte("not a save"), 0600)
	os.WriteFile(filepath.Join(root, "broken.db"), []byte("SQLite format 3\x00broken"), 0600)
	zipSaves(t, good, filepath.Join(root, "no-game.zip"), "auth.db", "auth.key")
	zipSaves(t, good, filepath.Join(root, "half-auth.zip"), "game.db", "auth.db")
	zipSaves(t, empty, filepath.Join(root, "no-player.zip"), "game.db")
	os.WriteFile(filepath.Join(good, "auth.key"), []byte("short"), 0600)
	zipSaves(t, good, filepath.Join(root, "bad-key.zip"), "game.db", "auth.db", "auth.key")
	for name, want := range map[string]string{
		"notes.txt": "Choose a save backup", "broken.db": "cannot be", "no-game.zip": "no game.db",
		"half-auth.zip": "together", "no-player.zip": "no player", "bad-key.zip": "auth.key",
	} {
		e := ImportSaves(saves, filepath.Join(root, name))
		if !strings.Contains(e, want) {
			t.Errorf("%s: got %q, want %q", name, e, want)
		}
		if got := player(t, saves); got != "this-device/1" {
			t.Fatalf("%s replaced the save", name)
		}
	}
	if _, e := os.Stat(saves + ".importing"); !os.IsNotExist(e) {
		t.Fatal("staging folder left behind")
	}
}

func TestImportSavesNeedsThisDevicesPlayer(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves, backup := filepath.Join(root, "saves"), filepath.Join(root, "backup")
	os.MkdirAll(saves, 0700)
	newSaves(t, backup, "other-device", 2)
	e := ImportSaves(saves, filepath.Join(backup, "game.db"))
	if !strings.Contains(e, "Open the game once") {
		t.Fatalf("got %q", e)
	}
	if entries, _ := os.ReadDir(saves); len(entries) != 0 {
		t.Fatal("saves changed")
	}
}

// zipDump writes a dump of an official account's user tables: one file a table.
func zipDump(t *testing.T, target string, tables map[string]string) {
	t.Helper()
	f, _ := os.Create(target)
	w := zip.NewWriter(f)
	for table, rows := range tables {
		part, _ := w.Create("userdata/Entity" + table + "Table.json")
		part.Write([]byte(rows))
	}
	w.Close()
	f.Close()
}

// A dump of an official account imports like a backup: its player becomes
// this device's, with what it owned, and the sign-in files stay.
func TestImportSavesFromOfficialDump(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves := filepath.Join(root, "saves")
	newSaves(t, saves, "this-device", 7)
	dump := filepath.Join(root, "userdata.zip")
	zipDump(t, dump, map[string]string{
		"IUser":        `[{"UserId": 1740000000000000001, "PlayerId": 326000000001, "OsType": 2, "PlatformType": 2, "RegisterDatetime": 1627525248000, "GameStartDatetime": 1627525339000}]`,
		"IUserProfile": `[{"UserId": 1740000000000000001, "Name": "Mama"}]`,
		"IUserCostume": `[{"UserId": 1740000000000000001, "UserCostumeUuid": "costume-a", "CostumeId": 10100, "Level": 100}]`,
		"IUserQuest":   `[{"UserId": 1740000000000000001, "QuestId": 11, "QuestStateType": 2, "ClearCount": 3}]`,
	})
	if e := ImportSaves(saves, dump); e != "" {
		t.Fatal(e)
	}
	if got := player(t, saves); got != "this-device/1" {
		t.Fatalf("player %q", got)
	}
	if got := player(t, saves+".before-import"); got != "this-device/7" {
		t.Fatalf("previous save %q", got)
	}
	if key, _ := os.ReadFile(filepath.Join(saves, "auth.key")); string(key) != testKey {
		t.Fatal("sign-in key was not kept")
	}
	db, e := database.Open(filepath.Join(saves, "game.db"))
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	var name string
	var level, paid int
	if e = db.QueryRow(`SELECT p.name, c.level, q.is_reward_granted FROM user_profile p
		JOIN user_costumes c ON c.user_id = p.user_id JOIN user_quests q ON q.user_id = p.user_id`).Scan(&name, &level, &paid); e != nil {
		t.Fatal(e)
	}
	if name != "Mama" || level != 100 || paid != 1 {
		t.Fatalf("imported %q, costume level %d, first clear paid %d", name, level, paid)
	}
}

// A dump that cannot be read leaves the save as it was and says why.
func TestImportSavesRejectsBadDump(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves := filepath.Join(root, "saves")
	newSaves(t, saves, "this-device", 7)
	for name, tables := range map[string]map[string]string{
		"no player":  {"IUserProfile": `[{"Name": "Mama"}]`},
		"not tables": {"IUser": `[{"UserId": 1}]`, "IUserQuest": `{"QuestId": 11}`},
	} {
		dump := filepath.Join(root, "userdata.zip")
		zipDump(t, dump, tables)
		if e := ImportSaves(saves, dump); !strings.Contains(e, "This dump cannot be read") {
			t.Fatalf("%s: %q", name, e)
		}
		if got := player(t, saves); got != "this-device/7" {
			t.Fatalf("%s: player %q", name, got)
		}
		if _, e := os.Stat(saves + ".importing"); !os.IsNotExist(e) {
			t.Fatalf("%s: staging folder left behind", name)
		}
	}
}
