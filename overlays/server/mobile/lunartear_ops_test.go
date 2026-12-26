package mobile

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	"lunar-tear/server/internal/masterdata"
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
