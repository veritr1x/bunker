package mobile

import (
	"encoding/json"
	"errors"
	"net/url"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

func TestPlanGemPurchasesReachesTargetFewestFirst(t *testing.T) {
	packs := []gemPack{{1, 10000}, {2, 1000}, {3, 100}}
	cases := []struct {
		need int32
		want int
	}{
		{0, 0},
		{-500, 0},
		{100, 1},
		{150, 2}, // two 100 packs: largest that fits is 100, then 100 again to finish
		{10000, 1},
		{11100, 3}, // 10000 + 1000 + 100
		{10050, 2}, // 10000, then the 100 pack to finish
	}
	for _, c := range cases {
		got := planGemPurchases(packs, c.need)
		if len(got) != c.want {
			t.Errorf("need %d: %d purchases %v, want %d", c.need, len(got), got, c.want)
		}
		var total int32
		for _, id := range got {
			for _, p := range packs {
				if p.shopItemID == id {
					total += p.gems
				}
			}
		}
		if c.need > 0 && total < c.need {
			t.Errorf("need %d: bought only %d gems", c.need, total)
		}
	}
}

// A quest's scenes are replayed in the game's order, whatever their ids.
func TestScenesOfAreInPlayOrder(t *testing.T) {
	p := &masterdata.StoryPath{
		SceneQuest: map[int32]int32{30: 7, 10: 7, 20: 7, 99: 8},
		SceneOrder: map[int32]int32{30: 1, 10: 2, 20: 3, 99: 1},
	}
	if got := scenesOf(p, 7); !reflect.DeepEqual(got, []int32{30, 10, 20}) {
		t.Fatalf("scenes %v", got)
	}
	if got := scenesOf(p, 5); len(got) != 0 {
		t.Fatalf("a quest without scenes: %v", got)
	}
}

// Levelling takes what the server uses and leaves its surplus; a refusal (not
// enough gold) halves the request until one passes, and when even the
// smallest is refused the gold is gone.
func TestEnhanceWithHalvesUntilTheGoldSuffices(t *testing.T) {
	no := status.Error(codes.FailedPrecondition, "client message 900000")
	owned := map[int32]int32{1: 40, 2: 0, 3: 7}
	var asked []int32
	tight, err := enhanceWith(owned, func(ask map[int32]int32) (map[int32]int32, error) {
		if _, zero := ask[2]; zero {
			t.Fatal("a material the player has none of was sent")
		}
		asked = append(asked, ask[1])
		if ask[1] > 10 {
			return nil, no
		}
		return map[int32]int32{1: 4}, nil // 6 of material 1 used, all of material 3
	})
	if err != nil || !tight || !reflect.DeepEqual(asked, []int32{40, 20, 10}) {
		t.Fatalf("tight %v, err %v, asked %v", tight, err, asked)
	}
	if owned[1] != 34 || owned[3] != 6 { // 3 was halved to 3, then 1: 7 -> 3 -> 1 sent, 1 used
		t.Fatalf("owned after: %v", owned)
	}
	if tight, err := enhanceWith(map[int32]int32{1: 5}, func(map[int32]int32) (map[int32]int32, error) { return nil, no }); !errors.Is(err, errNoGold) || !tight {
		t.Fatalf("no gold at all: tight %v, err %v", tight, err)
	}
	broken := errors.New("connection lost")
	if _, err := enhanceWith(map[int32]int32{1: 5}, func(map[int32]int32) (map[int32]int32, error) { return nil, broken }); !errors.Is(err, broken) {
		t.Fatalf("a failed call: %v", err)
	}
	if tight, err := enhanceWith(map[int32]int32{1: 0}, func(map[int32]int32) (map[int32]int32, error) { t.Fatal("called with nothing"); return nil, nil }); tight || err != nil {
		t.Fatal("no materials should do nothing")
	}
}

// The copy becomes this device's own save: with a save here, its player's ID
// is kept and the old saves are the backup; on a device that never played
// here, the copy's own ID (the one the game signed in with) stays.
func TestAdoptCopyMakesItThisDevicesSave(t *testing.T) {
	Stop()
	root := t.TempDir()
	saves, made := filepath.Join(root, "saves"), filepath.Join(root, "made")
	newSaves(t, saves, "this-device", 1)
	newSaves(t, made, "the-games-id", 2)
	if got := AdoptCopy(saves); !strings.Contains(got, "copy your save") {
		t.Fatalf("without a copy: %s", got)
	}
	os.MkdirAll(filepath.Join(saves, MirrorDir), 0o755)
	if e := copyFile(filepath.Join(made, "game.db"), filepath.Join(saves, MirrorDir, "game.db")); e != nil {
		t.Fatal(e)
	}
	if got := AdoptCopy(saves); got != `{"ok":true}` {
		t.Fatal(got)
	}
	if got := player(t, saves); got != "this-device/2" {
		t.Fatalf("player %q", got)
	}
	if got := player(t, saves+".before-import"); got != "this-device/1" {
		t.Fatalf("the save before was not kept: %q", got)
	}

	fresh := filepath.Join(root, "fresh") // never played here: only the copy
	os.MkdirAll(filepath.Join(fresh, MirrorDir), 0o755)
	copyFile(filepath.Join(made, "game.db"), filepath.Join(fresh, MirrorDir, "game.db"))
	if got := AdoptCopy(fresh); got != `{"ok":true}` {
		t.Fatal(got)
	}
	if got := player(t, fresh); got != "the-games-id/2" {
		t.Fatalf("player %q", got)
	}
}

// The launcher's home shows the player of the save copy, but only on the
// server the copy came from.
func TestHomeShowsTheCopyOfItsOwnServer(t *testing.T) {
	Stop()
	root := t.TempDir()
	made, saves := filepath.Join(root, "made"), filepath.Join(root, "saves")
	newSaves(t, made, "the-games-id", 2)
	dir := filepath.Join(saves, MirrorDir)
	os.MkdirAll(dir, 0o755)
	if e := copyFile(filepath.Join(made, "game.db"), filepath.Join(dir, "game.db")); e != nil {
		t.Fatal(e)
	}
	f := &forwarder{host: "play.example", address: "127.0.0.9"}
	f.kind.Store(serverLunarTear)
	before := titleSaves.Load()
	lifecycle.Lock()
	forwarding = f
	lifecycle.Unlock()
	titleSaves.Store(&saves)
	defer func() {
		lifecycle.Lock()
		forwarding = nil
		lifecycle.Unlock()
		titleSaves.Store(before)
	}()
	if lunarTearPlayer() != nil {
		t.Fatal("a copy that names no server is shown")
	}
	os.WriteFile(filepath.Join(dir, mirrorHost), []byte("other.example"), 0o644)
	if lunarTearPlayer() != nil {
		t.Fatal("another server's copy is shown")
	}
	os.WriteFile(filepath.Join(dir, mirrorHost), []byte("play.example"), 0o644)
	if lunarTearPlayer() == nil {
		t.Fatal("this server's copy is not shown")
	}
	if page := LauncherHome("", "", ""); !strings.Contains(page, "<html") {
		t.Fatalf("no home page: %.200s", page)
	}
	f.kind.Store(serverBunker)
	if lunarTearPlayer() != nil {
		t.Fatal("the copy is shown on Bunker's own server")
	}
}

// A look at the save lists what is there, with the device's names where it
// has them, and the missions whose rewards wait come first.
func TestLookAtTheSave(t *testing.T) {
	tools := t.TempDir()
	os.MkdirAll(filepath.Join(tools, "names"), 0o755)
	os.WriteFile(filepath.Join(tools, "names", "weapons.json"), []byte(`{"records":[{"id":7,"name":"Old Sword"}]}`), 0o644)
	before := deviceTools.Load()
	deviceTools.Store(tools)
	defer func() {
		if before != nil {
			deviceTools.Store(before)
		}
	}()
	user := &store.UserState{
		Weapons:         map[string]store.WeaponState{"a": {UserWeaponUuid: "a", WeaponId: 7, Level: 3}, "b": {UserWeaponUuid: "b", WeaponId: 9, Level: 40}},
		ConsumableItems: map[int32]int32{1: 250, 5: 0},
		Materials:       map[int32]int32{100001: 4},
		Missions: map[int32]store.UserMissionState{
			1: {MissionId: 1, MissionProgressStatusType: 9}, 2: {MissionId: 2, MissionProgressStatusType: 2, ProgressValue: 5}, 3: {MissionId: 3, MissionProgressStatusType: 1},
		},
	}
	if got := finished(user); len(got) != 1 || got[0] != 2 {
		t.Fatalf("finished missions: %v", got)
	}
	rows := func(what string) string {
		l, e := lookAt(user, what)
		if e != nil {
			t.Fatal(e)
		}
		b, _ := json.Marshal(l.Rows)
		return string(b)
	}
	if got := rows("weapons"); got != `[["Weapon 9","40","0"],["Old Sword","3","0"]]` {
		t.Fatalf("weapons: %s", got)
	}
	if got := rows("items"); got != `[["Item 1","Item","250"],["Material 100001","Material","4"]]` {
		t.Fatalf("items: %s", got)
	}
	if got := rows("missions"); got != `[["Mission 2","Reward waiting","5"],["Mission 3","In progress","0"],["Mission 1","Done","0"]]` {
		t.Fatalf("missions: %s", got)
	}
	// A computer's player keeps the names beside the folder its settings are in.
	data := t.TempDir()
	os.MkdirAll(filepath.Join(data, "pods", "names"), 0o755)
	os.WriteFile(filepath.Join(data, "pods", "names", "weapons.json"), []byte(`{"records":[{"id":9,"name":"New Sword"}]}`), 0o644)
	deviceTools.Store(filepath.Join(data, "remote", "pods"))
	if got := rows("weapons"); got != `[["New Sword","40","0"],["Weapon 7","3","0"]]` {
		t.Fatalf("a computer's names: %s", got)
	}
	if got := rows("costumes"); got != `[]` {
		t.Fatalf("costumes: %s", got)
	}
	if _, e := lookAt(user, "everything"); e == nil {
		t.Fatal("an unknown look is answered")
	}
}

// A phone's Display settings are changed in its own file; the lines these
// pages do not know stay as they are, and a computer's player has no such page.
func TestDeviceSettingsKeepTheRestOfTheFile(t *testing.T) {
	tools := t.TempDir()
	before, phone := deviceTools.Load(), devicePhone
	deviceTools.Store(tools)
	defer func() {
		devicePhone = phone
		if before != nil {
			deviceTools.Store(before)
		}
	}()
	devicePhone = false
	if got := DeviceSettings("display"); !strings.Contains(got, "in its launcher") {
		t.Fatalf("a computer's player: %s", got)
	}
	devicePhone = true
	conf := filepath.Join(tools, "display.conf")
	os.WriteFile(conf, []byte("fps=60\nresolution=7000\nupscale=fsr\nframe_stats=top_left\nhdr_peak=900\n"), 0o644)
	if got := DeviceSettings("display"); !strings.Contains(got, `"key":"fps","label":"Frame rate","value":"60"`) || !strings.Contains(got, `"key":"resolution","label":"Resolution","value":"default"`) {
		t.Fatalf("read: %s", got)
	}
	if got := SetDevice("display", url.Values{"fps": {"1"}}); !strings.Contains(got, "no such choice") {
		t.Fatalf("an unknown choice: %s", got)
	}
	if got := SetDevice("display", url.Values{"fps": {"120"}, "bloom": {"off"}, "frame_stats": {"off"}}); !strings.Contains(got, `"ok":true`) {
		t.Fatalf("write: %s", got)
	}
	got, _ := os.ReadFile(conf)
	want := "fps=120\nresolution=default\nscreen=full\ntextures=full\nidle=off\nheat=off\nshadows=on\nreflections=on\nbloom=off\nupscale=fsr\nhdr_peak=900\n"
	if string(got) != want {
		t.Fatalf("display.conf:\n%s", got)
	}
	if got := SetDevice("controller", url.Values{"dead_zone": {"large"}}); !strings.Contains(got, `"value":"large"`) {
		t.Fatalf("controller: %s", got)
	}
	if got := DeviceSettings("language"); !strings.Contains(got, `"error"`) {
		t.Fatalf("an unknown file: %s", got)
	}
}
