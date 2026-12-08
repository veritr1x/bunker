package mobile

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"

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
//	                                  screen requested, 0 before the first (title_watch.go)}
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
		tag := ""
		if b, e := os.ReadFile(pack); e == nil {
			sum := sha256.Sum256(b)
			tag = hex.EncodeToString(sum[:])
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{"platform": platform, "display": text("display.conf"), "controller": text("controller.conf"),
			"clientDays": generation, "text": tag, "title": titleRequested()})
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

// titleRequested is the server's last return to the title screen (bunker_title.go).
var titleRequested = interceptor.TitleRequested
