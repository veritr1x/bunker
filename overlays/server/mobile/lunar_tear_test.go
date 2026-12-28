package mobile

import (
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"golang.org/x/net/http2"
	"golang.org/x/net/http2/h2c"
	"google.golang.org/grpc"
)

// A Lunar Tear server as its own project runs it, at 127.0.0.2: a game port
// without a health service, octo-cdn (an empty 200 for any path but its news
// page) and, with accounts, auth-server. Nothing answers where Bunker's
// server has Pod Programs and the Archive. asked lists the paths octo-cdn got.
func lunarTear(t *testing.T, accounts bool) (asked func() []string) {
	t.Helper()
	useTestPorts(t)
	at := func(port int) net.Listener {
		l, e := net.Listen("tcp", fmt.Sprintf("127.0.0.2:%d", port+offset()))
		if e != nil {
			t.Skipf("no second loopback address here: %v", e)
		}
		t.Cleanup(func() { l.Close() })
		return l
	}
	g := grpc.NewServer()
	go g.Serve(at(8003))
	t.Cleanup(g.Stop)
	var mu sync.Mutex
	var paths []string
	octo := http.NewServeMux()
	octo.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		paths = append(paths, r.URL.Path)
		mu.Unlock()
		if strings.Contains(r.URL.Path, "/information") {
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			fmt.Fprint(w, "<html>news</html>")
			return
		}
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Header().Set("X-Octo", "yes")
	})
	go http.Serve(at(8080), h2c.NewHandler(octo, &http2.Server{}))
	if accounts {
		auth := http.NewServeMux()
		auth.HandleFunc("/", http.NotFound)
		auth.HandleFunc("/check-username", func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprint(w, `{"exists":false}`)
		})
		go http.Serve(at(3000), auth)
	}
	return func() []string {
		mu.Lock()
		defer mu.Unlock()
		return append([]string(nil), paths...)
	}
}

func fetch(t *testing.T, url string) (*http.Response, string) {
	t.Helper()
	resp, e := http.Get(url)
	if e != nil {
		t.Fatal(e)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	return resp, string(body)
}

// The checks before Play pass on a Lunar Tear server, the game's own check
// gets Bunker's answer from the forwarder, and everything else on the
// assets port still reaches the server.
func TestForwardPlaysOnALunarTearServer(t *testing.T) {
	Stop()
	lunarTear(t, true)
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	var test struct {
		OK     bool
		Checks []check
	}
	if json.Unmarshal([]byte(SelfTest()), &test); !test.OK || len(test.Checks) != 3 {
		t.Fatalf("self-test: %s", SelfTest())
	}
	if kind := ServerKind(); kind != "lunar-tear" {
		t.Fatalf("server kind %q", kind)
	}
	if _, body := fetch(t, "http://"+local(8080)+"/companion/health"); body != `{"status":"ok","service":"lunar-tear","server":"lunar-tear"}` {
		t.Fatalf("the game's check got %q", body)
	}
	if resp, body := fetch(t, "http://"+local(8080)+"/v2/pub/a/1/v/1/list/0"); resp.Header.Get("X-Octo") != "yes" || body != "" {
		t.Fatalf("an asset request did not reach the server: %v %q", resp.Header, body)
	}
}

// Its game plays without the account service.
// One missed answer does not make a known Lunar Tear server unknown again.
func TestAKnownServerStaysKnownWithoutAnAnswer(t *testing.T) {
	f := &forwarder{host: "nowhere", address: "127.0.0.9"} // nothing listens there
	if got := f.server(true); got != serverUnknown {
		t.Fatalf("a server that never answered: %d", got)
	}
	f.kind.Store(serverLunarTear)
	if got := f.server(true); got != serverLunarTear {
		t.Fatalf("a Lunar Tear server that missed one answer became %d", got)
	}
}

func TestLunarTearServerWithoutAccounts(t *testing.T) {
	Stop()
	lunarTear(t, false)
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	var test struct {
		OK     bool
		Checks []check
	}
	json.Unmarshal([]byte(SelfTest()), &test)
	if !test.OK || !strings.Contains(test.Checks[2].Detail, "no account service") {
		t.Fatalf("self-test: %s", SelfTest())
	}
}

// Another program on the assets port is neither server: the checks fail as before.
func TestAnotherProgramIsNotALunarTearServer(t *testing.T) {
	Stop()
	useTestPorts(t)
	l, e := net.Listen("tcp", fmt.Sprintf("127.0.0.2:%d", 8080+offset()))
	if e != nil {
		t.Skipf("no second loopback address here: %v", e)
	}
	t.Cleanup(func() { l.Close() })
	go http.Serve(l, http.NotFoundHandler())
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	var test struct{ OK bool }
	if json.Unmarshal([]byte(SelfTest()), &test); test.OK || ServerKind() != "" {
		t.Fatalf("self-test passed: %s (%q)", SelfTest(), ServerKind())
	}
}

// Where Pod Programs and the Archive would be, the forwarder shows its own
// pages (the actions for a Lunar Tear server, and why there is no Archive),
// with the launchers' Close, and tells a launcher which server it is.
func TestLunarTearServerPages(t *testing.T) {
	Stop()
	lunarTear(t, true)
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	// Pod Programs looks like Bunker's own: its programs, and the ones that
	// need Bunker's server shown but off. The Archive is a short notice.
	for port, parts := range map[int][]string{
		8090: {`data-design="visual"`, "<h1>Pod Programs</h1>", "Lunar Tear server at 127.0.0.2.", `<a href="#story" class="v-program">`, `<span class="v-program off" aria-disabled="true">`, `href="/bunker/close"`, `<a href="#missions" class="v-program">`, `data-look="costumes"`, `id="claim"`,
			`data-device="display"`, `class="v-program absent" data-needs="device"`, `"/users":"players"`, "font/woff2;base64,", `"/story":"story"`, `id="away"`},
		8091: {`data-design="visual"`, "<h1>Archive</h1>", "Lunar Tear server at 127.0.0.2.", "has no Archive", `<a class="button" href="/bunker/close">Close</a>`},
	} {
		resp, body := fetch(t, "http://"+local(port)+"/pods?tab=1")
		if resp.StatusCode != 200 || strings.Contains(body, `class="dark"`) || strings.Contains(body, `data-theme="dark" class=`) || strings.Contains(body, "{{") {
			t.Fatalf("port %d: %d %s", port, resp.StatusCode, body)
		}
		for _, part := range parts {
			if !strings.Contains(body, part) {
				t.Fatalf("port %d: no %q in %s", port, part, body)
			}
		}
		_, body = fetch(t, "http://"+local(port)+"/bunker/server")
		var said struct{ Server, Host string }
		if json.Unmarshal([]byte(body), &said); said.Server != "lunar-tear" || said.Host != "127.0.0.2" {
			t.Fatalf("port %d says %s", port, body)
		}
	}
	req, _ := http.NewRequest("GET", "http://"+local(8090)+"/", nil)
	req.AddCookie(&http.Cookie{Name: "lunar_theme", Value: "dark"})
	resp, e := http.DefaultClient.Do(req)
	if e != nil {
		t.Fatal(e)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if !strings.Contains(string(body), `data-motion="off" data-theme="dark" class=`) {
		t.Fatalf("the launcher's dark theme is not followed: %.600s", body)
	}
	// The classic design, when the launcher asks for it.
	req, _ = http.NewRequest("GET", "http://"+local(8091)+"/", nil)
	req.AddCookie(&http.Cookie{Name: "lunar_design", Value: "classic"})
	if resp, e = http.DefaultClient.Do(req); e != nil {
		t.Fatal(e)
	}
	body, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if s := string(body); !strings.Contains(s, `<nav class="primary">`) || !strings.Contains(s, "has no Archive") || strings.Contains(s, "data-design") || strings.Contains(s, "{{") {
		t.Fatalf("the Archive notice in the classic design: %.600s", s)
	}
	req, _ = http.NewRequest("GET", "http://"+local(8090)+"/", nil)
	req.AddCookie(&http.Cookie{Name: "lunar_design", Value: "classic"})
	req.AddCookie(&http.Cookie{Name: "lunar_theme", Value: "dark"})
	if resp, e = http.DefaultClient.Do(req); e != nil {
		t.Fatal(e)
	}
	body, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	for _, part := range []string{`<html lang="en" data-theme="dark">`, `<nav class="primary">`, `<a href="#story">Story Jump `, `<span class="off" aria-disabled="true">Deck Builder `,
		`<a href="#players">Players `, `data-look="weapons"`, `data-device="controller"`} {
		if !strings.Contains(string(body), part) || strings.Contains(string(body), "{{") {
			t.Fatalf("the classic design: no %q in %.600s", part, body)
		}
	}
}

// Sync keeps this device's own settings, clears the game's day markers once
// for that server, and neither it nor the title watch asks the server for
// Bunker's routes, which its octo-cdn would log each time.
func TestSyncOnALunarTearServerKeepsTheDevicesSettings(t *testing.T) {
	Stop()
	asked := lunarTear(t, true)
	old := titlePoll
	titlePoll = 10 * time.Millisecond
	t.Cleanup(func() { titlePoll = old })
	if e := Forward("127.0.0.2"); e != "" {
		t.Fatal(e)
	}
	t.Cleanup(Stop)
	tools, saves, server := t.TempDir(), t.TempDir(), t.TempDir()
	display, pack := filepath.Join(tools, "display.conf"), filepath.Join(server, "translation", "active.json")
	os.MkdirAll(filepath.Dir(pack), 0o755)
	os.WriteFile(display, []byte("fps=60\n"), 0o644)
	os.WriteFile(pack, []byte(`{"language":"pt"}`), 0o644)
	reset := filepath.Join(saves, "client-days.reset")
	if e := Sync(tools, saves, server); e != "" {
		t.Fatal(e)
	}
	if _, e := os.Stat(reset); e != nil {
		t.Fatal("the day markers of another save were kept")
	}
	os.Remove(reset)
	if e := Sync(tools, saves, server); e != "" {
		t.Fatal(e)
	}
	if _, e := os.Stat(reset); e == nil {
		t.Fatal("the day markers were cleared a second time")
	}
	if b, _ := os.ReadFile(display); string(b) != "fps=60\n" {
		t.Fatalf("display.conf is now %q", b)
	}
	if b, _ := os.ReadFile(pack); string(b) != `{"language":"pt"}` {
		t.Fatalf("the language pack is now %q", b)
	}
	time.Sleep(100 * time.Millisecond)
	for _, path := range asked() {
		if strings.HasPrefix(path, "/bunker/") {
			t.Fatalf("the server was asked for %s", path)
		}
	}
	if _, e := os.Stat(filepath.Join(saves, "title.now")); e == nil {
		t.Fatal("the game was sent to its title screen")
	}
}

// The Pod Programs actions route and report their state without a server:
// status is JSON, an unknown action is a clean error, and an action with
// nothing set up says what is missing.
func TestLunarTearPodStatusRouting(t *testing.T) {
	f := &forwarder{host: "somewhere"}
	old := titleSaves.Load()
	titleSaves.Store(nil)
	t.Cleanup(func() { titleSaves.Store(old) })

	ask := func(method, path string, page bool) string {
		req, _ := http.NewRequest(method, "http://127.0.0.1:8090"+path, nil)
		if page {
			req.Header.Set(podHeader, "1")
		}
		return f.podOp(req)
	}
	var st struct{ SignedIn, Ready bool }
	if json.Unmarshal([]byte(ask("GET", "/bunker/lunar/status", false)), &st); st.SignedIn || st.Ready {
		t.Fatalf("status should be not-signed-in and not-ready: %+v", st)
	}
	if got := ask("POST", "/bunker/lunar/mirror", true); !strings.Contains(got, "save folder is not known") {
		t.Fatalf("mirror with no saves folder: %s", got)
	}
	if got := ask("GET", "/bunker/lunar/nonsense", false); !strings.Contains(got, "unknown") {
		t.Fatalf("an unknown action: %s", got)
	}
}

// Another site's page can make a browser send a plain GET or form POST to
// this port, and a name can be made to resolve here. Neither may spend gems
// or move the story: what changes something needs POST, the page's own
// header and a loopback Host.
func TestLunarTearPodRefusesOtherPages(t *testing.T) {
	for _, c := range []struct {
		method, url string
		header, ok  bool
	}{
		{"POST", "http://127.0.0.1:8090/bunker/lunar/gems?target=5", true, true},
		{"POST", "http://localhost:8090/bunker/lunar/story/jump?quest=1", true, true},
		{"POST", "http://localhost:8090/bunker/lunar/story/review?quest=401", true, true},
		{"POST", "http://localhost:8090/bunker/lunar/story/rewind?quest=401", true, true},
		{"POST", "http://localhost:8090/bunker/lunar/story/rewind?quest=401", false, false},
		{"GET", "http://localhost:8090/bunker/lunar/story/rewind?quest=401", true, false},
		{"POST", "http://evil.example:8090/bunker/lunar/story/review?quest=401", true, false},
		{"POST", "http://127.0.0.1:8090/bunker/lunar/gems?target=5", false, false}, // a form on another page
		{"GET", "http://127.0.0.1:8090/bunker/lunar/story/jump?quest=1", true, false},
		{"GET", "http://127.0.0.1:8090/bunker/lunar/mirror", false, false}, // an image tag
		{"POST", "http://evil.example:8090/bunker/lunar/mirror", true, false},
		{"GET", "http://evil.example:8090/bunker/lunar/status", false, false},
		{"GET", "http://127.0.0.1:8090/bunker/lunar/status", false, true},
		{"GET", "http://127.0.0.1:8090/bunker/lunar/story/preview?quest=1", false, true},
	} {
		req, _ := http.NewRequest(c.method, c.url, nil)
		if c.header {
			req.Header.Set(podHeader, "1")
		}
		if why := podAllowed(req); (why == "") != c.ok {
			t.Errorf("%s %s (header %v): %q", c.method, c.url, c.header, why)
		}
	}
	f := &forwarder{}
	req, _ := http.NewRequest("POST", "http://127.0.0.1:8090/bunker/lunar/gems?target=2000000", nil)
	req.Header.Set(podHeader, "1")
	if got := f.podOp(req); !strings.Contains(got, `"ok":false`) {
		t.Fatalf("a top-up past the limit: %s", got)
	}
}

// The server's master data is fetched once and kept; the same size is not
// fetched again, a new size is, and a short answer keeps the earlier file.
func TestFetchMasterKeepsTheServersGameData(t *testing.T) {
	body, gets, short := "first-master-data", 0, false
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Length", fmt.Sprint(len(body)))
		if r.Method == http.MethodGet {
			gets++
			if short {
				w.Write([]byte(body[:3]))
				return
			}
			w.Write([]byte(body))
		}
	}))
	defer server.Close()
	kept := filepath.Join(t.TempDir(), MirrorDir, "master.bin.e")
	for i := 0; i < 2; i++ {
		if e := fetchMaster(server.URL, kept); e != nil {
			t.Fatal(e)
		}
	}
	if got, _ := os.ReadFile(kept); string(got) != body || gets != 1 {
		t.Fatalf("kept %q after %d fetches", got, gets)
	}
	body = "second-master-data!"
	if e := fetchMaster(server.URL, kept); e != nil {
		t.Fatal(e)
	}
	if got, _ := os.ReadFile(kept); string(got) != body {
		t.Fatalf("a new size was not fetched: %q", got)
	}
	body, short = "third-and-longer-master-data", true
	if e := fetchMaster(server.URL, kept); e == nil {
		t.Fatal("a short answer passed")
	}
	if got, _ := os.ReadFile(kept); string(got) != "second-master-data!" {
		t.Fatalf("a short answer replaced the kept file: %q", got)
	}
}
