package service

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

// pickUsers is the test's one player, signed in with sessionKey "mine".
type pickUsers struct{ *memUsers }

func (p pickUsers) ResolveUserId(key string) (int64, error) {
	if key != "mine" {
		return 0, errors.New("no such session")
	}
	return p.user.UserId, nil
}

const pickURL = "/web/en/gacha-details?gachaId=9800001"

func pickHarness(t *testing.T) (*runtime.Holder, *memUsers, string) {
	t.Helper()
	useServiceMods(t, `{"allInOne":true}`)
	holder, users := harness(t)
	old := bunkerHolder
	bunkerHolder = holder
	label := filepath.Join(t.TempDir(), "all-in-one.txt")
	SetAllInOnePick(pickUsers{users}, "", t.TempDir(), label)
	t.Cleanup(func() { bunkerHolder = old; SetAllInOnePick(nil, "", "", "") })
	return holder, users, label
}

func pick(t *testing.T, url, body string) *httptest.ResponseRecorder {
	t.Helper()
	w := httptest.NewRecorder()
	if body == "" {
		serveGachaDetailsPage(w, httptest.NewRequest("GET", url, nil))
	} else {
		serveGachaDetailsPage(w, httptest.NewRequest("POST", url, strings.NewReader(body)))
	}
	return w
}

func TestAllInOneGroups(t *testing.T) {
	holder, _, _ := pickHarness(t)
	text := openGameText()
	defer text.close()
	characters, costumes, weapons := 0, 0, map[int32]int{}
	for _, g := range allInOneGroups(text, holder.Get().GachaPool) {
		if g.Kind == pickCostume {
			characters++
			costumes += len(g.Items)
			if g.Id == 100001 && (len(g.Items) != 1 || g.Items[0].Id != 34010) || g.Id == 1001 && len(g.Items) != 4 {
				t.Errorf("2B and 2P are mixed: %v", g)
			}
		} else {
			weapons[g.Id] = len(g.Items)
		}
		for i, item := range g.Items {
			if i > 0 && item.Stars > g.Items[i-1].Stars {
				t.Errorf("group %d is not sorted by rarity", g.Id)
			}
		}
	}
	if characters != 33 || costumes != 280 || fmt.Sprint(weapons) != "map[1:99 2:89 3:87 4:82 5:88 6:83]" {
		t.Fatalf("%d characters, %d costumes, weapons %v", characters, costumes, weapons)
	}
}

// The draws give the choice and nothing else, and everything when nothing of
// the choice is in the pool.
func TestAllInOneDrawsTheChoice(t *testing.T) {
	holder, users, _ := pickHarness(t)
	srv := NewGachaServiceServer(users, users, holder)
	pool := holder.Get().GachaPool
	offer := findCatalogEntry(holder.Get().GachaEntries, masterdata.AllInOneID)
	var akeha, swords []int32
	for _, item := range pool.AllInOne {
		switch {
		case item.PossessionType == pickCostume && item.CharacterId == 1015:
			akeha = append(akeha, item.PossessionId)
		case item.PossessionType == pickWeapon && pool.AllInOneGroup(item) == 1:
			swords = append(swords, item.PossessionId)
		}
	}
	pickOf := func(kind, group int32, items ...int32) store.AllInOnePick {
		return store.AllInOnePick{Kind: kind, Group: group, Items: items}
	}
	keys := func(kind int32, ids []int32) (out [][2]int32) {
		for _, id := range ids {
			out = append(out, [2]int32{kind, id})
		}
		return out
	}
	for _, c := range []struct {
		name  string
		picks []store.AllInOnePick
		want  [][2]int32
	}{
		{"a character", []store.AllInOnePick{pickOf(pickCostume, 1015)}, keys(pickCostume, akeha)},
		{"a weapon type", []store.AllInOnePick{pickOf(pickWeapon, 1)}, keys(pickWeapon, swords)},
		{"one costume", []store.AllInOnePick{pickOf(pickCostume, 1015, akeha[0])}, keys(pickCostume, akeha[:1])},
		{"two weapons", []store.AllInOnePick{pickOf(pickWeapon, 1, swords[3:5]...)}, keys(pickWeapon, swords[3:5])},
		{"two characters", []store.AllInOnePick{pickOf(pickCostume, 1015), pickOf(pickCostume, 100001)},
			append(keys(pickCostume, akeha), [2]int32{pickCostume, 34010})},
		{"costumes and a weapon", []store.AllInOnePick{pickOf(pickCostume, 1015, akeha[1:3]...), pickOf(pickWeapon, 1, swords[0])},
			append(keys(pickCostume, akeha[1:3]), keys(pickWeapon, swords[:1])...)},
		{"a pick whose item is gone", []store.AllInOnePick{pickOf(pickWeapon, 1, 1), pickOf(pickCostume, 100001)}, [][2]int32{{pickCostume, 34010}}},
	} {
		users.user.Ext.AllInOne = store.AllInOneChoice{Picks: c.picks}
		got := map[[2]int32]int{}
		for range 60 {
			res, err := srv.Draw(context.Background(), &pb.DrawRequest{GachaId: offer.GachaId, GachaPricePhaseId: offer.PricePhases[1].PhaseId, ExecCount: 1})
			if err != nil || len(res.GachaResult) != 10 {
				t.Fatalf("%s: %v", c.name, err)
			}
			for _, r := range res.GachaResult {
				key := [2]int32{r.GachaItem.PossessionType, r.GachaItem.PossessionId}
				if !slices.Contains(c.want, key) {
					t.Fatalf("%s gave %v", c.name, r.GachaItem)
				}
				got[key]++
			}
		}
		if len(c.want) > 25 {
			continue
		}
		for _, key := range c.want { // 600 draws: each of n items about 600/n times
			if mean := 600 / len(c.want); got[key] < mean/4 || got[key] > mean*3 {
				t.Errorf("%s: %v came %d times of 600", c.name, key, got[key])
			}
		}
	}
	if n := len(pool.AllInOneFor(store.AllInOneChoice{Picks: []store.AllInOnePick{pickOf(pickCostume, 7)}})); n != 808 {
		t.Errorf("a character with no costume left %d items to draw", n)
	}
}

func TestAllInOnePage(t *testing.T) {
	_, users, label := pickHarness(t)
	mine := pickURL + "&sessionKey=mine"
	saved := func(want string) {
		t.Helper()
		raw, _ := json.Marshal(users.user.Ext.AllInOne)
		if string(raw) != want {
			t.Errorf("saved %s, want %s", raw, want)
		}
	}
	// Without the player's session the page lists the rates and saves nothing.
	for _, url := range []string{pickURL, pickURL + "&sessionKey=other", pickURL + "&userId=1"} {
		if page := pick(t, url, "").Body.String(); !strings.Contains(page, "<h1>Bunker") || strings.Contains(page, "var D=") {
			t.Errorf("%s shows the choice", url)
		}
		if w := pick(t, url, `{"picks":[{"kind":1,"group":1015}]}`); w.Code != 403 {
			t.Errorf("%s saved: %d", url, w.Code)
		}
	}
	saved(`{}`)
	if page := pick(t, mine, "").Body.String(); !strings.Contains(page, "var D={") {
		t.Fatal("no choice on the page")
	}
	kind := int32(model.PossessionTypeCostume)
	if w := pick(t, mine, fmt.Sprintf(`{"picks":[{"kind":%d,"group":1015}]}`, kind)); w.Code != 200 {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	saved(fmt.Sprintf(`{"picks":[{"kind":%d,"group":1015}],"lang":"en"}`, kind))
	text, _ := os.ReadFile(label)
	if lines := strings.Split(string(text), "\n"); len(lines) != 3 || lines[0] != "Select" || lines[1] == "" || lines[1] == "Everything" {
		t.Errorf("the Select box says %q", text)
	}
	before := users.user.Ext.AllInOne
	for _, bad := range []string{`no`, fmt.Sprintf(`{"picks":[{"kind":%d,"group":5}]}`, kind), fmt.Sprintf(`{"picks":[{"kind":%d,"group":1015,"items":[24008]}]}`, kind), `{"picks":[{"kind":99,"group":1}]}`} {
		if w := pick(t, mine, bad); w.Code != 400 {
			t.Errorf("%s: %d", bad, w.Code)
		}
	}
	if len(users.user.Ext.AllInOne.Picks) != 1 || users.user.Ext.AllInOne.Picks[0].Group != before.Picks[0].Group {
		t.Error("a refused choice changed the save")
	}
	// Every costume of a character is the character.
	if w := pick(t, mine, fmt.Sprintf(`{"picks":[{"kind":%d,"group":1001,"items":[24003,24008,32025,35000]}]}`, kind)); w.Code != 200 || users.user.Ext.AllInOne.Picks[0].Items != nil {
		t.Errorf("a whole group: %d %v", w.Code, users.user.Ext.AllInOne)
	}
	// A mix: the same group twice is one pick, and the box counts the items.
	mix := fmt.Sprintf(`{"picks":[{"kind":%d,"group":1001,"items":[24003]},{"kind":%d,"group":1015},{"kind":%d,"group":1001,"items":[24008]}]}`, kind, kind, kind)
	if w := pick(t, mine, mix); w.Code != 200 {
		t.Errorf("a mix: %d %s", w.Code, w.Body)
	}
	saved(fmt.Sprintf(`{"picks":[{"kind":%d,"group":1001,"items":[24003,24008]},{"kind":%d,"group":1015}],"lang":"en"}`, kind, kind))
	if text, _ := os.ReadFile(label); string(text) != "Select\n22 chosen\n" {
		t.Errorf("the Select box says %q", text)
	}
	// Every group is everything.
	words := openGameText()
	var every []string
	for _, g := range allInOneGroups(words, bunkerHolder.Get().GachaPool) {
		every = append(every, fmt.Sprintf(`{"kind":%d,"group":%d}`, g.Kind, g.Id))
	}
	words.close()
	if pick(t, mine, `{"picks":[`+strings.Join(every, ",")+`]}`); len(users.user.Ext.AllInOne.Picks) != 0 {
		t.Errorf("every group: %v", users.user.Ext.AllInOne)
	}
	pick(t, mine, `{}`)
	saved(`{"lang":"en"}`)
	if text, _ := os.ReadFile(label); string(text) != "Select\nEverything\n" {
		t.Errorf("the Select box says %q", text)
	}
	for _, art := range []string{"c0", "x1", "../save", "c22004/../..", "w99999999999"} {
		if w := pick(t, pickURL+"&art="+art, ""); w.Code != 404 {
			t.Errorf("art %s: %d", art, w.Code)
		}
	}
}

// Rates and the banner's i open the choice through their own addresses, and
// opening Summons writes the Select box's label.
func TestAllInOneOpensFromRates(t *testing.T) {
	holder, users, label := pickHarness(t)
	w := httptest.NewRecorder()
	serveGachaRatePage(w, httptest.NewRequest("GET", "/web/en/gacha-rate?gachaId=9800001&sessionKey=mine", nil))
	if !strings.Contains(w.Body.String(), "var D={") {
		t.Error("Rates does not open the choice")
	}
	users.user.Ext.AllInOne = store.AllInOneChoice{Picks: []store.AllInOnePick{{Kind: pickWeapon, Group: 6}}, Lang: "en"}
	srv := NewGachaServiceServer(users, users, holder)
	if _, err := srv.GetGachaList(context.Background(), &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}}); err != nil {
		t.Fatal(err)
	}
	if text, _ := os.ReadFile(label); string(text) != "Select\nGun\n" {
		t.Errorf("the Select box says %q", text)
	}
}

func TestAllInOneChoiceInTheSave(t *testing.T) {
	a := store.ExtState{AllInOne: store.AllInOneChoice{Picks: []store.AllInOnePick{{Kind: 1, Group: 2, Items: []int32{3, 4}}}}}
	b := a.Clone()
	if !a.Equal(b) {
		t.Fatal("a copy differs")
	}
	b.AllInOne.Picks[0].Items[0] = 9
	if a.AllInOne.Picks[0].Items[0] != 3 || a.Equal(b) {
		t.Fatal("a copy shares its items, or a change is not seen")
	}
}

// The menu font is found in a serialized file of the game, in a folder or an APK.
func TestGameMenuFont(t *testing.T) {
	font := append([]byte("OTTO"), make([]byte, 2<<20)...)
	font[len(font)-1] = 7
	file := make([]byte, 4096)
	file = append(file, byte(len(menuFont)), 0, 0, 0)
	file = append(file, menuFont...)
	for len(file)%4 != 0 {
		file = append(file, 0)
	}
	file = append(file, make([]byte, 40)...)
	file = binary.LittleEndian.AppendUint32(file, uint32(len(font)))
	file = append(append(file, font...), 1, 2, 3, 4)

	root := t.TempDir()
	t.Cleanup(func() { gameFont.folder, gameFont.apk, gameFont.tried, gameFont.data = "", "", false, nil })
	SetGameFont(filepath.Join(root, "server"), filepath.Join(root, "assets"))
	if gameMenuFont() != nil {
		t.Fatal("a font from nowhere")
	}
	data := filepath.Join(root, "apk-assets", "bin", "Data")
	if err := os.MkdirAll(data, 0o755); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(data, "a"), make([]byte, 3<<20), 0o644)
	os.WriteFile(filepath.Join(data, "b"), file, 0o644)
	SetGameFont(filepath.Join(root, "server"), filepath.Join(root, "assets"))
	if !bytes.Equal(gameMenuFont(), font) {
		t.Fatal("the folder's font was not read")
	}
	apk := filepath.Join(root, "base.apk")
	out, _ := os.Create(apk)
	z := zip.NewWriter(out)
	part, _ := z.Create("assets/bin/Data/b")
	part.Write(file)
	z.Close()
	out.Close()
	gameFont.folder, gameFont.apk, gameFont.tried, gameFont.data = filepath.Join(root, "none"), apk, false, nil
	if !bytes.Equal(gameMenuFont(), font) {
		t.Fatal("the APK's font was not read")
	}
}
