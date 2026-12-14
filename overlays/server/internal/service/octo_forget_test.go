package service

import (
	"crypto/md5"
	"encoding/hex"
	"os"
	"path/filepath"
	"testing"

	"lunar-tear/server/internal/testlinks"
)

// forgetFixture is a game cache (octo/) and two server folders, old and new,
// each able to hold a copy of object 02Vz10.
type forgetFixture struct {
	octo, old, new, entry, sum string
	data                       []byte
	symbolic                   bool
}

func newForgetFixture(t *testing.T) forgetFixture {
	t.Helper()
	root := t.TempDir()
	data := []byte("a bundle the game cached")
	sum := md5.Sum(data)
	f := forgetFixture{octo: filepath.Join(root, "octo"), old: filepath.Join(root, "server", "old"), new: filepath.Join(root, "server", "new"),
		sum: hex.EncodeToString(sum[:]), data: data, symbolic: testlinks.Symbolic(t)}
	f.entry = filepath.Join(f.octo, "v1", "301", "7", "413032567A3130", f.sum) // hex of "A02Vz10"
	for _, dir := range []string{f.old, f.new, filepath.Dir(f.entry)} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	return f
}

// copyIn writes the bundle into a server folder and returns its path.
func (f forgetFixture) copyIn(t *testing.T, dir string, data []byte) string {
	t.Helper()
	path := filepath.Join(dir, "02Vz10.assetbundle")
	if err := os.WriteFile(path, data, 0o644); err != nil {
		t.Fatal(err)
	}
	return path
}

func (f forgetFixture) linkTo(t *testing.T, target string) {
	t.Helper()
	link := symlinkRelative
	if !f.symbolic {
		link = os.Link
	}
	if err := link(target, f.entry); err != nil {
		t.Fatal(err)
	}
}

func gone(path string) bool {
	_, err := os.Lstat(path)
	return os.IsNotExist(err)
}

func TestForgetRemovesEntryWithNoKeptCopy(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil)
	if repointed != 0 || removed != 1 || !gone(f.entry) {
		t.Fatalf("repointed %d removed %d, entry gone %v", repointed, removed, gone(f.entry))
	}
}

func TestForgetRemovesABrokenLink(t *testing.T) {
	f := newForgetFixture(t)
	server := f.copyIn(t, f.old, f.data)
	f.linkTo(t, server)
	if err := os.Remove(server); err != nil {
		t.Fatal(err)
	}
	// Only a symlink breaks when its target is unlinked. A hard link
	// still holds the original bytes and must remain readable.
	_, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil)
	if !f.symbolic {
		if b, err := os.ReadFile(f.entry); removed != 0 || err != nil || string(b) != string(f.data) {
			t.Fatalf("lost a healthy hard link: removed %d, data %q, %v", removed, b, err)
		}
	} else if removed != 1 || !gone(f.entry) {
		t.Fatalf("removed %d, entry gone %v", removed, gone(f.entry))
	}
}

func TestForgetRemovesRegularEntryWithNoKeptCopy(t *testing.T) {
	f := newForgetFixture(t)
	server := f.copyIn(t, f.old, f.data)
	if err := os.Link(server, f.entry); err != nil { // as on iOS
		t.Skip("no hard links here:", err)
	}
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil); removed != 1 || !gone(f.entry) {
		t.Fatalf("removed %d, entry gone %v", removed, gone(f.entry))
	}
	if got, err := os.ReadFile(server); err != nil || string(got) != string(f.data) {
		t.Fatalf("the server's copy was touched: %q %v", got, err)
	}
}

func TestForgetRepointsToKeptCopy(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	original, err := os.Stat(f.entry)
	if err != nil {
		t.Fatal(err)
	}
	kept := f.copyIn(t, f.new, f.data)
	keep := func(objectID string) (string, string, bool) { return kept, f.sum, objectID == "02Vz10" }
	repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, keep)
	if removed != 0 || (f.symbolic && repointed != 1) || (!f.symbolic && repointed != 0) {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
	if err := os.RemoveAll(f.old); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(f.entry); err != nil || string(got) != string(f.data) {
		t.Fatalf("the entry reads %q, %v", got, err)
	}
	if !f.symbolic {
		if got, err := os.Stat(f.entry); err != nil || !os.SameFile(got, original) {
			t.Fatal("a kept hard link was replaced")
		}
		return
	}
	if target, err := os.Readlink(f.entry); err != nil || filepath.IsAbs(target) {
		t.Fatalf("link target %q, %v", target, err)
	}
	if !sameFile(t, f.entry, kept) {
		t.Fatal("the entry is not the kept copy")
	}
}

func TestForgetLeavesARegularEntryWhenACopyIsKept(t *testing.T) {
	f := newForgetFixture(t)
	writeCached(t, f.entry, f.data) // the game's own copy
	kept := f.copyIn(t, f.new, f.data)
	keep := func(string) (string, string, bool) { return kept, f.sum, true }
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, keep); repointed != 0 || removed != 0 {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
	if got, err := os.ReadFile(f.entry); err != nil || string(got) != string(f.data) {
		t.Fatalf("the entry reads %q, %v", got, err)
	}
}

func TestForgetLeavesOtherMd5sAndObjects(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	otherSum := filepath.Join(filepath.Dir(f.entry), "00000000000000000000000000000000")
	otherObject := filepath.Join(f.octo, "v1", "301", "7", "4141414141", f.sum) // hex of "AAAAA"
	writeCached(t, otherSum, []byte("x"))
	writeCached(t, otherObject, f.data)
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil); removed != 1 {
		t.Fatalf("removed %d", removed)
	}
	if gone(otherSum) || gone(otherObject) {
		t.Fatal("an entry of another md5 or another object was removed")
	}
}

func TestForgetKeepWithAnotherMd5Removes(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	kept := f.copyIn(t, f.new, []byte("other bytes"))
	keep := func(string) (string, string, bool) { return kept, "11111111111111111111111111111111", true }
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, keep); repointed != 0 || removed != 1 || !gone(f.entry) {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
}

func TestForgetKeptCopyThatIsGoneRemoves(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	keep := func(string) (string, string, bool) { return filepath.Join(f.new, "02Vz10.assetbundle"), f.sum, true } // not written
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, keep); repointed != 0 || removed != 1 || !gone(f.entry) {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
}

func TestForgetMd5IsCaseInsensitive(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	upper := ""
	for _, c := range f.sum {
		if c >= 'a' && c <= 'f' {
			c -= 32
		}
		upper += string(c)
	}
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": upper}, f.old, nil); removed != 1 {
		t.Fatalf("removed %d", removed)
	}
}

func TestForgetWithoutCacheFolder(t *testing.T) {
	if repointed, removed := Forget(filepath.Join(t.TempDir(), "none"), map[string]string{"02Vz10": "00000000000000000000000000000000"}, "", nil); repointed != 0 || removed != 0 {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
}

// Without a kept copy, only what leads into the folder that is going is removed: an entry of the
// same object and md5 that links to another copy (the game's original, another pack's identical
// file) is one the list in force may still name, and the game is not told to look again.
func TestForgetLeavesAHealthyLinkToAnotherCopy(t *testing.T) {
	f := newForgetFixture(t)
	f.copyIn(t, f.old, f.data)
	f.linkTo(t, f.copyIn(t, f.new, f.data)) // the entry leads to a copy that stays
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil); repointed != 0 || removed != 0 {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
	if got, err := os.ReadFile(f.entry); err != nil || string(got) != string(f.data) {
		t.Fatalf("the entry reads %q, %v", got, err)
	}
}

func TestForgetLeavesTheGamesOwnCopy(t *testing.T) {
	f := newForgetFixture(t)
	f.copyIn(t, f.old, f.data)
	writeCached(t, f.entry, f.data) // a real file of the game's, not a link to the going copy
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil); removed != 0 || gone(f.entry) {
		t.Fatalf("removed %d, entry gone %v", removed, gone(f.entry))
	}
}

func TestForgetRemovesALinkIntoAPacksBundlesFolder(t *testing.T) {
	f := newForgetFixture(t)
	bundles := filepath.Join(f.old, "bundles") // a texture pack keeps its files one folder down
	os.MkdirAll(bundles, 0o755)
	f.linkTo(t, f.copyIn(t, bundles, f.data))
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, f.old, nil); removed != 1 || !gone(f.entry) {
		t.Fatalf("removed %d, entry gone %v", removed, gone(f.entry))
	}
}
