package translation

import (
	"crypto/md5"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"testing"
)

// packIndex is a valid pack index replacing sampleList()'s first entry.
func packIndex() map[string]any {
	list, _ := sampleList()
	sum := md5.Sum(list)
	return map[string]any{
		"format": 1, "id": "ui-2x", "name": "UI art 2×", "version": "1", "platform": "android",
		"list_md5": hex.EncodeToString(sum[:]), "scale": 2, "about": "Menus at twice the size.",
		"bundles": map[string]any{
			"vqZsA7": map[string]any{"path": "text)en)ui", "size": 5, "crc": 77, "md5": "5d41402abc4b2a76b9719d911017c592"},
		},
	}
}

func packJSON(t *testing.T, edit func(m map[string]any)) []byte {
	t.Helper()
	m := packIndex()
	if edit != nil {
		edit(m)
	}
	data, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func bundleOf(m map[string]any) map[string]any {
	return m["bundles"].(map[string]any)["vqZsA7"].(map[string]any)
}

func codeOf(err error) string {
	var pe *PackError
	if errors.As(err, &pe) {
		return pe.Code
	}
	return ""
}

// writeList puts sampleList() at dir/list.bin and returns its path.
func writeList(t *testing.T, dir string) string {
	t.Helper()
	list, _ := sampleList()
	path := filepath.Join(dir, "list.bin")
	if err := os.WriteFile(path, list, 0644); err != nil {
		t.Fatal(err)
	}
	return path
}

// writePackFolder installs index (with its one bundle holding "hello") as root/<folder>.
func writePackFolder(t *testing.T, root, folder string, index []byte) string {
	t.Helper()
	dir := filepath.Join(root, folder)
	if err := os.MkdirAll(filepath.Join(dir, "bundles"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "pack.json"), index, 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "bundles", "vqZsA7.assetbundle"), []byte("hello"), 0644); err != nil {
		t.Fatal(err)
	}
	return dir
}

func TestParseTexturePackAcceptsFormat1(t *testing.T) {
	p, err := ParseTexturePack(packJSON(t, nil))
	if err != nil {
		t.Fatal(err)
	}
	if p.ID != "ui-2x" || p.Platform != "android" || p.Scale != 2 || p.Name != "UI art 2×" || p.Version != "1" || p.About != "Menus at twice the size." {
		t.Fatalf("got %+v", p)
	}
	want := PackBundle{Path: "text)en)ui", Size: 5, CRC: 77, MD5: "5d41402abc4b2a76b9719d911017c592"}
	if len(p.Bundles) != 1 || p.Bundles["vqZsA7"] != want {
		t.Fatalf("bundles %+v", p.Bundles)
	}
	if p.Folder() != "ui-2x.android" || p.Size() != 5 {
		t.Fatalf("folder %q size %d", p.Folder(), p.Size())
	}
}

func TestParseTexturePackRefuses(t *testing.T) {
	cases := map[string]struct {
		edit func(map[string]any)
		code string
	}{
		"format 2":         {func(m map[string]any) { m["format"] = 2 }, "unsupported_format"},
		"no format":        {func(m map[string]any) { delete(m, "format") }, "unsupported_format"},
		"id with a slash":  {func(m map[string]any) { m["id"] = "a/b" }, "bad_index"},
		"id upper case":    {func(m map[string]any) { m["id"] = "UI" }, "bad_index"},
		"id empty":         {func(m map[string]any) { m["id"] = "" }, "bad_index"},
		"id too long":      {func(m map[string]any) { m["id"] = strings.Repeat("a", 41) }, "bad_index"},
		"platform windows": {func(m map[string]any) { m["platform"] = "windows" }, "bad_index"},
		"scale zero":       {func(m map[string]any) { m["scale"] = 0 }, "bad_index"},
		"scale nine":       {func(m map[string]any) { m["scale"] = 9 }, "bad_index"},
		"no bundles":       {func(m map[string]any) { m["bundles"] = map[string]any{} }, "bad_index"},
		"object id with dots": {func(m map[string]any) {
			m["bundles"] = map[string]any{"../x": map[string]any{"path": "p", "size": 1, "crc": 1, "md5": strings.Repeat("0", 32)}}
		}, "bad_index"},
		"md5 not hex":            {func(m map[string]any) { bundleOf(m)["md5"] = strings.Repeat("z", 32) }, "bad_index"},
		"md5 upper case":         {func(m map[string]any) { bundleOf(m)["md5"] = strings.Repeat("A", 32) }, "bad_index"},
		"size zero":              {func(m map[string]any) { bundleOf(m)["size"] = 0 }, "bad_index"},
		"no path":                {func(m map[string]any) { bundleOf(m)["path"] = "" }, "bad_index"},
		"list md5 short":         {func(m map[string]any) { m["list_md5"] = "abc" }, "bad_index"},
		"name too long":          {func(m map[string]any) { m["name"] = strings.Repeat("n", 81) }, "bad_index"},
		"version too long":       {func(m map[string]any) { m["version"] = strings.Repeat("1", 41) }, "bad_index"},
		"about too long":         {func(m map[string]any) { m["about"] = strings.Repeat("a", 401) }, "bad_index"},
		"name with a line break": {func(m map[string]any) { m["name"] = "a\nb" }, "bad_index"},
	}
	for name, c := range cases {
		if _, err := ParseTexturePack(packJSON(t, c.edit)); codeOf(err) != c.code {
			t.Errorf("%s: got %v, want code %s", name, err, c.code)
		}
	}
	// Sizes a device could never hold: refused, and never summed past what a number holds.
	if _, err := ParseTexturePack(packJSON(t, func(m map[string]any) { bundleOf(m)["size"] = MaxPackBundleBytes + 1 })); codeOf(err) != "bad_index" {
		t.Errorf("a bundle over the limit: got %v", err)
	}
	if _, err := ParseTexturePack(packJSON(t, func(m map[string]any) { bundleOf(m)["size"] = uint64(1) << 63 })); codeOf(err) != "bad_index" {
		t.Errorf("a bundle of 2^63 bytes: got %v", err)
	}
	many := func(m map[string]any) {
		bundles := map[string]any{}
		for i := 0; i < int(MaxPackTotalBytes/MaxPackBundleBytes)+1; i++ {
			bundles["obj"+strconv.Itoa(i)] = map[string]any{"path": "p", "size": MaxPackBundleBytes, "crc": 1, "md5": strings.Repeat("0", 32)}
		}
		m["bundles"] = bundles
	}
	if _, err := ParseTexturePack(packJSON(t, many)); codeOf(err) != "bad_index" {
		t.Errorf("a pack over the limit in all: got %v", err)
	}
	if _, err := ParseTexturePack([]byte("{")); codeOf(err) != "bad_index" {
		t.Errorf("not json: got %v", err)
	}
}

func TestFits(t *testing.T) {
	list, err := ReadGameList(writeList(t, t.TempDir()), "android")
	if err != nil {
		t.Fatal(err)
	}
	if len(list.Entries) != 2 || list.Entries["i9kb1A"].Path != "text)en)gift" || list.Platform != "android" {
		t.Fatalf("list %+v", list)
	}
	fit := func(edit func(map[string]any)) error {
		p, err := ParseTexturePack(packJSON(t, edit))
		if err != nil {
			t.Fatal(err)
		}
		return p.Fits(list)
	}
	if err := fit(nil); err != nil {
		t.Fatalf("a pack made for this list: %v", err)
	}
	if err := fit(func(m map[string]any) { m["list_md5"] = strings.Repeat("0", 32) }); codeOf(err) != "wrong_game_files" {
		t.Errorf("another list: %v", err)
	}
	if err := fit(func(m map[string]any) { m["platform"] = "ios" }); codeOf(err) != "wrong_platform" {
		t.Errorf("another platform: %v", err)
	}
	if err := fit(func(m map[string]any) {
		m["bundles"] = map[string]any{"nope": map[string]any{"path": "text)en)ui", "size": 5, "crc": 1, "md5": strings.Repeat("0", 32)}}
	}); codeOf(err) != "wrong_game_files" {
		t.Errorf("an object the list has not: %v", err)
	}
	if err := fit(func(m map[string]any) { bundleOf(m)["path"] = "text)en)other" }); codeOf(err) != "wrong_game_files" {
		t.Errorf("an object under another path: %v", err)
	}
}

func TestEnabledRoundTrip(t *testing.T) {
	root := filepath.Join(t.TempDir(), TexturePacksDir)
	if got := ReadEnabled(root); got != nil {
		t.Fatalf("no file: %v", got)
	}
	if err := WriteEnabled(root, []string{"b", "a", "b"}); err != nil {
		t.Fatal(err)
	}
	if got := ReadEnabled(root); !reflect.DeepEqual(got, []string{"b", "a"}) {
		t.Fatalf("got %v", got)
	}
	os.WriteFile(filepath.Join(root, "enabled.json"), []byte("not json"), 0644)
	if got := ReadEnabled(root); got != nil {
		t.Fatalf("garbage: %v", got)
	}
	os.WriteFile(filepath.Join(root, "enabled.json"), []byte(`{"format":2,"enabled":["a"]}`), 0644)
	if got := ReadEnabled(root); got != nil {
		t.Fatalf("another format: %v", got)
	}
}

func TestInstalledPacksListsFolders(t *testing.T) {
	root := filepath.Join(t.TempDir(), TexturePacksDir)
	writePackFolder(t, root, "ui-2x.android", packJSON(t, nil))
	writePackFolder(t, root, "art-2x.android", packJSON(t, func(m map[string]any) { m["id"] = "art-2x" }))
	writePackFolder(t, root, "broken.ios", []byte("{"))
	os.MkdirAll(filepath.Join(root, ".import", "half.android"), 0755)
	os.WriteFile(filepath.Join(root, "enabled.json"), []byte(`{"format":1,"enabled":[]}`), 0644)
	packs := InstalledPacks(root)
	if len(packs) != 3 {
		t.Fatalf("%d packs", len(packs))
	}
	if packs[0].ID != "art-2x" || packs[1].ID != "broken" || packs[2].ID != "ui-2x" {
		t.Fatalf("order %s %s %s", packs[0].ID, packs[1].ID, packs[2].ID)
	}
	if b := packs[1]; b.Bundles != nil || b.Platform != "ios" || b.Dir != filepath.Join(root, "broken.ios") {
		t.Fatalf("broken: %+v", b)
	}
	if g := packs[2]; len(g.Bundles) != 1 || g.Dir != filepath.Join(root, "ui-2x.android") || g.BundlePath("vqZsA7") != filepath.Join(root, "ui-2x.android", "bundles", "vqZsA7.assetbundle") {
		t.Fatalf("good: %+v", g)
	}
	if got := InstalledPacks(filepath.Join(t.TempDir(), "none")); len(got) != 0 {
		t.Fatalf("no folder: %v", got)
	}
}

func TestInstalledPackInAFolderOfAnotherNameIsBroken(t *testing.T) {
	root := filepath.Join(t.TempDir(), TexturePacksDir)
	writePackFolder(t, root, "other.android", packJSON(t, nil)) // its index says ui-2x
	packs := InstalledPacks(root)
	if len(packs) != 1 || packs[0].Bundles != nil || packs[0].ID != "other" {
		t.Fatalf("got %+v", packs)
	}
}

func TestLoadTexturePackMissingFile(t *testing.T) {
	root := t.TempDir()
	dir := writePackFolder(t, root, "ui-2x.android", packJSON(t, nil))
	if _, err := LoadTexturePack(dir); err != nil {
		t.Fatalf("complete: %v", err)
	}
	os.WriteFile(filepath.Join(dir, "bundles", "vqZsA7.assetbundle"), []byte("hello!"), 0644)
	if _, err := LoadTexturePack(dir); codeOf(err) != "missing_file" {
		t.Errorf("another size: %v", err)
	}
	os.Remove(filepath.Join(dir, "bundles", "vqZsA7.assetbundle"))
	if _, err := LoadTexturePack(dir); codeOf(err) != "missing_file" {
		t.Errorf("no file: %v", err)
	}
}
