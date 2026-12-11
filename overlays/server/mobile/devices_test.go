package mobile

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// A device fetches its platform's settings, the day markers' generation and
// the language pack from the server it plays on.
func TestDevicesFetchTheirSettings(t *testing.T) {
	old := titleRequested
	titleRequested = func() int64 { return 0 }
	t.Cleanup(func() { titleRequested = old })
	data, assets := t.TempDir(), t.TempDir()
	mux := http.NewServeMux()
	deviceRoutes(mux, data, assets)
	get := func(path string) (int, []byte) {
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		body, _ := io.ReadAll(w.Result().Body)
		return w.Code, body
	}
	settings := func(platform string) (s struct {
		Platform            string
		Display, Controller *string
		ClientDays          int64
		Text, Server        string
		Title               int64
	}) {
		code, body := get("/bunker/settings/" + platform)
		if code != 200 || json.Unmarshal(body, &s) != nil || s.Platform != platform {
			t.Fatalf("%s: %d %s", platform, code, body)
		}
		return s
	}
	if s := settings("ios"); s.Display != nil || s.Controller != nil || s.ClientDays != 0 || s.Text != "" || s.Title != 0 {
		t.Fatalf("nothing saved: %+v", s)
	}
	if code, _ := get("/bunker/text"); code != 404 {
		t.Fatalf("no pack: %d", code)
	}
	os.MkdirAll(filepath.Join(data, "platforms/ios"), 0o755)
	os.WriteFile(filepath.Join(data, "platforms/ios/display.conf"), []byte("fps=60\nupscale=metalfx\n"), 0o644)
	os.WriteFile(filepath.Join(data, "client-days.generation"), []byte("3\n"), 0o644)
	pack := []byte(`{"language":"pt"}`)
	os.MkdirAll(filepath.Join(assets, "translation"), 0o755)
	os.WriteFile(filepath.Join(assets, "translation/active.json"), pack, 0o644)
	sum := sha256.Sum256(pack)
	s := settings("ios")
	if s.Display == nil || *s.Display != "fps=60\nupscale=metalfx\n" || s.Controller != nil || s.ClientDays != 3 || s.Text != hex.EncodeToString(sum[:]) {
		t.Fatalf("saved: %+v", s)
	}
	for _, other := range []string{"android", "windows", "linux"} {
		if o := settings(other); o.Display != nil || o.ClientDays != 3 || o.Server == "" || o.Server != s.Server {
			t.Fatalf("%s has iOS's, or another server ID than %q: %+v", other, s.Server, o)
		}
	}
	// The pack is read again only when it changed (every device asks every two seconds).
	pack = []byte(`{"language":"it"}`)
	os.WriteFile(filepath.Join(assets, "translation/active.json"), pack, 0o644)
	os.Chtimes(filepath.Join(assets, "translation/active.json"), time.Time{}, time.Now().Add(time.Hour))
	if sum := sha256.Sum256(pack); settings("ios").Text != hex.EncodeToString(sum[:]) {
		t.Fatal("a changed pack kept its old tag")
	}
	titleRequested = func() int64 { return 1700000000000 } // a change in Pod Programs (title_watch.go)
	if s := settings("android"); s.Title != 1700000000000 {
		t.Fatalf("title: %+v", s)
	}
	if code, body := get("/bunker/text"); code != 200 || string(body) != string(pack) {
		t.Fatalf("pack: %d %s", code, body)
	}
	if code, _ := get("/bunker/settings/macos"); code != 404 {
		t.Fatalf("unknown platform: %d", code)
	}
}
