package mobile

import (
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"html"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"lunar-tear/server/mobile/overview"
)

// Pod Programs on a Lunar Tear server. That server has none of its own, so the
// forwarder serves this page in their place (standIn, lunar_tear.go) and backs
// it with the ops in lunartear_ops.go, which act as the player the game plays
// (the id caught from its sign-in, lunar_uuid.go). The page runs on the device,
// over loopback, and offers what those ops can do on a stock server (the
// save copy, gems, paid packs, level up, story jump, mission rewards),
// read-only looks at the save (lunartear_look.go) and, on a phone or tablet,
// the device's own Display and Controller (lunartear_device.go).
//
// The page is the same on every launcher (Android, iOS): each opens Pod
// Programs as a web page on the Pod Programs port, so this one page is their
// whole interface, and no launcher needs its own screen for it; a computer's
// forwarder (bunker-server -forward) serves it to a browser the same way. It
// keeps what it takes in the save folder of the last Sync, under MirrorDir,
// and reads the server's own master data (masterData).

// deviceAssets is this device's asset root, kept from LauncherHome: where its
// own master data is, used when the server's cannot be fetched.
var deviceAssets atomic.Value // string

func deviceSaves() string {
	if p := titleSaves.Load(); p != nil {
		return *p
	}
	return ""
}

func deviceMaster() string {
	if a, _ := deviceAssets.Load().(string); a != "" {
		return filepath.Join(a, "assets", "release", MasterName)
	}
	return ""
}

// masterData is the path of the master data the ops read: the server's own,
// which its octo-cdn serves to the game (/assets/release/<version>/database.bin.e),
// fetched through the forwarder and kept in the mirror folder. That one always
// matches the server, and needs no game files on this device (a computer's
// forwarder has none). It is fetched again only when the server's size
// changes. If the server gives none, this device's own is used.
func masterData() (string, error) {
	saves := deviceSaves()
	if saves == "" {
		return "", fmt.Errorf("this device's save folder is not known yet; try again in a moment")
	}
	kept := filepath.Join(saves, MirrorDir, "master.bin.e")
	err := fetchMaster("http://"+local(8080)+"/assets/release/0/database.bin.e", kept)
	if err == nil {
		return kept, nil
	}
	if own := deviceMaster(); own != "" {
		if _, e := os.Stat(own); e == nil {
			return own, nil
		}
	}
	if _, e := os.Stat(kept); e == nil {
		return kept, nil // an earlier fetch
	}
	return "", fmt.Errorf("the server's game data could not be fetched: %w", err)
}

// masterLimit bounds the fetch: the master data is some tens of megabytes.
const masterLimit = 512 << 20

func fetchMaster(url, kept string) error {
	client := &http.Client{Timeout: 5 * time.Minute}
	head, err := client.Head(url)
	if err != nil {
		return err
	}
	head.Body.Close()
	if head.StatusCode != http.StatusOK || head.ContentLength <= 0 || head.ContentLength > masterLimit {
		return fmt.Errorf("the server answered %d for its game data (%d bytes)", head.StatusCode, head.ContentLength)
	}
	if info, e := os.Stat(kept); e == nil && info.Size() == head.ContentLength {
		return nil
	}
	resp, err := client.Get(url)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("the server answered %d for its game data", resp.StatusCode)
	}
	if err := os.MkdirAll(filepath.Dir(kept), 0o755); err != nil {
		return err
	}
	fresh := kept + ".new"
	out, err := os.Create(fresh)
	if err != nil {
		return err
	}
	n, err := io.Copy(out, io.LimitReader(resp.Body, masterLimit+1))
	if c := out.Close(); err == nil {
		err = c
	}
	if err == nil && n != head.ContentLength {
		err = fmt.Errorf("the server's game data came short (%d of %d bytes)", n, head.ContentLength)
	}
	if err != nil {
		os.Remove(fresh)
		return err
	}
	log.Printf("[LunarTear] fetched the server's game data (%d bytes)", n)
	return os.Rename(fresh, kept)
}

// podHeader is sent by the page with every request that changes something.
// A browser lets another site's page send a plain GET or form POST to this
// loopback port, but not one with a header of its own (it would first ask
// this server's leave, which is never given). Together with the loopback
// Host check, that keeps another page, or a name that resolves here, from
// spending gems or moving the story.
const podHeader = "X-Bunker-Pod"

// podGemLimit is the most gems a top-up may ask for: one request never
// becomes more than a hundred purchases.
const podGemLimit = 1_000_000

// podBusy lets one action run at a time: they share the master data in
// memory and each signs in as the same player.
var podBusy sync.Mutex

// podAllowed is "" or why a Pod Programs request is refused.
func podAllowed(req *http.Request) string {
	host := req.Host
	if h, _, e := net.SplitHostPort(host); e == nil {
		host = h
	}
	if host != "127.0.0.1" && host != "localhost" && host != "::1" {
		return "Pod Programs answer on this device only"
	}
	switch req.URL.Path {
	case "/bunker/lunar/mirror", "/bunker/lunar/gems", "/bunker/lunar/story/jump",
		"/bunker/lunar/story/review", "/bunker/lunar/story/rewind",
		"/bunker/lunar/packs", "/bunker/lunar/levelup", "/bunker/lunar/adopt", "/bunker/lunar/missions", "/bunker/lunar/device/set":
		if req.Method != http.MethodPost || req.Header.Get(podHeader) == "" {
			return "this action comes from the Pod Programs page only"
		}
	default:
		if req.Method != http.MethodGet {
			return "this is read with GET"
		}
	}
	return ""
}

// podOp answers one Pod Programs action for a Lunar Tear server. Each returns
// the JSON its op returns, or a JSON error, so the page can report it.
func (f *forwarder) podOp(req *http.Request) string {
	if why := podAllowed(req); why != "" {
		return opError(errors.New(why))
	}
	q := req.URL.Query()
	number := func(name string) int32 { n, _ := strconv.ParseInt(q.Get(name), 10, 32); return int32(n) }
	if req.URL.Path == "/bunker/lunar/status" {
		exists := func(name ...string) bool {
			if deviceSaves() == "" {
				return false
			}
			_, e := os.Stat(filepath.Join(append([]string{deviceSaves()}, name...)...))
			return e == nil
		}
		b, _ := json.Marshal(map[string]any{
			"signedIn": f.gameUUID() != "",
			"ready":    deviceSaves() != "",
			"host":     f.host,
			"copy":     exists(MirrorDir, "game.db"), // a copy of the save is here
			"ownSave":  exists("game.db"),            // this device has a save of its own
			"device":   deviceFile("display") != "",  // its Display and Controller settings are set here
		})
		return string(b)
	}
	switch req.URL.Path { // this device's own settings: no player, no server
	case "/bunker/lunar/device":
		return DeviceSettings(q.Get("file"))
	case "/bunker/lunar/device/set":
		return SetDevice(q.Get("file"), q)
	}
	switch req.URL.Path {
	case "/bunker/lunar/mirror", "/bunker/lunar/gems", "/bunker/lunar/story/targets", "/bunker/lunar/story/preview", "/bunker/lunar/story/jump",
		"/bunker/lunar/story/review", "/bunker/lunar/story/rewind",
		"/bunker/lunar/packs", "/bunker/lunar/levelup", "/bunker/lunar/adopt", "/bunker/lunar/missions", "/bunker/lunar/look":
	default:
		return opError(fmt.Errorf("unknown Pod Programs request"))
	}
	podBusy.Lock()
	defer podBusy.Unlock()
	if req.URL.Path == "/bunker/lunar/mirror" || req.URL.Path == "/bunker/lunar/adopt" {
		if deviceSaves() == "" {
			return opError(fmt.Errorf("this device's save folder is not known yet; try again in a moment"))
		}
		if req.URL.Path == "/bunker/lunar/adopt" {
			return AdoptCopy(deviceSaves())
		}
		return MirrorSave("", deviceSaves())
	}
	switch req.URL.Path { // the remote server uses its own master data for rewind
	case "/bunker/lunar/story/review":
		return remoteRewind(number("quest"), number("route"), "", false)
	case "/bunker/lunar/story/rewind":
		return remoteRewind(number("quest"), number("route"), q.Get("ticket"), true)
	case "/bunker/lunar/missions":
		return ClaimMissions("")
	case "/bunker/lunar/look":
		return LookAt("", q.Get("what"))
	}
	master, err := masterData()
	if err != nil {
		return opError(err)
	}
	switch req.URL.Path {
	case "/bunker/lunar/gems":
		target := number("target")
		if target <= 0 || target > podGemLimit {
			return opError(fmt.Errorf("choose a number of gems from 1 to %d", podGemLimit))
		}
		return TopUpGems("", target, master)
	case "/bunker/lunar/packs":
		return ClaimPacks("", master)
	case "/bunker/lunar/levelup":
		return LevelUp("", master)
	case "/bunker/lunar/story/targets":
		return storyTargetsJSON(master)
	case "/bunker/lunar/story/preview":
		return PreviewStoryJump("", number("quest"), number("route"), master)
	default: // "/bunker/lunar/story/jump"
		return JumpStoryLive("", number("quest"), number("route"), master)
	}
}

type storyTarget struct {
	Quest  int32  `json:"quest"`
	Start  int32  `json:"start"`
	Route  int32  `json:"route"`
	Season int32  `json:"season"`
	Label  string `json:"label"`
}

// The same picker uses the chapter start for rewind and the end for jump.
func storyTargetsJSON(masterDataPath string) string {
	p, err := storyPath(masterDataPath)
	if err != nil {
		return opError(err)
	}
	var targets []storyTarget
	for _, season := range []int32{1, 2, 3} {
		routes := p.Seasons[season]
		for ri, r := range routes {
			for ci, ch := range p.Chapters[r] {
				if len(ch.QuestIds) == 0 {
					continue
				}
				label := fmt.Sprintf("Season %d · Chapter %d", season, ci+1)
				if len(routes) > 1 {
					name := map[int32]string{2: "Hina", 3: "Yuzuki"}[r]
					label = fmt.Sprintf("S%d · %c · %s · Ch %d", season, 'A'+ri, name, ci+1)
					if ci == 0 {
						label = fmt.Sprintf("S%d · %c · %s · Prologue", season, 'A'+ri, name)
					}
				}
				carry := int32(0)
				if season == 2 {
					carry = r
				}
				targets = append(targets, storyTarget{Quest: ch.QuestIds[len(ch.QuestIds)-1], Start: ch.QuestIds[0], Route: carry, Season: season, Label: label})
			}
		}
	}
	if len(targets) == 0 {
		return opError(fmt.Errorf("this game data has no main story"))
	}
	b, _ := json.Marshal(map[string]any{"ok": true, "targets": targets})
	return string(b)
}

//go:embed lunartear_pod.html
var lunarTearPodHTML string

//go:embed lunartear_pod_new.html
var lunarTearPodNewHTML string

//go:embed lunar_rewind.js
var lunarRewindScript string

// lunarTearPodPage is Pod Programs for a Lunar Tear server, in the look of
// Bunker's own: the programs that work there, which wait for the game to
// sign in, and the ones that need Bunker's server, shown but off. It comes in Pod Programs'
// two designs, as the launcher asks (the lunar_design cookie): the new one,
// or the classic one. Both run the same script on the same element ids.
func lunarTearPodPage(host string, dark, classic bool) string {
	theme := ""
	if dark {
		theme = ` data-theme="dark"`
	}
	page, fonts := lunarTearPodNewHTML, overview.FontFaces()
	if classic {
		page, fonts = lunarTearPodHTML, ""
	}
	return strings.NewReplacer("{{THEME}}", theme, "{{HOST}}", html.EscapeString(host), "{{FONTS}}", fonts, "{{REWIND}}", lunarRewindScript).Replace(page)
}
