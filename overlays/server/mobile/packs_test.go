package mobile

import (
	"crypto/md5"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"lunar-tear/server/internal/testlinks"
	"lunar-tear/server/internal/translation"
)

// The test game files: three objects in a list.bin.
var packObjects = []struct{ id, path string }{{"aaa111", "ui)costume)one"}, {"bbb222", "3d)actor)two"}, {"ccc333", "2d)bg)three"}}

func protoField(field, wire int, v []byte) []byte {
	b := binary.AppendUvarint(nil, uint64(field<<3|wire))
	if wire == 2 {
		b = binary.AppendUvarint(b, uint64(len(v)))
	}
	return append(b, v...)
}

func protoInt(field int, v uint64) []byte {
	return protoField(field, 0, binary.AppendUvarint(nil, v))
}

// packList is a list.bin naming packObjects; salt makes another list of the same objects.
func packList(salt uint64) []byte {
	b := protoInt(1, 817)
	for _, o := range packObjects {
		var e []byte
		e = append(e, protoInt(1, 7)...)
		e = append(e, protoField(3, 2, []byte(o.path))...)
		e = append(e, protoInt(4, 10+salt)...)
		e = append(e, protoInt(5, 99)...)
		e = append(e, protoField(10, 2, []byte(strings.Repeat("0", 32)))...)
		e = append(e, protoField(11, 2, []byte(o.id))...)
		b = append(b, protoField(2, 2, e)...)
	}
	return b
}

func sumHex(b []byte) string { s := md5.Sum(b); return hex.EncodeToString(s[:]) }

// newPackRoot is an asset root with Android game files (the shared tree) and,
// beside it, the folder where a phone's game would keep its download cache.
func newPackRoot(t *testing.T) string {
	t.Helper()
	assetRoot := filepath.Join(t.TempDir(), "server")
	putList(t, assetRoot, "", packList(0))
	return assetRoot
}

func putList(t *testing.T, assetRoot, platform string, list []byte) {
	t.Helper()
	dir := filepath.Join(assetRoot, "assets", "revisions", "0", platform)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "list.bin"), list, 0o644); err != nil {
		t.Fatal(err)
	}
}

type packSpec struct {
	id, platform, version string
	list                  []byte
	bundles               map[string]string // object id -> content
	scale                 int
}

func (s packSpec) index() []byte {
	bundles := map[string]any{}
	for _, o := range packObjects {
		if content, ok := s.bundles[o.id]; ok {
			bundles[o.id] = map[string]any{"path": o.path, "size": len(content), "crc": 5, "md5": sumHex([]byte(content))}
		}
	}
	data, _ := json.Marshal(map[string]any{"format": 1, "id": s.id, "name": "Pack " + s.id, "version": s.version, "platform": s.platform,
		"list_md5": sumHex(s.list), "scale": s.scale, "about": "About " + s.id, "bundles": bundles})
	return data
}

// install writes a pack folder as an import would leave it.
func (s packSpec) install(t *testing.T, assetRoot string) string {
	t.Helper()
	dir := filepath.Join(assetRoot, translation.TexturePacksDir, s.id+"."+s.platform)
	if err := os.MkdirAll(filepath.Join(dir, "bundles"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "pack.json"), s.index(), 0o644); err != nil {
		t.Fatal(err)
	}
	for id, content := range s.bundles {
		if err := os.WriteFile(filepath.Join(dir, "bundles", id+".assetbundle"), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return dir
}

func androidPack(id string, bundles map[string]string) packSpec {
	return packSpec{id: id, platform: "android", version: "1", list: packList(0), bundles: bundles, scale: 2}
}

// ask sends one request and decodes the answer.
func ask(t *testing.T, assetRoot string, request map[string]any) map[string]any {
	t.Helper()
	body, _ := json.Marshal(request)
	var answer map[string]any
	if err := json.Unmarshal([]byte(Packs(assetRoot, string(body))), &answer); err != nil {
		t.Fatalf("answer is not JSON: %v", err)
	}
	return answer
}

func errorCode(answer map[string]any) string {
	if answer["ok"] == true {
		return ""
	}
	e, _ := answer["error"].(map[string]any)
	code, _ := e["code"].(string)
	return code
}

func listed(t *testing.T, assetRoot string) []map[string]any {
	t.Helper()
	answer := ask(t, assetRoot, map[string]any{"op": "list"})
	if answer["ok"] != true {
		t.Fatalf("list: %v", answer)
	}
	var packs []map[string]any
	for _, p := range answer["packs"].([]any) {
		packs = append(packs, p.(map[string]any))
	}
	return packs
}

func states(pack map[string]any) map[string]string {
	out := map[string]string{}
	for _, b := range pack["builds"].([]any) {
		build := b.(map[string]any)
		out[build["platform"].(string)] = build["state"].(string)
	}
	return out
}

func enabledIDs(assetRoot string) []string {
	return translation.ReadEnabled(filepath.Join(assetRoot, translation.TexturePacksDir))
}

// cacheLink puts a link to a pack's bundle in the game's cache, as OctoLinks leaves one.
func cacheLink(t *testing.T, assetRoot, objectID, target string) string {
	t.Helper()
	data, err := os.ReadFile(target)
	if err != nil {
		t.Fatal(err)
	}
	dir := filepath.Join(octoRootFor(assetRoot), "v1", "301", "7", strings.ToUpper(hex.EncodeToString([]byte("A"+objectID))))
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	entry := filepath.Join(dir, sumHex(data))
	link := os.Symlink
	if !testlinks.Symbolic(t) {
		link = os.Link
	}
	if err := link(target, entry); err != nil {
		t.Fatal(err)
	}
	return entry
}

func missing(path string) bool {
	_, err := os.Lstat(path)
	return os.IsNotExist(err)
}

func TestPacksListEmpty(t *testing.T) {
	root := newPackRoot(t)
	answer := ask(t, root, map[string]any{"op": "list"})
	packs, ok := answer["packs"].([]any)
	if answer["ok"] != true || !ok || len(packs) != 0 {
		t.Fatalf("got %v", answer)
	}
	if running := answer["import"].(map[string]any)["running"]; running != false {
		t.Fatalf("import %v", answer["import"])
	}
}

func TestPacksListShowsInstalledAndOrder(t *testing.T) {
	root := newPackRoot(t)
	androidPack("a", map[string]string{"aaa111": "12345", "bbb222": "1234567"}).install(t, root)
	androidPack("b", map[string]string{"ccc333": "123"}).install(t, root)
	androidPack("c", map[string]string{"ccc333": "1"}).install(t, root)
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"c", "b"})
	packs := listed(t, root)
	if len(packs) != 3 || packs[0]["id"] != "c" || packs[1]["id"] != "b" || packs[2]["id"] != "a" {
		t.Fatalf("order %v", packs)
	}
	if packs[0]["on"] != true || packs[1]["on"] != true || packs[2]["on"] != false {
		t.Fatalf("on %v %v %v", packs[0]["on"], packs[1]["on"], packs[2]["on"])
	}
	a := packs[2]
	if a["name"] != "Pack a" || a["version"] != "1" || a["about"] != "About a" || a["scale"] != float64(2) || a["size"] != float64(12) {
		t.Fatalf("pack a: %v", a)
	}
	if got := states(a); !reflect.DeepEqual(got, map[string]string{"android": "ok"}) {
		t.Fatalf("states %v", got)
	}
}

func TestPacksListStates(t *testing.T) {
	root := newPackRoot(t)
	packSpec{id: "apple", platform: "ios", version: "1", list: packList(0), bundles: map[string]string{"aaa111": "x"}, scale: 2}.install(t, root)
	packSpec{id: "other", platform: "android", version: "1", list: packList(1), bundles: map[string]string{"aaa111": "x"}, scale: 2}.install(t, root)
	dir := androidPack("bad", map[string]string{"aaa111": "x"}).install(t, root)
	os.WriteFile(filepath.Join(dir, "pack.json"), []byte("{"), 0o644)
	gone := androidPack("gone", map[string]string{"aaa111": "x"}).install(t, root)
	os.Remove(filepath.Join(gone, "bundles", "aaa111.assetbundle"))
	got := map[string]string{}
	for _, p := range listed(t, root) {
		for platform, state := range states(p) {
			got[p["id"].(string)+"."+platform] = state
		}
	}
	want := map[string]string{"apple.ios": "wrong_platform", "other.android": "wrong_game_files", "bad.android": "broken", "gone.android": "broken"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v", got)
	}
	// A pack that cannot be read is still named, by its folder.
	for _, p := range listed(t, root) {
		if p["id"] == "bad" && p["name"] != "bad" {
			t.Fatalf("bad pack: %v", p)
		}
	}
}

func TestPacksListBothPlatformsOfOnePack(t *testing.T) {
	root := newPackRoot(t)
	iosList := packList(3)
	putList(t, root, "ios", iosList)
	androidPack("art", map[string]string{"aaa111": "android"}).install(t, root)
	packSpec{id: "art", platform: "ios", version: "1", list: iosList, bundles: map[string]string{"aaa111": "ios"}, scale: 2}.install(t, root)
	packs := listed(t, root)
	if len(packs) != 1 || !reflect.DeepEqual(states(packs[0]), map[string]string{"android": "ok", "ios": "ok"}) {
		t.Fatalf("got %v", packs)
	}
}

func TestEnableWritesEnabledJSON(t *testing.T) {
	root := newPackRoot(t)
	androidPack("a", map[string]string{"aaa111": "x"}).install(t, root)
	androidPack("b", map[string]string{"bbb222": "x"}).install(t, root)
	for _, id := range []string{"b", "a"} {
		if answer := ask(t, root, map[string]any{"op": "enable", "id": id, "on": true}); answer["ok"] != true || answer["changed"] != true {
			t.Fatalf("enable %s: %v", id, answer)
		}
	}
	if got := enabledIDs(root); !reflect.DeepEqual(got, []string{"b", "a"}) {
		t.Fatalf("enabled %v", got)
	}
	if answer := ask(t, root, map[string]any{"op": "enable", "id": "b", "on": true}); answer["ok"] != true || answer["changed"] != false {
		t.Fatalf("enable again: %v", answer)
	}
}

func TestDisableRemovesFromEnabled(t *testing.T) {
	root := newPackRoot(t)
	androidPack("a", map[string]string{"aaa111": "x"}).install(t, root)
	androidPack("b", map[string]string{"bbb222": "x"}).install(t, root)
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"a", "b"})
	if answer := ask(t, root, map[string]any{"op": "enable", "id": "a", "on": false}); answer["changed"] != true {
		t.Fatalf("got %v", answer)
	}
	if got := enabledIDs(root); !reflect.DeepEqual(got, []string{"b"}) {
		t.Fatalf("enabled %v", got)
	}
	if answer := ask(t, root, map[string]any{"op": "enable", "id": "a", "on": false}); answer["ok"] != true || answer["changed"] != false {
		t.Fatalf("off again: %v", answer)
	}
}

func TestEnableRefusesPackThatDoesNotFit(t *testing.T) {
	root := newPackRoot(t)
	packSpec{id: "other", platform: "android", version: "1", list: packList(1), bundles: map[string]string{"aaa111": "x"}, scale: 2}.install(t, root)
	if answer := ask(t, root, map[string]any{"op": "enable", "id": "other", "on": true}); errorCode(answer) != "does_not_fit" {
		t.Fatalf("got %v", answer)
	}
	if got := enabledIDs(root); len(got) != 0 {
		t.Fatalf("enabled %v", got)
	}
}

func TestAPackThatStoppedFittingCanStillBeSwitchedOff(t *testing.T) {
	root := newPackRoot(t)
	androidPack("a", map[string]string{"aaa111": "x"}).install(t, root)
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"a"})
	putList(t, root, "", packList(9)) // other game files
	if answer := ask(t, root, map[string]any{"op": "enable", "id": "a", "on": false}); answer["ok"] != true || answer["changed"] != true {
		t.Fatalf("got %v", answer)
	}
}

func TestRemoveEnabledPackForgetsThenDeletes(t *testing.T) {
	root := newPackRoot(t)
	dir := androidPack("a", map[string]string{"aaa111": "larger"}).install(t, root)
	androidPack("b", map[string]string{"bbb222": "x"}).install(t, root)
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"a", "b"})
	entry := cacheLink(t, root, "aaa111", filepath.Join(dir, "bundles", "aaa111.assetbundle"))
	answer := ask(t, root, map[string]any{"op": "remove", "id": "a"})
	if answer["ok"] != true || answer["was_on"] != true {
		t.Fatalf("got %v", answer)
	}
	if got := enabledIDs(root); !reflect.DeepEqual(got, []string{"b"}) {
		t.Fatalf("enabled %v", got)
	}
	if !missing(dir) {
		t.Fatal("the pack's folder is still there")
	}
	if !missing(entry) {
		t.Fatal("the game's cache still has an entry for the removed pack's file")
	}
}

func TestRemoveOffPack(t *testing.T) {
	root := newPackRoot(t)
	dir := androidPack("a", map[string]string{"aaa111": "larger"}).install(t, root)
	entry := cacheLink(t, root, "aaa111", filepath.Join(dir, "bundles", "aaa111.assetbundle"))
	answer := ask(t, root, map[string]any{"op": "remove", "id": "a"})
	if answer["ok"] != true || answer["was_on"] != false || !missing(dir) || !missing(entry) {
		t.Fatalf("got %v; folder gone %v, entry gone %v", answer, missing(dir), missing(entry))
	}
}

func TestRemoveBrokenPackStillForgetsItsFiles(t *testing.T) {
	root := newPackRoot(t)
	dir := androidPack("a", map[string]string{"aaa111": "larger"}).install(t, root)
	entry := cacheLink(t, root, "aaa111", filepath.Join(dir, "bundles", "aaa111.assetbundle"))
	os.WriteFile(filepath.Join(dir, "pack.json"), []byte("{"), 0o644)
	if answer := ask(t, root, map[string]any{"op": "remove", "id": "a"}); answer["ok"] != true || !missing(dir) || !missing(entry) {
		t.Fatalf("got %v; folder gone %v, entry gone %v", answer, missing(dir), missing(entry))
	}
}

func TestRemoveDeletesEveryPlatformBuild(t *testing.T) {
	root := newPackRoot(t)
	one := androidPack("art", map[string]string{"aaa111": "x"}).install(t, root)
	two := packSpec{id: "art", platform: "ios", version: "1", list: packList(0), bundles: map[string]string{"aaa111": "y"}, scale: 2}.install(t, root)
	if answer := ask(t, root, map[string]any{"op": "remove", "id": "art"}); answer["ok"] != true || !missing(one) || !missing(two) {
		t.Fatalf("got %v", answer)
	}
}

func TestUnknownOpAndPack(t *testing.T) {
	root := newPackRoot(t)
	for request, code := range map[string]string{
		`{"op":"dance"}`:                         "bad_request",
		`not json`:                               "bad_request",
		`{"op":"remove","id":"nope"}`:            "unknown_pack",
		`{"op":"enable","id":"nope","on":true}`:  "unknown_pack",
		`{"op":"remove","id":"../etc"}`:          "unknown_pack",
		`{"op":"enable","id":"nope","on":false}`: "unknown_pack",
	} {
		var answer map[string]any
		json.Unmarshal([]byte(Packs(root, request)), &answer)
		if errorCode(answer) != code {
			t.Errorf("%s: got %v, want %s", request, answer, code)
		}
	}
}

func TestListReportsMemory(t *testing.T) {
	root := newPackRoot(t)
	old := physicalMemory
	physicalMemory = func() int64 { return 3 << 30 }
	defer func() { physicalMemory = old }()
	if answer := ask(t, root, map[string]any{"op": "list"}); answer["memory"] != float64(3<<30) {
		t.Fatalf("memory %v", answer["memory"])
	}
}

func TestGameListsOnAComputer(t *testing.T) {
	root := newPackRoot(t)
	if got := gameLists(root); len(got) != 1 || got["android"] != filepath.Join(root, "assets/revisions/0/list.bin") {
		t.Fatalf("shared tree: %v", got)
	}
	putList(t, root, "android", packList(0))
	putList(t, root, "ios", packList(1))
	got := gameLists(root)
	if got["android"] != filepath.Join(root, "assets/revisions/0/android/list.bin") || got["ios"] != filepath.Join(root, "assets/revisions/0/ios/list.bin") {
		t.Fatalf("platform trees: %v", got)
	}
}

// A pack that is off is removed without sending the game to its title screen. A cached copy the list
// in force still names (another pack that is on has the same bytes) must stay whole.
func TestRemoveKeepsACachedCopyAnotherPackStillServes(t *testing.T) {
	root := newPackRoot(t)
	going := androidPack("a", map[string]string{"aaa111": "the same bytes"}).install(t, root)
	staying := androidPack("b", map[string]string{"aaa111": "the same bytes"}).install(t, root)
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"b"})
	entry := cacheLink(t, root, "aaa111", filepath.Join(going, "bundles", "aaa111.assetbundle")) // cached while "a" was on
	original, err := os.Stat(entry)
	if err != nil {
		t.Fatal(err)
	}
	info, err := os.Lstat(entry)
	if err != nil {
		t.Fatal(err)
	}
	if answer := ask(t, root, map[string]any{"op": "remove", "id": "a"}); answer["ok"] != true || answer["was_on"] != false {
		t.Fatalf("got %v", answer)
	}
	got, err := os.ReadFile(entry)
	if err != nil || string(got) != "the same bytes" {
		t.Fatalf("the cached copy reads %q, %v", got, err)
	}
	// A hard link is self-contained. Only a symbolic link needs repointing.
	want := original
	if info.Mode()&os.ModeSymlink != 0 {
		want, err = os.Stat(filepath.Join(staying, "bundles", "aaa111.assetbundle"))
		if err != nil {
			t.Fatal(err)
		}
	}
	if got, err := os.Stat(entry); err != nil || !os.SameFile(got, want) {
		t.Fatal("the cached copy no longer references the expected bundle")
	}
}

// A pack may hold a bundle unchanged: the game's cached copy of it then links to the game's own file.
func TestRemoveLeavesACachedCopyOfTheOriginal(t *testing.T) {
	root := newPackRoot(t)
	androidPack("a", map[string]string{"aaa111": "as the game has it"}).install(t, root)
	original := filepath.Join(root, "assets", "revisions", "0", "assetbundle", "one.assetbundle")
	os.MkdirAll(filepath.Dir(original), 0o755)
	os.WriteFile(original, []byte("as the game has it"), 0o644)
	entry := cacheLink(t, root, "aaa111", original)
	if answer := ask(t, root, map[string]any{"op": "remove", "id": "a"}); answer["ok"] != true {
		t.Fatalf("got %v", answer)
	}
	if got, err := os.ReadFile(entry); err != nil || string(got) != "as the game has it" {
		t.Fatalf("the cached copy of the original reads %q, %v", got, err)
	}
}

// A game that was last given a list naming a pack's files asks for them as it
// starts, before it asks for the list: the files stay until it takes another
// list (the translator deletes them then), and the pack is no longer listed.
func TestRemoveAPackTheGameHoldsKeepsItsFilesUntilTheNextList(t *testing.T) {
	root := newPackRoot(t)
	dir := androidPack("a", map[string]string{"aaa111": "larger"}).install(t, root)
	packs := filepath.Join(root, translation.TexturePacksDir)
	translation.WriteEnabled(packs, []string{"a"})
	if err := os.WriteFile(filepath.Join(packs, "held.android.json"), []byte(`{"format":1,"packs":["a"]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	entry := cacheLink(t, root, "aaa111", filepath.Join(dir, "bundles", "aaa111.assetbundle"))
	answer := ask(t, root, map[string]any{"op": "remove", "id": "a"})
	if answer["ok"] != true || answer["was_on"] != true || answer["kept"] != true {
		t.Fatalf("got %v", answer)
	}
	if got := enabledIDs(root); len(got) != 0 {
		t.Fatalf("enabled %v", got)
	}
	if missing(filepath.Join(dir, "bundles", "aaa111.assetbundle")) || missing(entry) {
		t.Fatal("the files the game's list names are gone")
	}
	if packs := listed(t, root); len(packs) != 0 {
		t.Fatalf("still listed: %v", packs)
	}
	// It is gone for the player: switching it on or removing it again finds no such pack.
	if again := ask(t, root, map[string]any{"op": "remove", "id": "a"}); again["ok"] == true {
		t.Fatalf("removed twice: %v", again)
	}
}

func TestRemoveAPackAnotherPlatformsGameHoldsDeletesThisPlatformsBuild(t *testing.T) {
	root := newPackRoot(t)
	dir := androidPack("a", map[string]string{"aaa111": "larger"}).install(t, root)
	packs := filepath.Join(root, translation.TexturePacksDir)
	if err := os.WriteFile(filepath.Join(packs, "held.ios.json"), []byte(`{"format":1,"packs":["a"]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	answer := ask(t, root, map[string]any{"op": "remove", "id": "a"})
	if answer["ok"] != true || answer["kept"] == true || !missing(dir) {
		t.Fatalf("got %v; folder gone %v", answer, missing(dir))
	}
}

// Several packs can be on; where two replace the same file the later one in
// the order is used, and "move" changes that order.
func TestMoveChangesTheOrderOfThePacksSwitchedOn(t *testing.T) {
	root := newPackRoot(t)
	for _, id := range []string{"a", "b", "c"} {
		androidPack(id, map[string]string{"aaa111": "from " + id}).install(t, root)
	}
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"a", "b", "c"})
	if answer := ask(t, root, map[string]any{"op": "move", "id": "c", "by": -1}); answer["ok"] != true || answer["changed"] != true {
		t.Fatalf("got %v", answer)
	}
	if got := enabledIDs(root); !reflect.DeepEqual(got, []string{"a", "c", "b"}) {
		t.Fatalf("enabled %v", got)
	}
	if answer := ask(t, root, map[string]any{"op": "move", "id": "a", "by": 1}); answer["changed"] != true {
		t.Fatalf("got %v", answer)
	}
	if got := enabledIDs(root); !reflect.DeepEqual(got, []string{"c", "a", "b"}) {
		t.Fatalf("enabled %v", got)
	}
	// The list is in that order, the packs that are off after them.
	var ids []string
	for _, p := range listed(t, root) {
		ids = append(ids, p["id"].(string))
	}
	if !reflect.DeepEqual(ids, []string{"c", "a", "b"}) {
		t.Fatalf("listed %v", ids)
	}
}

func TestMovePastTheEndChangesNothing(t *testing.T) {
	root := newPackRoot(t)
	for _, id := range []string{"a", "b"} {
		androidPack(id, map[string]string{"aaa111": "from " + id}).install(t, root)
	}
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"a", "b"})
	for _, move := range []map[string]any{{"op": "move", "id": "a", "by": -1}, {"op": "move", "id": "b", "by": 1}} {
		if answer := ask(t, root, move); answer["ok"] != true || answer["changed"] != false {
			t.Fatalf("%v: got %v", move, answer)
		}
	}
	if got := enabledIDs(root); !reflect.DeepEqual(got, []string{"a", "b"}) {
		t.Fatalf("enabled %v", got)
	}
}

func TestMoveIsRefusedForAPackThatIsOffOrUnknownOrAStepThatIsNotOne(t *testing.T) {
	root := newPackRoot(t)
	androidPack("a", map[string]string{"aaa111": "x"}).install(t, root)
	androidPack("b", map[string]string{"aaa111": "y"}).install(t, root)
	translation.WriteEnabled(filepath.Join(root, translation.TexturePacksDir), []string{"a"})
	for request, code := range map[string]string{
		`{"op":"move","id":"b","by":1}`:  "not_on",
		`{"op":"move","id":"zz","by":1}`: "unknown_pack",
		`{"op":"move","id":"a","by":0}`:  "bad_request",
		`{"op":"move","id":"a","by":2}`:  "bad_request",
	} {
		var answer struct {
			OK    bool `json:"ok"`
			Error struct{ Code string }
		}
		if err := json.Unmarshal([]byte(Packs(root, request)), &answer); err != nil || answer.OK || answer.Error.Code != code {
			t.Fatalf("%s: got %+v %v, want %s", request, answer, err, code)
		}
	}
}
