package translation

import (
	"bytes"
	"crypto/md5"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const giftURL = "/rrrrr/unso-1-assetbundle/" + giftID + "?generation=1&alt=media"

func md5Hex(b []byte) string { s := md5.Sum(b); return hex.EncodeToString(s[:]) }

// listHandler stands for the CDN with one list: data for list paths, "ORIGINAL" for anything else.
func listHandler(data []byte) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if isListPath(req.URL.Path) {
			w.Write(data)
			return
		}
		io.WriteString(w, "ORIGINAL")
	})
}

// installPackFor writes <asset>/texture-packs/<id>.<platform> with one bundle
// replacing objectID (at path) by content, made for listData; returns its md5.
func installPackFor(t *testing.T, r roots, platform, id, objectID, path string, content, listData []byte) string {
	t.Helper()
	sum := md5Hex(content)
	index, err := json.Marshal(map[string]any{
		"format": 1, "id": id, "name": id, "version": "1", "platform": platform, "list_md5": md5Hex(listData), "scale": 2,
		"bundles": map[string]any{objectID: map[string]any{"path": path, "size": len(content), "crc": 5, "md5": sum}},
	})
	if err != nil {
		t.Fatal(err)
	}
	dir := filepath.Join(r.asset, TexturePacksDir, id+"."+platform)
	os.MkdirAll(filepath.Join(dir, "bundles"), 0755)
	if err := os.WriteFile(filepath.Join(dir, "pack.json"), index, 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "bundles", objectID+".assetbundle"), content, 0644); err != nil {
		t.Fatal(err)
	}
	return sum
}

// installPack is installPackFor Android and the sample list, replacing the gift bundle.
func installPack(t *testing.T, r roots, id string, content []byte) string {
	t.Helper()
	list, _ := sampleList()
	return installPackFor(t, r, "android", id, giftID, "text)en)gift", content, list)
}

func enable(t *testing.T, r roots, ids ...string) {
	t.Helper()
	if err := WriteEnabled(filepath.Join(r.asset, TexturePacksDir), ids); err != nil {
		t.Fatal(err)
	}
}

func startPlain(t *testing.T, r roots) *Translator {
	t.Helper()
	tr := start(t, r, translateUI)
	tr.wait()
	return tr
}

func TestEnabledPackIsInTheListAndServed(t *testing.T) {
	r := newRoots(t)
	sum := installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	h := startPlain(t, r).Wrap(next(r))
	list, _ := sampleList()
	_, original := listOf(t, list)
	revision, entries := listOf(t, get(t, h, listURL))
	if revision != 1817 {
		t.Fatalf("revision %d", revision)
	}
	want := Entry{ObjectID: giftID, Path: "text)en)gift", Size: 11, CRC: 5, MD5: sum}
	if entries[giftID] != want {
		t.Fatalf("gift %+v", entries[giftID])
	}
	if entries[uiID] != original[uiID] {
		t.Fatalf("ui changed: %+v", entries[uiID])
	}
	if body := get(t, h, giftURL); string(body) != "LARGER GIFT" {
		t.Fatalf("gift %q", body)
	}
	if body := get(t, h, uiURL); string(body) != "ORIGINAL" {
		t.Fatalf("ui %q", body)
	}
}

func TestInstalledButOffPackChangesNothing(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	h := startPlain(t, r).Wrap(next(r))
	list, _ := sampleList()
	if body := get(t, h, listURL); !bytes.Equal(body, list) {
		t.Fatal("the list changed with no pack switched on")
	}
	if body := get(t, h, giftURL); string(body) != "ORIGINAL" {
		t.Fatalf("gift %q", body)
	}
}

func TestPackForOtherGameFilesIsNotServed(t *testing.T) {
	r := newRoots(t)
	installPackFor(t, r, "android", "art", giftID, "text)en)gift", []byte("LARGER GIFT"), []byte("another list"))
	enable(t, r, "art")
	h := startPlain(t, r).Wrap(next(r))
	list, _ := sampleList()
	if body := get(t, h, listURL); !bytes.Equal(body, list) {
		t.Fatal("a pack made for other game files changed the list")
	}
	if body := get(t, h, giftURL); string(body) != "ORIGINAL" {
		t.Fatalf("gift %q", body)
	}
}

func TestEnabledPackWithAMissingFileIsNotServed(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art", "gone") // "gone" is not installed at all
	os.Remove(filepath.Join(r.asset, TexturePacksDir, "art.android/bundles", giftID+".assetbundle"))
	h := startPlain(t, r).Wrap(next(r))
	list, _ := sampleList()
	if body := get(t, h, listURL); !bytes.Equal(body, list) {
		t.Fatal("a pack with a file missing changed the list")
	}
}

func TestLaterPackWins(t *testing.T) {
	for _, c := range []struct {
		order []string
		want  string
	}{{[]string{"a", "b"}, "FROM B"}, {[]string{"b", "a"}, "FROM A"}} {
		r := newRoots(t)
		installPack(t, r, "a", []byte("FROM A"))
		installPack(t, r, "b", []byte("FROM B"))
		enable(t, r, c.order...)
		h := startPlain(t, r).Wrap(next(r))
		if _, entries := listOf(t, get(t, h, listURL)); entries[giftID].MD5 != md5Hex([]byte(c.want)) {
			t.Fatalf("%v: listed %+v", c.order, entries[giftID])
		}
		if body := get(t, h, giftURL); string(body) != c.want {
			t.Fatalf("%v: served %q", c.order, body)
		}
	}
}

func TestLanguagePackEntryWinsOverTexturePack(t *testing.T) {
	r := newRoots(t)
	list, _ := sampleList()
	installPackFor(t, r, "android", "art", uiID, "text)en)ui", []byte("A PACK'S UI BUNDLE"), list)
	installPack(t, r, "gifts", []byte("LARGER GIFT"))
	enable(t, r, "art", "gifts")
	r.setPack(t, "um")
	h := startPlain(t, r).Wrap(next(r))
	_, entries := listOf(t, get(t, h, listURL))
	if entries[uiID].Size != 5 || entries[uiID].CRC != 9 { // translateUI's "UI:um"
		t.Fatalf("ui %+v", entries[uiID])
	}
	if entries[giftID].Size != 11 {
		t.Fatalf("gift %+v", entries[giftID])
	}
	if body := get(t, h, uiURL); string(body) != "UI:um" {
		t.Fatalf("ui %q", body)
	}
	if body := get(t, h, giftURL); string(body) != "LARGER GIFT" {
		t.Fatalf("gift %q", body)
	}
}

func TestSwitchingOffRaisesTheRevisionAndServesOriginals(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	first, _ := listOf(t, get(t, startPlain(t, r).Wrap(next(r)), listURL))
	enable(t, r)
	h := startPlain(t, r).Wrap(next(r))
	list, _ := sampleList()
	_, original := listOf(t, list)
	revision, entries := listOf(t, get(t, h, "/v1/list/300116832/1817"))
	if revision <= first {
		t.Fatalf("revision %d after %d", revision, first)
	}
	if entries[giftID] != original[giftID] {
		t.Fatalf("gift %+v", entries[giftID])
	}
	if body := get(t, h, giftURL); string(body) != "ORIGINAL" {
		t.Fatalf("gift %q", body)
	}
}

func TestFileNamesAPackOnlyAfterItsListWasServed(t *testing.T) {
	r := newRoots(t)
	sum := installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	tr := startPlain(t, r)
	if _, _, ok := tr.File(giftID); ok {
		t.Fatal("named before any list was served")
	}
	h := tr.Wrap(next(r))
	if body := get(t, h, giftURL); string(body) != "ORIGINAL" {
		t.Fatalf("served %q before a list named it", body)
	}
	get(t, h, listURL)
	path, got, ok := tr.File(giftID)
	if !ok || got != sum || path != filepath.Join(r.asset, TexturePacksDir, "art.android/bundles", giftID+".assetbundle") {
		t.Fatalf("got %q %q %v", path, got, ok)
	}
	// After a restart the stored fingerprint says the game holds that list.
	if _, _, ok := startPlain(t, r).File(giftID); !ok {
		t.Fatal("not named after a restart with the same packs")
	}
}

func TestFingerprintUnchangedKeepsRevision(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	first, _ := listOf(t, get(t, startPlain(t, r).Wrap(next(r)), listURL))
	second, _ := listOf(t, get(t, startPlain(t, r).Wrap(next(r)), "/v1/list/300116832/1817"))
	if first != second {
		t.Fatalf("revision %d then %d with the same packs", first, second)
	}
}

func TestTexturesWithMotionsAndBanners(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	tr := New(r.asset, r.data, "android")
	tr.rebuild = translateUI
	tr.Start()
	tr.wait()
	tr.banners = &Banners{ID: "bannersid"} // stand-ins: the real ones need the notice pack and game bundles
	tr.motions = &Motions{ID: "motionsid"}
	h := tr.Wrap(next(r))
	_, entries := listOf(t, get(t, h, listURL))
	if entries[giftID].Size != 11 {
		t.Fatalf("gift %+v", entries[giftID])
	}
	state := tr.storedState()
	for _, mark := range []string{bannerMark + "bannersid", textureMark + tr.textures.ID, motionMark + "motionsid"} {
		if !strings.Contains(state, mark) {
			t.Fatalf("stored state %q lacks %q", state, mark)
		}
	}
	if strings.HasPrefix(state, "none:") {
		t.Fatalf("stored state %q", state)
	}
	if body := get(t, h, giftURL); string(body) != "LARGER GIFT" {
		t.Fatalf("gift %q", body)
	}
}

func TestEachPlatformServesItsOwnBuild(t *testing.T) {
	r := newRootsIn(t, "android")
	list, _ := sampleList()
	iosList := append(append([]byte(nil), list...), listItem("zz0000", "ui)x", 10, 1, strings.Repeat("0", 32))...)
	ios := filepath.Join(r.asset, "assets/revisions/0/ios")
	os.MkdirAll(ios, 0755)
	if err := os.WriteFile(filepath.Join(ios, "list.bin"), iosList, 0644); err != nil {
		t.Fatal(err)
	}
	installPackFor(t, r, "android", "art", giftID, "text)en)gift", []byte("ANDROID GIFT"), list)
	installPackFor(t, r, "ios", "art", giftID, "text)en)gift", []byte("AN IOS GIFT, LONGER"), iosList)
	enable(t, r, "art")
	android := New(r.asset, r.data, "android")
	apple := NewApart(r.asset, r.data, "ios")
	for _, c := range []struct {
		tr   *Translator
		list []byte
		want string
	}{{android, list, "ANDROID GIFT"}, {apple, iosList, "AN IOS GIFT, LONGER"}} {
		c.tr.rebuild = translateUI
		c.tr.Start()
		c.tr.wait()
		h := c.tr.Wrap(listHandler(c.list))
		if _, entries := listOf(t, get(t, h, listURL)); entries[giftID].MD5 != md5Hex([]byte(c.want)) {
			t.Fatalf("%s listed %+v", c.want, entries[giftID])
		}
		if body := get(t, h, giftURL); string(body) != c.want {
			t.Fatalf("served %q, want %q", body, c.want)
		}
	}
}

// The game downloads what its start needs (the title's picture) before it asks
// for the list. After the packs switched on changed while it was closed, it
// still holds the list it was last given and expects that list's bytes.
func TestAGameHoldingAPacksListIsServedItAfterThePackIsSwitchedOff(t *testing.T) {
	r := newRoots(t)
	sum := installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	get(t, startPlain(t, r).Wrap(next(r)), listURL)
	enable(t, r) // switched off while the game is closed
	tr := startPlain(t, r)
	h := tr.Wrap(next(r))
	if body := get(t, h, giftURL); string(body) != "LARGER GIFT" {
		t.Fatalf("served %q to a game that holds the pack's list", body)
	}
	if _, got, ok := tr.File(giftID); !ok || got != sum {
		t.Fatalf("File names %q %v", got, ok)
	}
	get(t, h, "/v1/list/300116832/1817") // the game takes the list without the pack
	if body := get(t, h, giftURL); string(body) != "ORIGINAL" {
		t.Fatalf("served %q after the list without the pack", body)
	}
	if _, _, ok := tr.File(giftID); ok {
		t.Fatal("File still names the pack")
	}
	// And after another restart: the game holds the original list now.
	if body := get(t, startPlain(t, r).Wrap(next(r)), giftURL); string(body) != "ORIGINAL" {
		t.Fatalf("served %q after a restart", body)
	}
}

func TestAGameHoldingOnePackIsServedItUntilItTakesTheListWithASecondPack(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	get(t, startPlain(t, r).Wrap(next(r)), listURL)
	installPack(t, r, "more", []byte("ANOTHER GIFT"))
	enable(t, r, "art", "more")
	h := startPlain(t, r).Wrap(next(r))
	if body := get(t, h, giftURL); string(body) != "LARGER GIFT" {
		t.Fatalf("served %q before the game took the new list", body)
	}
	get(t, h, "/v1/list/300116832/1817")
	if body := get(t, h, giftURL); string(body) != "ANOTHER GIFT" {
		t.Fatalf("served %q after the new list", body)
	}
}

// A pack removed while the game still holds its list keeps its files until
// the game takes another list; it is not listed meanwhile.
func TestARemovedPackTheGameHoldsIsServedUntilTheNextListThenDeleted(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	enable(t, r, "art")
	get(t, startPlain(t, r).Wrap(next(r)), listURL)
	root := filepath.Join(r.asset, TexturePacksDir)
	dir := filepath.Join(root, "art.android")
	if held := HeldPacks(root, "android"); len(held) != 1 || held[0] != "art" {
		t.Fatalf("held %v", held)
	}
	enable(t, r)
	if err := MarkPackRemoved(dir); err != nil {
		t.Fatal(err)
	}
	if packs := InstalledPacks(root); len(packs) != 0 {
		t.Fatalf("a removed pack is listed: %v", packs[0].Folder())
	}
	tr := New(r.asset, r.data, "android")
	tr.rebuild = translateUI
	var forgotten map[string]string
	var from string
	tr.UseCache(func(bundles map[string]string, dir string) { forgotten, from = bundles, dir })
	tr.Start()
	tr.wait()
	h := tr.Wrap(next(r))
	if body := get(t, h, giftURL); string(body) != "LARGER GIFT" {
		t.Fatalf("served %q to a game that holds the removed pack's list", body)
	}
	if _, err := os.Stat(dir); err != nil {
		t.Fatalf("the pack's files went before the game took another list: %v", err)
	}
	get(t, h, "/v1/list/300116832/1817")
	if _, err := os.Stat(dir); !os.IsNotExist(err) {
		t.Fatalf("the removed pack is still there after the next list: %v", err)
	}
	if from != dir || forgotten[giftID] != md5Hex([]byte("LARGER GIFT")) {
		t.Fatalf("the game's cache was told %v from %q", forgotten, from)
	}
	if held := HeldPacks(root, "android"); len(held) != 0 {
		t.Fatalf("held %v", held)
	}
}

// A removed pack the game no longer holds goes when the server starts.
func TestARemovedPackNoListNamesIsDeletedAtStart(t *testing.T) {
	r := newRoots(t)
	installPack(t, r, "art", []byte("LARGER GIFT"))
	dir := filepath.Join(r.asset, TexturePacksDir, "art.android")
	if err := MarkPackRemoved(dir); err != nil {
		t.Fatal(err)
	}
	startPlain(t, r)
	if _, err := os.Stat(dir); !os.IsNotExist(err) {
		t.Fatalf("still there: %v", err)
	}
}
