package mobile

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"sort"
	"strconv"
	"sync"
	"testing"
	"time"

	"lunar-tear/server/internal/translation"
)

// zipSpec is a pack zip to write: the pack, and what is wrong with it.
type zipSpec struct {
	pack    packSpec
	index   []byte            // pack.json's bytes; nil: the pack's own
	noIndex bool              // leave pack.json out
	skip    map[string]bool   // bundles of the index left out of the zip
	content map[string]string // bundle bytes that differ from the index's
	extra   map[string]string // other entries
	deflate bool
}

func threeBundles() map[string]string {
	return map[string]string{"aaa111": "first bundle", "bbb222": "second bundle, longer", "ccc333": "third"}
}

// makeZip writes the zip beside the asset root and returns its path.
func makeZip(t *testing.T, id string, opts ...func(*zipSpec)) string {
	t.Helper()
	spec := zipSpec{pack: androidPack(id, threeBundles())}
	for _, opt := range opts {
		opt(&spec)
	}
	path := filepath.Join(t.TempDir(), id+".zip")
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	w := zip.NewWriter(f)
	method := zip.Store
	if spec.deflate {
		method = zip.Deflate
	}
	add := func(name, content string) {
		e, err := w.CreateHeader(&zip.FileHeader{Name: name, Method: method})
		if err != nil {
			t.Fatal(err)
		}
		e.Write([]byte(content))
	}
	if !spec.noIndex {
		index := spec.index
		if index == nil {
			index = spec.pack.index()
		}
		add("pack.json", string(index))
	}
	ids := make([]string, 0, len(spec.pack.bundles))
	for id := range spec.pack.bundles {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		if spec.skip[id] {
			continue
		}
		content := spec.pack.bundles[id]
		if other, ok := spec.content[id]; ok {
			content = other
		}
		add("bundles/"+id+".assetbundle", content)
	}
	for name, content := range spec.extra {
		add(name, content)
	}
	if err := w.Close(); err != nil {
		t.Fatal(err)
	}
	f.Close()
	return path
}

// waitImport polls "progress" until the import ends and returns the last answer.
func waitImport(t *testing.T, assetRoot string) map[string]any {
	t.Helper()
	for i := 0; i < 500; i++ {
		p := ask(t, assetRoot, map[string]any{"op": "progress"})
		if p["running"] == false {
			return p
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("the import did not end")
	return nil
}

func importFault(progress map[string]any) string {
	e, _ := progress["error"].(map[string]any)
	code, _ := e["code"].(string)
	return code
}

func addFile(t *testing.T, assetRoot, path string) map[string]any {
	t.Helper()
	if answer := ask(t, assetRoot, map[string]any{"op": "add_file", "path": path}); answer["ok"] != true {
		t.Fatalf("add_file: %v", answer)
	}
	return waitImport(t, assetRoot)
}

func packsFolder(assetRoot string) string {
	return filepath.Join(assetRoot, translation.TexturePacksDir)
}

// nothingInstalled reports that the packs' folder holds no pack and nothing staged.
func nothingInstalled(t *testing.T, assetRoot string) bool {
	t.Helper()
	entries, _ := os.ReadDir(packsFolder(assetRoot))
	for _, e := range entries {
		if e.Name() != ".import" {
			return false
		}
		if staged, _ := os.ReadDir(filepath.Join(packsFolder(assetRoot), ".import")); len(staged) != 0 {
			return false
		}
	}
	return true
}

func TestAddFileInstallsPack(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	progress := addFile(t, root, makeZip(t, "art"))
	if progress["finished"] != true || progress["error"] != nil {
		t.Fatalf("progress %v", progress)
	}
	if progress["done"] != progress["total"] || progress["total"] != float64(len("first bundle")+len("second bundle, longer")+len("third")) {
		t.Fatalf("progress %v", progress)
	}
	dir := filepath.Join(packsFolder(root), "art.android")
	p, err := translation.LoadTexturePack(dir)
	if err != nil || len(p.Bundles) != 3 {
		t.Fatalf("installed pack: %v, %v", p, err)
	}
	for id, content := range threeBundles() {
		if got, _ := os.ReadFile(p.BundlePath(id)); string(got) != content {
			t.Fatalf("%s holds %q", id, got)
		}
	}
	packs := listed(t, root)
	if len(packs) != 1 || packs[0]["on"] != false || !reflect.DeepEqual(states(packs[0]), map[string]string{"android": "ok"}) {
		t.Fatalf("listed %v", packs)
	}
	if staged, _ := os.ReadDir(filepath.Join(packsFolder(root), ".import")); len(staged) != 0 {
		t.Fatalf("staged files left: %v", staged)
	}
}

func TestAddFileWaitsForOpenStagedBundle(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("only Windows blocks moving the pack while a bundle is open")
	}
	plenty(t)
	root := newPackRoot(t)
	archive := makeZip(t, "art")
	// A resumed import can have a complete bundle still open in an indexer.
	dir := filepath.Join(packsFolder(root), stageDir, "art.android", "bundles")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "aaa111.assetbundle")
	if err := os.WriteFile(path, []byte(threeBundles()["aaa111"]), 0o644); err != nil {
		t.Fatal(err)
	}
	held, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	released := make(chan struct{})
	time.AfterFunc(300*time.Millisecond, func() {
		held.Close()
		close(released)
	})
	t.Cleanup(func() { <-released })
	progress := addFile(t, root, archive)
	if progress["finished"] != true || progress["error"] != nil {
		t.Fatalf("install with an open bundle: %v", progress)
	}
	if _, err := translation.LoadTexturePack(filepath.Join(packsFolder(root), "art.android")); err != nil {
		t.Fatal(err)
	}
}

func TestAddFileDeflated(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	if progress := addFile(t, root, makeZip(t, "art", func(z *zipSpec) { z.deflate = true })); progress["finished"] != true {
		t.Fatalf("progress %v", progress)
	}
}

func TestAddFileDeletesUploadWhenAsked(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	good, bad := makeZip(t, "art"), makeZip(t, "bad", func(z *zipSpec) { z.noIndex = true })
	for _, path := range []string{good, bad} {
		ask(t, root, map[string]any{"op": "add_file", "path": path, "delete": true})
		waitImport(t, root)
		if !missing(path) {
			t.Fatalf("%s is still there", path)
		}
	}
	kept := makeZip(t, "kept")
	addFile(t, root, kept)
	if missing(kept) {
		t.Fatal("a file that was not to be deleted is gone")
	}
}

func TestAddLinkInstallsPack(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	if answer := ask(t, root, map[string]any{"op": "add_link", "url": serveFile(t, makeZip(t, "art"))}); answer["ok"] != true {
		t.Fatalf("add_link: %v", answer)
	}
	if progress := waitImport(t, root); progress["finished"] != true || progress["error"] != nil {
		t.Fatalf("progress %v", progress)
	}
	if _, err := translation.LoadTexturePack(filepath.Join(packsFolder(root), "art.android")); err != nil {
		t.Fatal(err)
	}
}

func TestAddLinkRefusesWhatIsNotALink(t *testing.T) {
	root := newPackRoot(t)
	if answer := ask(t, root, map[string]any{"op": "add_link", "url": "not a link"}); errorCode(answer) != "not_a_link" {
		t.Fatalf("got %v", answer)
	}
}

func TestRefusesBadArchives(t *testing.T) {
	plenty(t)
	text := filepath.Join(t.TempDir(), "notes.zip")
	os.WriteFile(text, []byte("these are not the bytes of a zip"), 0o644)
	edited := func(edit func(*packSpec)) func(*zipSpec) {
		return func(z *zipSpec) {
			changed := z.pack
			edit(&changed)
			z.index = changed.index()
		}
	}
	cases := map[string]struct {
		path func(t *testing.T) string
		code string
	}{
		"not a zip":    {func(*testing.T) string { return text }, "not_zip"},
		"no pack.json": {func(t *testing.T) string { return makeZip(t, "art", func(z *zipSpec) { z.noIndex = true }) }, "no_index"},
		"format 2": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.index = []byte(`{"format":2}`) })
		}, "unsupported_format"},
		"index not json": {func(t *testing.T) string { return makeZip(t, "art", func(z *zipSpec) { z.index = []byte("{") }) }, "bad_index"},
		"extra file": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.extra = map[string]string{"readme.txt": "hello"} })
		}, "stray_file"},
		"name with ..": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.extra = map[string]string{"bundles/../x.assetbundle": "x"} })
		}, "stray_file"},
		"a bundle the index does not name": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.extra = map[string]string{"bundles/zzz999.assetbundle": "x"} })
		}, "stray_file"},
		"bundle missing": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.skip = map[string]bool{"bbb222": true} })
		}, "missing_file"},
		"md5 lies": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.content = map[string]string{"bbb222": "SECOND BUNDLE, LONGER"} }) // the same length
		}, "bad_file"},
		"size lies": {func(t *testing.T) string {
			return makeZip(t, "art", func(z *zipSpec) { z.content = map[string]string{"bbb222": "short"} })
		}, "bad_file"},
		"other game files": {func(t *testing.T) string {
			return makeZip(t, "art", edited(func(p *packSpec) { p.list = packList(4) }))
		}, "wrong_game_files"},
		"ios pack, android only": {func(t *testing.T) string {
			return makeZip(t, "art", edited(func(p *packSpec) { p.platform = "ios" }))
		}, "wrong_platform"},
	}
	for name, c := range cases {
		root := newPackRoot(t)
		progress := addFile(t, root, c.path(t))
		if importFault(progress) != c.code || progress["finished"] == true {
			t.Errorf("%s: got %v, want %s", name, progress, c.code)
		}
		if !nothingInstalled(t, root) {
			t.Errorf("%s: something was left in the packs' folder", name)
		}
	}
}

// wroteBundles records the bundles an import wrote, in order.
func wroteBundles(t *testing.T) *[]string {
	t.Helper()
	var mu sync.Mutex
	wrote := &[]string{}
	old := afterPackBundle
	afterPackBundle = func(id string) {
		mu.Lock()
		*wrote = append(*wrote, id)
		mu.Unlock()
		if old != nil {
			old(id)
		}
	}
	t.Cleanup(func() { afterPackBundle = old })
	return wrote
}

func TestRefusedFromIndexBeforeBundlesAreRead(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	wrote := wroteBundles(t)
	link := serveFile(t, makeZip(t, "art", func(z *zipSpec) {
		changed := z.pack
		changed.list = packList(4)
		z.index = changed.index()
	}))
	ask(t, root, map[string]any{"op": "add_link", "url": link})
	if progress := waitImport(t, root); importFault(progress) != "wrong_game_files" {
		t.Fatalf("progress %v", progress)
	}
	if len(*wrote) != 0 || !nothingInstalled(t, root) {
		t.Fatalf("bundles were written before the refusal: %v", *wrote)
	}
}

func TestRefusesWhenInstalledAndOn(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	dir := androidPack("art", map[string]string{"aaa111": "installed"}).install(t, root)
	translation.WriteEnabled(packsFolder(root), []string{"art"})
	if progress := addFile(t, root, makeZip(t, "art")); importFault(progress) != "enabled" {
		t.Fatalf("progress %v", progress)
	}
	if got, _ := os.ReadFile(filepath.Join(dir, "bundles", "aaa111.assetbundle")); string(got) != "installed" {
		t.Fatalf("the installed pack was touched: %q", got)
	}
}

func TestReplacesInstalledPackThatIsOff(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	old := packSpec{id: "art", platform: "android", version: "1", list: packList(0), bundles: map[string]string{"aaa111": "the old first bundle"}, scale: 2}
	dir := old.install(t, root)
	entry := cacheLink(t, root, "aaa111", filepath.Join(dir, "bundles", "aaa111.assetbundle"))
	progress := addFile(t, root, makeZip(t, "art", func(z *zipSpec) { z.pack.version = "2" }))
	if progress["finished"] != true {
		t.Fatalf("progress %v", progress)
	}
	p, err := translation.LoadTexturePack(dir)
	if err != nil || p.Version != "2" || len(p.Bundles) != 3 {
		t.Fatalf("installed %+v, %v", p, err)
	}
	if !missing(entry) {
		t.Fatal("the game's cache still has the replaced pack's file")
	}
}

// An index whose sizes add up past what a number holds made the space check pass (2^62 + 2^62 + 2^63
// is 0) and the import write until the zip ran out.
func TestSizesThatOverflowAreRefusedBeforeAnythingIsWritten(t *testing.T) {
	root := newPackRoot(t)
	old := freeSpace
	freeSpace = func(string) (int64, error) { return spaceMargin + 10, nil }
	t.Cleanup(func() { freeSpace = old })
	wrote := wroteBundles(t)
	huge := map[string]uint64{"aaa111": 1 << 62, "bbb222": 1 << 62, "ccc333": 1 << 63}
	index := func(z *zipSpec) {
		var m map[string]any
		json.Unmarshal(z.pack.index(), &m)
		for id, size := range huge {
			m["bundles"].(map[string]any)[id].(map[string]any)["size"] = size
		}
		z.index, _ = json.Marshal(m)
	}
	progress := addFile(t, root, makeZip(t, "art", index))
	if importFault(progress) != "bad_index" {
		t.Fatalf("progress %v", progress)
	}
	if len(*wrote) != 0 || !nothingInstalled(t, root) {
		t.Fatalf("written before the refusal: %v", *wrote)
	}
}

func TestNoSpace(t *testing.T) {
	root := newPackRoot(t)
	old := freeSpace
	freeSpace = func(string) (int64, error) { return 10, nil }
	t.Cleanup(func() { freeSpace = old })
	progress := addFile(t, root, makeZip(t, "art"))
	if importFault(progress) != "no_space" {
		t.Fatalf("progress %v", progress)
	}
	size := int64(len("first bundle") + len("second bundle, longer") + len("third"))
	want := strconv.FormatInt(size+spaceMargin-10, 10)
	if detail := progress["error"].(map[string]any)["detail"]; detail != want {
		t.Fatalf("missing %v, want %s", detail, want)
	}
	if !nothingInstalled(t, root) {
		t.Fatal("something was left")
	}
}

func TestCancelLeavesNothingInstalled(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	old := afterPackBundle
	afterPackBundle = func(string) { ask(t, root, map[string]any{"op": "cancel"}) }
	t.Cleanup(func() { afterPackBundle = old })
	progress := addFile(t, root, makeZip(t, "art"))
	if importFault(progress) != "cancelled" || progress["finished"] == true {
		t.Fatalf("progress %v", progress)
	}
	if !missing(filepath.Join(packsFolder(root), "art.android")) {
		t.Fatal("a cancelled pack was installed")
	}
	if len(listed(t, root)) != 0 {
		t.Fatal("a cancelled pack is listed")
	}
}

// A file import that is cancelled keeps nothing: its upload is gone, so there is nothing to carry on from.
func TestCancelOfAFileImportLeavesNoStage(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	old := afterPackBundle
	afterPackBundle = func(string) { ask(t, root, map[string]any{"op": "cancel"}) }
	t.Cleanup(func() { afterPackBundle = old })
	if progress := addFile(t, root, makeZip(t, "art")); importFault(progress) != "cancelled" {
		t.Fatalf("progress %v", progress)
	}
	if !nothingInstalled(t, root) {
		t.Fatal("a cancelled file import left its files staged")
	}
	if staged := ask(t, root, map[string]any{"op": "list"})["staged"]; staged != nil {
		t.Fatalf("staged %v", staged)
	}
}

// A link import that stopped keeps its finished files to carry on from. The page can show them and discard them.
func TestAnUnfinishedLinkImportIsListedAndCanBeDiscarded(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	old := afterPackBundle
	afterPackBundle = func(id string) {
		if id == "aaa111" {
			ask(t, root, map[string]any{"op": "cancel"})
		}
	}
	t.Cleanup(func() { afterPackBundle = old })
	ask(t, root, map[string]any{"op": "add_link", "url": serveFile(t, makeZip(t, "art"))})
	if progress := waitImport(t, root); importFault(progress) != "cancelled" {
		t.Fatalf("progress %v", progress)
	}
	staged, _ := ask(t, root, map[string]any{"op": "list"})["staged"].(map[string]any)
	if staged == nil || staged["id"] != "art" || staged["size"] != float64(len("first bundle")) {
		t.Fatalf("staged %v", staged)
	}
	if answer := ask(t, root, map[string]any{"op": "discard"}); answer["ok"] != true {
		t.Fatalf("discard: %v", answer)
	}
	if staged := ask(t, root, map[string]any{"op": "list"})["staged"]; staged != nil || !nothingInstalled(t, root) {
		t.Fatalf("after discard: staged %v", staged)
	}
}

func TestDiscardWhileAnImportRunsIsBusy(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	release := make(chan struct{})
	old := afterPackBundle
	afterPackBundle = func(string) { <-release }
	t.Cleanup(func() { afterPackBundle = old })
	ask(t, root, map[string]any{"op": "add_file", "path": makeZip(t, "art")})
	for i := 0; i < 500 && ask(t, root, map[string]any{"op": "progress"})["id"] != "art"; i++ {
		time.Sleep(5 * time.Millisecond)
	}
	if code := errorCode(ask(t, root, map[string]any{"op": "discard"})); code != "busy" {
		t.Fatalf("discard: %s", code)
	}
	if staged := ask(t, root, map[string]any{"op": "list"})["staged"]; staged != nil {
		t.Fatalf("the running import is listed as unfinished: %v", staged)
	}
	close(release)
	waitImport(t, root)
}

func TestLinkImportResumes(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	link := serveFile(t, makeZip(t, "art"))
	wrote := wroteBundles(t)
	inner := afterPackBundle
	afterPackBundle = func(id string) {
		inner(id)
		if id == "aaa111" {
			ask(t, root, map[string]any{"op": "cancel"})
		}
	}
	ask(t, root, map[string]any{"op": "add_link", "url": link})
	if progress := waitImport(t, root); importFault(progress) != "cancelled" {
		t.Fatalf("first run: %v", progress)
	}
	if !reflect.DeepEqual(*wrote, []string{"aaa111"}) {
		t.Fatalf("first run wrote %v", *wrote)
	}
	afterPackBundle = inner
	*wrote = nil
	ask(t, root, map[string]any{"op": "add_link", "url": link})
	progress := waitImport(t, root)
	if progress["finished"] != true || progress["done"] != progress["total"] {
		t.Fatalf("second run: %v", progress)
	}
	if !reflect.DeepEqual(*wrote, []string{"bbb222", "ccc333"}) {
		t.Fatalf("second run wrote %v: the finished file was fetched again", *wrote)
	}
	if _, err := translation.LoadTexturePack(filepath.Join(packsFolder(root), "art.android")); err != nil {
		t.Fatal(err)
	}
}

func TestAStageOfAnotherPackIsCleared(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	stale := filepath.Join(packsFolder(root), ".import", "other.android", "bundles")
	os.MkdirAll(stale, 0o755)
	os.WriteFile(filepath.Join(stale, "aaa111.assetbundle"), []byte("left over"), 0o644)
	if progress := addFile(t, root, makeZip(t, "art")); progress["finished"] != true {
		t.Fatalf("progress %v", progress)
	}
	if !missing(filepath.Dir(stale)) {
		t.Fatal("another pack's stage is still there")
	}
}

func TestSecondAddWhileOneRunsIsBusy(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	release := make(chan struct{})
	old := afterPackBundle
	afterPackBundle = func(string) { <-release }
	t.Cleanup(func() { afterPackBundle = old })
	if answer := ask(t, root, map[string]any{"op": "add_file", "path": makeZip(t, "art")}); answer["ok"] != true {
		t.Fatalf("first: %v", answer)
	}
	if answer := ask(t, root, map[string]any{"op": "add_file", "path": makeZip(t, "more")}); errorCode(answer) != "busy" {
		t.Fatalf("second: %v", answer)
	}
	for _, op := range []map[string]any{{"op": "remove", "id": "art"}, {"op": "enable", "id": "art", "on": true}} {
		// Not installed yet: unknown. Once a build of it is there and it is being replaced: busy.
		if code := errorCode(ask(t, root, op)); code != "unknown_pack" {
			t.Fatalf("%v: %s", op, code)
		}
	}
	close(release)
	if progress := waitImport(t, root); progress["finished"] != true {
		t.Fatalf("progress %v", progress)
	}
}

func TestRemoveWhileItsReplacementRunsIsBusy(t *testing.T) {
	plenty(t)
	root := newPackRoot(t)
	androidPack("art", map[string]string{"aaa111": "installed"}).install(t, root)
	release := make(chan struct{})
	old := afterPackBundle
	afterPackBundle = func(string) { <-release }
	t.Cleanup(func() { afterPackBundle = old })
	ask(t, root, map[string]any{"op": "add_file", "path": makeZip(t, "art")})
	for i := 0; i < 500 && ask(t, root, map[string]any{"op": "progress"})["id"] != "art"; i++ {
		time.Sleep(5 * time.Millisecond)
	}
	if code := errorCode(ask(t, root, map[string]any{"op": "remove", "id": "art"})); code != "busy" {
		t.Fatalf("remove: %s", code)
	}
	if code := errorCode(ask(t, root, map[string]any{"op": "enable", "id": "art", "on": true})); code != "busy" {
		t.Fatalf("enable: %s", code)
	}
	close(release)
	waitImport(t, root)
}

func TestAddWhileGameFilesImportRunsIsBusy(t *testing.T) {
	root := newPackRoot(t)
	importRunning.Store(true)
	defer importRunning.Store(false)
	if answer := ask(t, root, map[string]any{"op": "add_file", "path": makeZip(t, "art")}); errorCode(answer) != "busy" {
		t.Fatalf("got %v", answer)
	}
}

func TestGameFilesImportUnchanged(t *testing.T) {
	plenty(t)
	archive := filepath.Join(t.TempDir(), "dump.zip")
	writeZip(t, archive, map[string]string{"revisions/0/list.bin": "list", "revisions/0/assetbundle/a.assetbundle": "a"})
	stage := filepath.Join(t.TempDir(), "stage")
	if e := ImportArchive(archive, stage); e != "" {
		t.Fatal(e)
	}
	if importRunning.Load() {
		t.Fatal("the game-files import is still marked as running")
	}
	if got, _ := os.ReadFile(filepath.Join(stage, "revisions/0/list.bin")); string(got) != "list" {
		t.Fatalf("list %q", got)
	}
}

// resetPackImport forgets how the last import ended.
func resetPackImport() {
	packJob.mu.Lock()
	defer packJob.mu.Unlock()
	packJob.running, packJob.id, packJob.name, packJob.finished, packJob.fault = false, "", "", false, nil
	packJob.done.Store(0)
	packJob.total.Store(0)
	packJob.cancelled.Store(false)
}

func TestProgressBeforeAnyImport(t *testing.T) {
	root := newPackRoot(t)
	// Fresh state: this test must not depend on another's import.
	resetPackImport()
	p := ask(t, root, map[string]any{"op": "progress"})
	if p["running"] != false || p["finished"] != false || p["error"] != nil {
		t.Fatalf("got %v", p)
	}
}
