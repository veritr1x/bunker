package mobile

import (
	"encoding/json"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"sync/atomic"
	"time"
)

// While this device plays on a computer's server, a change made in that
// computer's Pod Programs, from any browser, sends the game here back to its
// title screen at once, as one made on the device's own server does: the
// computer's settings route says when it last asked a game to return
// ("title", devices.go), and each new value writes the marker the game
// watches (title_now.c) in the saves folder Sync was given. The first value
// read was asked before this device came, so it does nothing.
var titlePoll = 2 * time.Second

// titleSaves is the saves folder of the last Sync, where the game looks for
// title.now; nothing is written before it is known.
var titleSaves atomic.Pointer[string]

func (f *forwarder) watchTitle(poll time.Duration, platform string) {
	client := &http.Client{Timeout: 2 * time.Second}
	var last int64
	known := false
	for {
		select {
		case <-f.done:
			return
		case <-time.After(poll):
		}
		if dir := f.playerSaves.Load(); dir != nil {
			_ = f.refreshPlayer(*dir)
		}
		if f.server(false) == serverLunarTear {
			continue // it keeps no settings, and nobody changes its game from Pod Programs
		}
		resp, e := client.Get("http://" + local(8080) + "/bunker/settings/" + platform)
		if e != nil {
			continue
		}
		var s struct{ Title int64 }
		e = json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&s)
		resp.Body.Close()
		if e != nil || resp.StatusCode != http.StatusOK || (known && s.Title == last) {
			continue
		}
		if known && s.Title != 0 {
			if saves := titleSaves.Load(); saves != nil {
				log.Print("[Title] the computer's server asked for the title screen")
				if e := os.WriteFile(filepath.Join(*saves, "title.now"), nil, 0o644); e != nil {
					log.Printf("[Title] marker: %v", e)
				}
			}
		}
		last, known = s.Title, true
	}
}
