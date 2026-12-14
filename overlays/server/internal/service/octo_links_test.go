package service

import (
	"bytes"
	"crypto/md5"
	"encoding/hex"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"lunar-tear/server/internal/testlinks"
)

// newLinkFixture makes a server copy of one asset bundle and an OctoLinks
// whose lookup returns it. It returns the links and the cache entry's path.
func newLinkFixture(t *testing.T, data []byte) (*OctoLinks, string, string) {
	t.Helper()
	root := t.TempDir()
	sum := md5.Sum(data)
	md5Hex := hex.EncodeToString(sum[:])
	server := filepath.Join(root, "server", "assets", "revisions", "0", "assetbundle", "a.assetbundle")
	if err := os.MkdirAll(filepath.Dir(server), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(server, data, 0o644); err != nil {
		t.Fatal(err)
	}
	links := NewOctoLinks(filepath.Join(root, "octo"), filepath.Join(root, "server"), "android")
	links.find = func(objectId, assetType string) []assetCandidate {
		if objectId != "02Vz10" || assetType != "assetbundle" {
			return nil
		}
		return []assetCandidate{{Path: server, Revision: "0", ExpectedMD5: md5Hex}}
	}
	// Cache folder: hex of "A" + object id, in bucket 7 of app 301.
	cached := filepath.Join(root, "octo", "v1", "301", "7", "413032567A3130", md5Hex)
	return links, server, cached
}

func writeCached(t *testing.T, path string, data []byte) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, 0o644); err != nil {
		t.Fatal(err)
	}
}

func sameFile(t *testing.T, a, b string) bool {
	t.Helper()
	ai, err := os.Stat(a)
	if err != nil {
		return false
	}
	bi, err := os.Stat(b)
	if err != nil {
		t.Fatal(err)
	}
	return os.SameFile(ai, bi)
}

func TestOctoLinksSweepLinksMatchingFiles(t *testing.T) {
	data := []byte("asset bundle bytes")
	links, server, cached := newLinkFixture(t, data)
	writeCached(t, cached, data)
	other := filepath.Join(filepath.Dir(cached), "00000000000000000000000000000000")
	writeCached(t, other, []byte("not the server's file"))

	links.Sweep()

	if !sameFile(t, cached, server) {
		t.Fatal("cached copy was not linked to the server's file")
	}
	if sameFile(t, other, server) {
		t.Fatal("a file with another md5 was linked")
	}
	if got, _ := os.ReadFile(server); string(got) != string(data) {
		t.Fatalf("server file changed: %q", got)
	}
}

// A translated download (another md5 than the list's original) links to the
// translation's copy that served it.
func TestOctoLinksLinksTranslatedCopies(t *testing.T) {
	links, _, cached := newLinkFixture(t, []byte("english bundle"))
	translated := []byte("translated bundle")
	sum := md5.Sum(translated)
	translatedMD5 := hex.EncodeToString(sum[:])
	copyPath := filepath.Join(t.TempDir(), "translation", "02Vz10.assetbundle")
	writeCached(t, copyPath, translated)
	links.AlsoLink(func(objectId string) (string, string, bool) {
		return copyPath, translatedMD5, objectId == "02Vz10"
	})
	entry := filepath.Join(filepath.Dir(cached), translatedMD5)
	writeCached(t, entry, translated)

	links.Sweep()

	if !sameFile(t, entry, copyPath) {
		t.Fatal("translated download was not linked to the translation's copy")
	}
}

func TestOctoLinksSkipsIncompleteDownload(t *testing.T) {
	data := []byte("asset bundle bytes")
	links, server, cached := newLinkFixture(t, data)
	writeCached(t, cached, data[:5])

	links.Sweep()

	if sameFile(t, cached, server) {
		t.Fatal("a partly written file was linked")
	}
}

func TestOctoLinksUnlinksBeforeServingAgain(t *testing.T) {
	data := []byte("asset bundle bytes")
	links, server, cached := newLinkFixture(t, data)
	writeCached(t, cached, data)
	links.Sweep()
	if !sameFile(t, cached, server) {
		t.Fatal("setup: not linked")
	}

	// The game downloads the file again and rewrites its cache entry in place.
	handler := links.Wrap(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if _, err := os.Stat(cached); !os.IsNotExist(err) {
			t.Error("cache entry still present while the file is served")
		}
		w.Write(data)
	}))
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest("GET", "/resource-bundle-server/unso-300116832-assetbundle/02Vz10", nil))
	f, err := os.OpenFile(cached, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	f.Write([]byte("torn"))
	f.Close()
	if got, _ := os.ReadFile(server); string(got) != string(data) {
		t.Fatalf("rewriting the cache entry changed the server's file: %q", got)
	}

	// Once the game has saved the whole download, it is linked again.
	writeCached(t, cached, data)
	deadline := time.Now().Add(20 * time.Second)
	for !sameFile(t, cached, server) {
		if time.Now().After(deadline) {
			t.Fatal("the new download was not linked")
		}
		time.Sleep(50 * time.Millisecond)
	}
}

func TestOctoLinksIgnoresOtherRequests(t *testing.T) {
	links, _, _ := newLinkFixture(t, []byte("x"))
	served := false
	links.Wrap(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { served = true })).
		ServeHTTP(httptest.NewRecorder(), httptest.NewRequest("GET", "/v2/pub/a/301/v/300116832/list/0", nil))
	if !served {
		t.Fatal("request was not passed on")
	}
}

func TestOctoLinksSymbolicWhenHardLinksRefused(t *testing.T) {
	data := bytes.Repeat([]byte("asset bundle bytes "), 400)
	links, server, cached := newLinkFixture(t, data)
	symbolic := testlinks.Symbolic(t)
	links.symbolic = true // as on Android, where SELinux refuses hard links
	writeCached(t, cached, data)

	links.Sweep()

	info, err := os.Lstat(cached)
	if symbolic {
		if err != nil || info.Mode()&os.ModeSymlink == 0 || !sameFile(t, cached, server) {
			t.Fatal("cached copy was not replaced with a symbolic link to the server's file")
		}
	} else {
		// Neither link type is available. Keep the download and stop
		// trying, without ever letting an overwrite reach the server.
		if err != nil || !info.Mode().IsRegular() || !links.disabled() || sameFile(t, cached, server) {
			t.Fatal("did not disable linking and retain an independent download")
		}
		if got, err := os.ReadFile(cached); err != nil || !bytes.Equal(got, data) {
			t.Fatalf("lost cached bytes: %v", err)
		}
	}
	links.Wrap(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.Write(data) })).
		ServeHTTP(httptest.NewRecorder(), httptest.NewRequest("GET", "/resource-bundle-server/unso-300116832-assetbundle/02Vz10", nil))
	if err := os.WriteFile(cached, []byte("torn"), 0o644); err != nil {
		t.Fatal(err)
	}
	if got, _ := os.ReadFile(server); string(got) != string(data) {
		t.Fatalf("rewriting the cache entry changed the server's file: %q", got)
	}
}

func TestOctoLinksMovieNames(t *testing.T) {
	if sum, ok := cacheSum("2ea6a4b003245d340a405318ed666970.mp4"); !ok || sum != "2ea6a4b003245d340a405318ed666970" {
		t.Fatalf("movie name: %q %v", sum, ok)
	}
	for _, name := range []string{".meta", "2ea6a4b0.mp4", "2ea6a4b003245d340a405318ed666970.link"[:10]} {
		if _, ok := cacheSum(name); ok {
			t.Fatalf("%q read as a cache file", name)
		}
	}
}

func TestOctoLinksLeavesSmallFilesWhenSymbolic(t *testing.T) {
	data := []byte("small text bundle")
	links, _, cached := newLinkFixture(t, data)
	links.symbolic = true
	writeCached(t, cached, data)

	links.Sweep()

	if info, err := os.Lstat(cached); err != nil || !info.Mode().IsRegular() {
		t.Fatal("a file smaller than a symbolic link was replaced")
	}
}

func TestOctoLinksSymbolicLinksAreRelative(t *testing.T) {
	data := bytes.Repeat([]byte("asset bundle bytes "), 400)
	links, server, cached := newLinkFixture(t, data)
	name, err := linkTarget(server, cached)
	if err != nil || filepath.IsAbs(name) || filepath.Join(filepath.Dir(cached), name) != server {
		t.Fatalf("invalid relative target %q: %v", name, err)
	}
	links.symbolic = testlinks.Symbolic(t)
	writeCached(t, cached, data)

	links.Sweep()

	if !sameFile(t, cached, server) {
		t.Fatal("cache entry points to the wrong file")
	}
	if links.symbolic {
		if target, err := os.Readlink(cached); err != nil || target != name {
			t.Fatalf("link %q %v", target, err)
		}
	}
}

func TestOctoLinksRepairsLinksIntoAMovedFolder(t *testing.T) {
	data := bytes.Repeat([]byte("asset bundle bytes "), 400)
	links, server, cached := newLinkFixture(t, data)
	// iOS moved the app's data folder: the old absolute link points nowhere.
	if err := os.MkdirAll(filepath.Dir(cached), 0o755); err != nil {
		t.Fatal(err)
	}
	symbolic := testlinks.Symbolic(t)
	if symbolic {
		if err := os.Symlink(filepath.Join(t.TempDir(), "OLD", "server", "a.assetbundle"), cached); err != nil {
			t.Fatal(err)
		}
	} else {
		// A hard link moves with the folder without needing a repair.
		old := server + ".old"
		writeCached(t, old, data)
		if err := os.Link(old, cached); err != nil {
			t.Fatal(err)
		}
		if err := os.Rename(old, server); err != nil {
			t.Fatal(err)
		}
	}

	links.Sweep()

	if !sameFile(t, cached, server) {
		t.Fatal("moved cache entry does not lead to the server copy")
	}
	if symbolic {
		if target, err := os.Readlink(cached); err != nil || filepath.IsAbs(target) {
			t.Fatalf("broken link not repaired: %q %v", target, err)
		}
	}
}

func TestOctoLinksUnlinksBrokenLinkBeforeServing(t *testing.T) {
	data := []byte("asset bundle bytes")
	links, server, cached := newLinkFixture(t, data)
	if err := os.MkdirAll(filepath.Dir(cached), 0o755); err != nil {
		t.Fatal(err)
	}
	if testlinks.Symbolic(t) {
		links.find = func(string, string) []assetCandidate { return nil } // no server copy to repair with
		if err := os.Symlink(filepath.Join(t.TempDir(), "nowhere", "a.assetbundle"), cached); err != nil {
			t.Fatal(err)
		}
	} else if err := os.Link(server, cached); err != nil {
		t.Fatal(err)
	}
	links.Wrap(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if _, err := os.Lstat(cached); !os.IsNotExist(err) {
			t.Error("broken link still present while the file is served")
		}
		w.Write(data)
	})).ServeHTTP(httptest.NewRecorder(), httptest.NewRequest("GET", "/resource-bundle-server/unso-300116832-assetbundle/02Vz10", nil))
}

// newMovieFixture is newLinkFixture for a movie (a "resources" file) on the
// given platform: the server's copy, the links, and the cache entry's path.
func newMovieFixture(t *testing.T, platform string, data []byte) (*OctoLinks, string, string) {
	t.Helper()
	root := t.TempDir()
	sum := md5.Sum(data)
	md5Hex := hex.EncodeToString(sum[:])
	server := filepath.Join(root, "server", "assets", "revisions", "0", "resources", "mm01010701.mp4")
	if err := os.MkdirAll(filepath.Dir(server), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(server, data, 0o644); err != nil {
		t.Fatal(err)
	}
	links := NewOctoLinks(filepath.Join(root, "octo"), filepath.Join(root, "server"), platform)
	links.find = func(objectId, assetType string) []assetCandidate {
		if objectId != "nWEidv" || assetType != "resources" {
			return nil
		}
		return []assetCandidate{{Path: server, Revision: "0", ExpectedMD5: md5Hex}}
	}
	// Cache folder: hex of "R" + object id, in bucket 6 of app 201 (the Japanese game).
	cached := filepath.Join(root, "octo", "v1", "201", "6", "526E5745696476", md5Hex+".mp4")
	return links, server, cached
}

// On iOS with symbolic links (game files used in place from another app's
// folder), the system's player cannot open a movie through a link: the
// Japanese game waited on a black screen at the opening's scene 7 movie.
func TestOctoLinksKeepsMoviesRealOnIOSWhenSymbolic(t *testing.T) {
	data := bytes.Repeat([]byte("movie bytes "), 800)
	links, _, cached := newMovieFixture(t, "ios", data)
	links.symbolic = true
	writeCached(t, cached, data)

	links.Sweep()

	if info, err := os.Lstat(cached); err != nil || !info.Mode().IsRegular() {
		t.Fatal("a movie became a symbolic link on iOS")
	}
	if links.disabled() {
		t.Fatal("keeping a movie real turned the links off")
	}
}

// Hard links refused on the first movie: no symbolic link either, and links
// stay on (symbolic) for the asset bundles.
func TestOctoLinksFirstRefusalOnAMovieKeepsItReal(t *testing.T) {
	data := bytes.Repeat([]byte("movie bytes "), 800)
	links, server, cached := newMovieFixture(t, "ios", data)
	writeCached(t, cached, data)
	sum := md5.Sum(data)
	temp := filepath.Join(filepath.Dir(cached), ".x.link")
	links.symbolic = true // as after os.Link was refused across containers
	if err := links.makeLink(server, temp, "resources"); err != errKeepReal {
		t.Fatalf("makeLink = %v", err)
	}
	if links.link(cached, "nWEidv", "resources", hex.EncodeToString(sum[:])) {
		t.Fatal("a movie was linked")
	}
	if _, err := os.Lstat(temp); !os.IsNotExist(err) || links.disabled() {
		t.Fatal("a link was made, or links turned off")
	}
}

// A movie linked by an earlier version is removed, so the game downloads its own copy.
func TestOctoLinksRemovesLinkedMoviesOnIOS(t *testing.T) {
	data := bytes.Repeat([]byte("movie bytes "), 800)
	links, server, cached := newMovieFixture(t, "ios", data)
	links.symbolic = testlinks.Symbolic(t)
	if err := os.MkdirAll(filepath.Dir(cached), 0o755); err != nil {
		t.Fatal(err)
	}
	link := os.Link
	if links.symbolic {
		link = symlinkRelative
	}
	if err := link(server, cached); err != nil {
		t.Fatal(err)
	}

	links.Sweep()

	if links.symbolic {
		if _, err := os.Lstat(cached); !os.IsNotExist(err) {
			t.Fatal("the symbolically linked movie was kept")
		}
	} else if !sameFile(t, cached, server) {
		t.Fatal("a hard-linked movie should stay playable")
	}
	if got, _ := os.ReadFile(server); !bytes.Equal(got, data) {
		t.Fatal("the server's copy changed")
	}
}

// Android's players read movies through the links: they stay linked there.
func TestOctoLinksStillLinksMoviesOnAndroid(t *testing.T) {
	data := bytes.Repeat([]byte("movie bytes "), 800)
	links, server, cached := newMovieFixture(t, "android", data)
	links.symbolic = testlinks.Symbolic(t)
	writeCached(t, cached, data)

	links.Sweep()

	if info, err := os.Lstat(cached); err != nil || (info.Mode()&os.ModeSymlink != 0) != links.symbolic || !sameFile(t, cached, server) {
		t.Fatal("an Android movie was not linked")
	}
}
