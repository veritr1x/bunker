package service

import (
	"crypto/md5"
	"encoding/hex"
	"os"
	"path/filepath"
	"testing"
)

// forgetFixture is a game cache (octo/) and two server folders, old and new,
// each able to hold a copy of object 02Vz10.
type forgetFixture struct {
	octo, old, new, entry, sum string
	data                       []byte
}

func newForgetFixture(t *testing.T) forgetFixture {
	t.Helper()
	root := t.TempDir()
	data := []byte("a bundle the game cached")
	sum := md5.Sum(data)
	f := forgetFixture{octo: filepath.Join(root, "octo"), old: filepath.Join(root, "server", "old"), new: filepath.Join(root, "server", "new"),
		sum: hex.EncodeToString(sum[:]), data: data}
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
	if err := symlinkRelative(target, f.entry); err != nil {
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
	repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, nil)
	if repointed != 0 || removed != 1 || !gone(f.entry) {
		t.Fatalf("repointed %d removed %d, entry gone %v", repointed, removed, gone(f.entry))
	}
}

func TestForgetRemovesABrokenLink(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, filepath.Join(f.old, "02Vz10.assetbundle")) // never written: the link leads nowhere
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, nil); removed != 1 || !gone(f.entry) {
		t.Fatalf("removed %d, entry gone %v", removed, gone(f.entry))
	}
}

func TestForgetRemovesRegularEntryWithNoKeptCopy(t *testing.T) {
	f := newForgetFixture(t)
	server := f.copyIn(t, f.old, f.data)
	if err := os.Link(server, f.entry); err != nil { // as on iOS
		t.Skip("no hard links here:", err)
	}
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, nil); removed != 1 || !gone(f.entry) {
		t.Fatalf("removed %d, entry gone %v", removed, gone(f.entry))
	}
	if got, err := os.ReadFile(server); err != nil || string(got) != string(f.data) {
		t.Fatalf("the server's copy was touched: %q %v", got, err)
	}
}

func TestForgetRepointsToKeptCopy(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	kept := f.copyIn(t, f.new, f.data)
	keep := func(objectID string) (string, string, bool) { return kept, f.sum, objectID == "02Vz10" }
	repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, keep)
	if repointed != 1 || removed != 0 {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
	if err := os.RemoveAll(f.old); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(f.entry); err != nil || string(got) != string(f.data) {
		t.Fatalf("the entry reads %q, %v", got, err)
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
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, keep); repointed != 0 || removed != 0 {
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
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, nil); removed != 1 {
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
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, keep); repointed != 0 || removed != 1 || !gone(f.entry) {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
}

func TestForgetKeptCopyThatIsGoneRemoves(t *testing.T) {
	f := newForgetFixture(t)
	f.linkTo(t, f.copyIn(t, f.old, f.data))
	keep := func(string) (string, string, bool) { return filepath.Join(f.new, "02Vz10.assetbundle"), f.sum, true } // not written
	if repointed, removed := Forget(f.octo, map[string]string{"02Vz10": f.sum}, keep); repointed != 0 || removed != 1 || !gone(f.entry) {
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
	if _, removed := Forget(f.octo, map[string]string{"02Vz10": upper}, nil); removed != 1 {
		t.Fatalf("removed %d", removed)
	}
}

func TestForgetWithoutCacheFolder(t *testing.T) {
	if repointed, removed := Forget(filepath.Join(t.TempDir(), "none"), map[string]string{"02Vz10": "00000000000000000000000000000000"}, nil); repointed != 0 || removed != 0 {
		t.Fatalf("repointed %d removed %d", repointed, removed)
	}
}
