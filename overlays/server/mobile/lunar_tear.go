package mobile

import (
	"bufio"
	_ "embed"
	"encoding/json"
	"fmt"
	"html"
	"io"
	"log"
	"net"
	"net/http"
	"path/filepath"
	"strings"
	"time"

	"lunar-tear/server/mobile/overview"
)

// Playing on a Lunar Tear server as its own project runs it (lunar-tear,
// octo-cdn and auth-server on 8003, 8080 and 3000), not Bunker's. It speaks
// the game's protocol the same, but has none of what Bunker's server adds
// for its launchers, so the forwarder stands in for those parts:
//
//   - The checks before Play (SelfTest) ask for a health service on the game
//     port and /companion/health on the others. A Lunar Tear server has
//     neither: an "unimplemented" answer from its game port, its news page
//     and its username route are taken in their place.
//   - The game's own process asks /companion/health on the assets port and
//     leaves for the launcher without Bunker's answer (GameProcessProvider).
//     The forwarder answers that one request itself.
//   - It keeps no settings for devices (devices.go). Sync leaves this
//     device's Display, Controller and language pack as they are, and
//     nothing is asked every two seconds (title_watch.go): its octo-cdn
//     logs every request it does not know.
//   - It has no Pod Programs and no Archive. Their ports show a short page
//     here, and /bunker/server on them says {"server":"lunar-tear"}, which
//     a launcher reads to open this device's own Archive instead.
//
// The server tells the game where its three services are (its --public-addr
// and --octo-url), so after its first call the game may talk to that
// address directly and no longer through here.
const (
	serverUnknown int32 = iota
	serverBunker
	serverLunarTear
)

// probeServer asks the server itself, past the forwarder, which of the two it is.
func probeServer(address string) int32 {
	client := &http.Client{Timeout: 2 * time.Second, Transport: &http.Transport{DisableKeepAlives: true}}
	base := "http://" + net.JoinHostPort(address, fmt.Sprint(8080+offset()))
	resp, e := client.Get(base + "/companion/health")
	if e != nil {
		return serverUnknown
	}
	var body struct{ Status, Service, Server string }
	json.NewDecoder(io.LimitReader(resp.Body, 1<<16)).Decode(&body)
	resp.Body.Close()
	if body.Service == serviceName && body.Status == "ok" {
		// Another forwarder on this computer answers for a Lunar Tear server
		// (standIn): the PC launcher asks it for the server's settings.
		if body.Server == "lunar-tear" {
			return serverLunarTear
		}
		return serverBunker
	}
	// octo-cdn answers any path with an empty 200; its news page is its own.
	resp, e = client.Get(base + "/information")
	if e != nil {
		return serverUnknown
	}
	io.Copy(io.Discard, io.LimitReader(resp.Body, 1<<20))
	resp.Body.Close()
	if resp.StatusCode == http.StatusOK && strings.HasPrefix(resp.Header.Get("Content-Type"), "text/html") {
		return serverLunarTear
	}
	return serverUnknown
}

// server is which server the forwarder plays on; fresh asks again, as the
// checks before Play do, and otherwise an answer is kept. A server that did
// not answer is asked again after a few seconds.
func (f *forwarder) server(fresh bool) int32 {
	if f.paired != nil {
		return serverBunker // only Bunker's server has a key to pair with
	}
	f.probing.Lock()
	defer f.probing.Unlock()
	kind := f.kind.Load()
	if !fresh && (kind != serverUnknown || time.Since(f.probed) < 3*time.Second) {
		return kind
	}
	found := probeServer(f.address)
	f.probed = time.Now()
	if found == serverUnknown && kind != serverUnknown {
		// No clear answer this once (a slow network, a busy server): a server
		// does not stop being what it was, so one missed answer must not turn
		// the launcher's check against it.
		return kind
	}
	if found == serverLunarTear && kind != serverLunarTear {
		log.Printf("%s is a Lunar Tear server: it has no Pod Programs, Archive or settings for devices", f.host)
	}
	f.kind.Store(found)
	return found
}

// ServerKind is "lunar-tear" while Forward plays on a Lunar Tear server,
// "bunker" on Bunker's, and "" on this device or before the server answered.
func ServerKind() string {
	lifecycle.Lock()
	f := forwarding
	lifecycle.Unlock()
	if f == nil {
		return ""
	}
	switch f.server(false) {
	case serverBunker:
		return "bunker"
	case serverLunarTear:
		return "lunar-tear"
	}
	return ""
}

// healthRequest is how a request for Bunker's health route begins.
const healthRequest = "GET /companion/health "

// standIn answers what a Lunar Tear server cannot, on the assets and page
// ports. It returns true when the connection is done, or false with the
// reader to pipe to the server from.
func (f *forwarder) standIn(c net.Conn, port int) (bool, io.Reader) {
	if port != 8080 && port != 8090 && port != 8091 || f.server(false) != serverLunarTear {
		return false, c
	}
	r := bufio.NewReader(c)
	if port == 8080 {
		// The first request of a connection only: each check opens its own.
		if head, _ := r.Peek(len(healthRequest)); string(head) != healthRequest {
			return false, r
		}
	}
	if !f.track(c) {
		return true, nil
	}
	defer f.untrack(c)
	c.SetDeadline(time.Now().Add(30 * time.Second))
	req, e := http.ReadRequest(r)
	if e != nil {
		return true, nil
	}
	dark := false
	if theme, e := req.Cookie("lunar_theme"); e == nil {
		dark = theme.Value == "dark"
	}
	// The pages come in Pod Programs' two designs: new unless the launcher says classic.
	design, _ := req.Cookie("lunar_design")
	classic := design != nil && design.Value == "classic"
	contentType, body := "text/html; charset=utf-8", ""
	switch {
	case port == 8080:
		contentType, body = "application/json", fmt.Sprintf(`{"status":"ok","service":%q,"server":"lunar-tear"}`, serviceName)
	case req.URL.Path == "/bunker/server":
		b, _ := json.Marshal(map[string]string{"server": "lunar-tear", "host": f.host})
		contentType, body = "application/json", string(b)
	case port == 8090 && strings.HasPrefix(req.URL.Path, "/bunker/lunar/"):
		// A story jump or the paid packs are many calls and can take minutes.
		c.SetDeadline(time.Now().Add(opTime + time.Minute))
		contentType, body = "application/json", f.podOp(req)
	case port == 8090:
		body = lunarTearPodPage(f.host, dark, classic) // Pod Programs: the actions page
	default:
		body = lunarTearNotice(f.host, dark, classic) // the Archive: a short notice
	}
	fmt.Fprintf(c, "HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n", contentType, len(body))
	if req.Method != http.MethodHead {
		io.WriteString(c, body)
	}
	return true, nil
}

// lunarTearNotice is the page in place of the Archive, which a Lunar Tear
// server has not. This device opens its own Archive instead once it has the
// game files; until then this says so. Its Close is the launchers' own
// (/bunker/close), as on Bunker's pages. Pod Programs has its own page
// (lunarTearPodPage).
func lunarTearNotice(host string, dark, classic bool) string {
	theme := ""
	if dark {
		theme = ` data-theme="dark"`
	}
	page, fonts := lunarTearArchiveNewHTML, overview.FontFaces()
	if classic {
		page, fonts = lunarTearArchiveHTML, ""
	}
	return strings.NewReplacer("{{THEME}}", theme, "{{HOST}}", html.EscapeString(host), "{{FONTS}}", fonts).Replace(page)
}

//go:embed lunartear_archive.html
var lunarTearArchiveHTML string

//go:embed lunartear_archive_new.html
var lunarTearArchiveNewHTML string

// lunarTearChecks are SelfTest's on a Lunar Tear server. The assets port is
// asked through the forwarder, which answers as the game's own check needs;
// a server on this computer itself (nothing is piped) was just recognised.
func lunarTearChecks(f *forwarder) []check {
	assets := check{Name: "assets", Port: 8080 + offset(), OK: true}
	if len(f.listeners) > 0 {
		assets = checkHTTP("assets", 8080, nil)
	}
	return []check{checkGame(nil, true), assets, checkLunarTearAccounts()}
}

// checkLunarTearAccounts takes auth-server's username route for the accounts
// port. Lunar Tear plays without that service (only signing in to an account
// needs it), so no answer passes; another program's answer does not.
func checkLunarTearAccounts() check {
	c := check{Name: "accounts", Port: 3000 + offset()}
	resp, e := (&http.Client{Timeout: 3 * time.Second}).Get("http://" + reach(3000) + "/check-username")
	if e != nil {
		c.OK, c.Detail = true, "this Lunar Tear server runs no account service; the game plays without signing in to one"
		return c
	}
	defer resp.Body.Close()
	var body map[string]bool
	json.NewDecoder(io.LimitReader(resp.Body, 1<<16)).Decode(&body)
	if _, ok := body["exists"]; !ok {
		c.Detail = fmt.Sprintf("another program answers on port %d (HTTP %d)", c.Port, resp.StatusCode)
		return c
	}
	c.OK = true
	return c
}

// syncLunarTear is Sync on a Lunar Tear server: it keeps nothing for
// devices, so only the game's day markers are cleared, the first time this
// device plays there (they came from another save).
func syncLunarTear(host, toolsDir, savesDir string) error {
	return clearDaysOnce(filepath.Join(toolsDir, "client-days.seen"), savesDir, host+" lunar-tear")
}
