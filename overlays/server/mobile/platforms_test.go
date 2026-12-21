package mobile

import (
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/translation"
	"lunar-tear/server/mobile/bundleplatform"
)

const appleAgent = "NieR/1 CFNetwork/1410.0.3 Darwin/22.6.0"

// gameFiles writes a list and one bundle of platform's game files into tree.
func gameFiles(t *testing.T, tree string, platform uint32, list string) {
	t.Helper()
	for name, data := range map[string]string{"list.bin": list, "assetbundle/ui/one.assetbundle": platformBundle(platform)} {
		os.MkdirAll(filepath.Dir(filepath.Join(tree, name)), 0o755)
		if e := os.WriteFile(filepath.Join(tree, name), []byte(data), 0o644); e != nil {
			t.Fatal(e)
		}
	}
}

func listOf(t *testing.T, tree string) string {
	t.Helper()
	b, _ := os.ReadFile(filepath.Join(tree, "list.bin"))
	return string(b)
}

// An import keeps the other platform's game files: iOS's dump after
// Android's (left by an earlier import in revisions/0 itself), then Android's
// again.
func TestImportKeepsBothPlatforms(t *testing.T) {
	root := t.TempDir()
	live := filepath.Join(root, "assets/revisions/0")
	gameFiles(t, live, bundleplatform.Android, "android 1") // an earlier import's layout
	install := func(platform uint32, list string) []string {
		stage := filepath.Join(root, "stage/revisions/0")
		gameFiles(t, stage, platform, list)
		held, e := SplitDump(stage)
		if e != nil {
			t.Fatal(e)
		}
		old := filepath.Join(root, "old")
		os.Rename(filepath.Join(root, "assets"), old)
		os.Rename(filepath.Join(root, "stage"), filepath.Join(root, "assets"))
		if e := KeepOtherPlatforms(filepath.Join(old, "revisions/0"), live, held); e != nil {
			t.Fatal(e)
		}
		os.RemoveAll(old)
		return held
	}
	if held := install(bundleplatform.IOS, "ios 1"); !reflect.DeepEqual(held, []string{"ios"}) {
		t.Fatalf("held %v", held)
	}
	if listOf(t, filepath.Join(live, "android")) != "android 1" || listOf(t, filepath.Join(live, "ios")) != "ios 1" || hasList(live) {
		t.Fatal("iOS's import did not keep Android's game files apart")
	}
	install(bundleplatform.Android, "android 2")
	if listOf(t, filepath.Join(live, "android")) != "android 2" || listOf(t, filepath.Join(live, "ios")) != "ios 1" {
		t.Fatal("Android's import did not keep iOS's game files")
	}
	// A server with iOS's game files only can start.
	os.RemoveAll(filepath.Join(live, "android"))
	os.MkdirAll(filepath.Join(root, "assets/release"), 0o755)
	os.WriteFile(filepath.Join(root, "assets/release", MasterName), []byte("master"), 0o644)
	if e := Validate(root); e != nil {
		t.Fatal(e)
	}
}

// Each device gets its own platform's list; a platform without game files
// gets none, never the other's.
func TestEachPlatformServedItsOwnFiles(t *testing.T) {
	root := t.TempDir()
	zero := filepath.Join(root, "assets/revisions/0")
	gameFiles(t, filepath.Join(zero, "android"), bundleplatform.Android, "android list")
	cdn := service.NewOctoHTTPServer("http://127.0.0.1/", root, nil)
	get := func(h http.Handler, agent string) (int, string, string) {
		r := httptest.NewRequest("GET", "/v1/list/300116832/0", nil)
		r.Header.Set("User-Agent", agent)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		body, _ := io.ReadAll(w.Result().Body)
		return w.Code, string(body), w.Header().Get("Vary")
	}
	SetListenHost("0.0.0.0")
	t.Cleanup(func() { SetListenHost("") })
	serve := func() http.Handler {
		h := startTranslators(root, t.TempDir(), "android", func(*translation.Translator) {}).Wrap(cdn.Handler())
		return h
	}
	h := serve()
	if code, body, vary := get(h, "UnityPlayer/2019.4.9f1"); code != 200 || body != "android list" || vary != "User-Agent" {
		t.Fatalf("Android: %d %q vary %q", code, body, vary)
	}
	if code, body, _ := get(h, appleAgent); code != 404 || body == "android list" {
		t.Fatalf("iOS without its game files: %d %q", code, body)
	}
	gameFiles(t, filepath.Join(zero, "ios"), bundleplatform.IOS, "ios list")
	h = serve()
	if code, body, _ := get(h, appleAgent); code != 200 || body != "ios list" {
		t.Fatalf("iOS: %d %q", code, body)
	}
}

// Without -listen a computer's server serves as before: one translator, and
// the game files in revisions/0 itself to every platform's request.
func TestWithoutListenOneTreeServesEveryPlatform(t *testing.T) {
	root := t.TempDir()
	gameFiles(t, filepath.Join(root, "assets/revisions/0"), bundleplatform.IOS, "ios list")
	cdn := service.NewOctoHTTPServer("http://127.0.0.1/", root, nil)
	h := startTranslators(root, t.TempDir(), "android", func(*translation.Translator) {}).Wrap(cdn.Handler())
	r := httptest.NewRequest("GET", "/v1/list/300116832/0", nil)
	r.Header.Set("User-Agent", appleAgent)
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	if body, _ := io.ReadAll(w.Result().Body); w.Code != 200 || string(body) != "ios list" {
		t.Fatalf("iOS from revisions/0: %d %q", w.Code, body)
	}
}
