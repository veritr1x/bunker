package mobile

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"lunar-tear/server/internal/interceptor"
)

// What the devices that play on a computer's server (-listen) fetch from it
// on the assets port before Play: their platform's Display and Controller
// settings, the generation of the game's day markers, and the launcher's
// language pack. Pod Programs keep them beside the save (android_platforms.py)
// and the pack beside the game files; each device writes them where its game
// and launcher read them (Sync). The routes only read files at fixed names.
//
//	GET /bunker/settings/<platform>   android, ios, or windows and linux (reincomp's players):
//	                                  {"platform": the one asked for, "display": display.conf's text or null,
//	                                  "controller": controller.conf's or null (null: the game's own defaults),
//	                                  "clientDays": the generation, "text": the pack's SHA-256 in hex, "" when
//	                                  none is applied, "title": changes with each return to the title
//	                                  screen requested, 0 before the first (title_watch.go), "server": this
//	                                  save folder's own ID, the same by every name the computer is reached by}
//	GET /bunker/text                  the pack (translation/active.json); 404 when none is applied
func deviceRoutes(mux *http.ServeMux, dataRoot, assetRoot string) {
	pack := filepath.Join(assetRoot, "translation", "active.json")
	mux.HandleFunc("GET /bunker/settings/{platform}", func(w http.ResponseWriter, r *http.Request) {
		platform := r.PathValue("platform")
		switch platform {
		case "android", "ios", "windows", "linux":
		default:
			http.NotFound(w, r)
			return
		}
		text := func(name string) *string {
			b, e := os.ReadFile(filepath.Join(dataRoot, "platforms", platform, name))
			if e != nil {
				return nil
			}
			s := string(b)
			return &s
		}
		days, _ := os.ReadFile(filepath.Join(dataRoot, "client-days.generation"))
		generation, _ := strconv.ParseInt(strings.TrimSpace(string(days)), 10, 64)
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{"platform": platform, "display": text("display.conf"), "controller": text("controller.conf"),
			"clientDays": generation, "text": packTag(pack), "title": titleRequested(), "server": serverID(dataRoot)})
	})
	mux.HandleFunc("GET /bunker/text", func(w http.ResponseWriter, r *http.Request) {
		b, e := os.ReadFile(pack)
		if e != nil {
			if !os.IsNotExist(e) {
				log.Printf("[Devices] language pack: %v", e)
			}
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.Write(b)
	})
}

// packTag is the pack's SHA-256 in hex, "" without one. Every device asks every
// two seconds (title_watch.go), so the pack is read again only when its size or
// time changed.
func packTag(pack string) string {
	info, e := os.Stat(pack)
	if e != nil {
		return ""
	}
	tagged.Lock()
	defer tagged.Unlock()
	if tagged.tag == "" || tagged.pack != pack || tagged.size != info.Size() || !tagged.time.Equal(info.ModTime()) {
		b, e := os.ReadFile(pack)
		if e != nil {
			return ""
		}
		sum := sha256.Sum256(b)
		tagged.pack, tagged.size, tagged.time, tagged.tag = pack, info.Size(), info.ModTime(), hex.EncodeToString(sum[:])
	}
	return tagged.tag
}

var tagged struct {
	sync.Mutex
	pack, tag string
	size      int64
	time      time.Time
}

// serverID names this save folder to the devices (server.id, made once), so
// one that reaches the computer by another name knows the same server (Sync).
func serverID(dataRoot string) string {
	tagged.Lock()
	defer tagged.Unlock()
	path := filepath.Join(dataRoot, "server.id")
	if b, e := os.ReadFile(path); e == nil && len(b) > 0 {
		return strings.TrimSpace(string(b))
	}
	id := make([]byte, 8)
	rand.Read(id)
	text := hex.EncodeToString(id)
	if e := place(path, &text); e != nil {
		log.Printf("[Devices] server ID: %v", e)
		return ""
	}
	return text
}

// titleRequested is the server's last return to the title screen (bunker_title.go).
var titleRequested = interceptor.TitleRequested
