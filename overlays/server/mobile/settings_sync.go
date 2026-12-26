package mobile

import (
	"cmp"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"time"
)

// syncPlatform is whose settings this device fetches: its own game's.
var syncPlatform = runtime.GOOS

// Sync, while Forward runs, fetches this device's settings from the computer's
// server (devices.go) and writes them where the game and the launcher already
// read them, so the next Play uses them: Display and Controller in toolsDir
// (display.conf and controller.conf, removed when the computer keeps none),
// the day markers cleared through savesDir/client-days.reset, and the
// language pack at serverRoot/translation/active.json. The computer's choices
// replace this device's. Returns "" or the reason.
//
// The day markers are the game's own, kept on the device: they are cleared
// the first time it plays on a server (they came from another save), and then
// each time that server counted a clearing since this device last looked.
// toolsDir/client-days.seen keeps the server and its count, so a restarted
// app clears nothing more, and another server clears them again. The server
// is known by the ID it gives ("server"), whatever name it was reached by, or
// by that name when it is an older one that gives none.
//
// reincomp's players sync through bunker-server -forward, with no serverRoot:
// they keep no language pack.
func Sync(toolsDir, savesDir, serverRoot string) string {
	lifecycle.Lock()
	host := ""
	var paired *forwarder
	f := forwarding
	if forwarding != nil {
		host = forwarding.host
		if forwarding.paired != nil {
			paired = forwarding
			if err := forwarding.paired.identify(toolsDir); err != nil {
				lifecycle.Unlock()
				return err.Error()
			}
		}
	}
	lifecycle.Unlock()
	if host == "" {
		return "Not playing on a computer's server"
	}
	titleSaves.Store(&savesDir) // title_watch.go
	if toolsDir != "" {
		deviceTools.Store(toolsDir) // lunartear_look.go: the names of the game's things
	}
	if paired != nil {
		paired.playerSaves.Store(&savesDir)
		if err := paired.refreshPlayer(savesDir); err != nil {
			return err.Error()
		}
	}
	settings := func() error { return syncSettings(host, toolsDir, savesDir, serverRoot) }
	if f.server(true) == serverLunarTear {
		settings = func() error { return syncLunarTear(host, toolsDir, savesDir) }
	}
	if e := settings(); e != nil {
		log.Printf("[Sync] %v", e)
		return e.Error()
	}
	return ""
}

func syncSettings(host, toolsDir, savesDir, serverRoot string) error {
	// A plain timeout: a device that cannot sync plays with the files it has.
	get := func(path string, limit int64, wait time.Duration) ([]byte, int, error) {
		resp, e := (&http.Client{Timeout: wait}).Get("http://" + local(8080) + path)
		if e != nil {
			return nil, 0, fmt.Errorf("the computer's server did not answer: %w", e)
		}
		defer resp.Body.Close()
		b, e := io.ReadAll(io.LimitReader(resp.Body, limit+1))
		if e == nil && int64(len(b)) > limit {
			e = fmt.Errorf("%s is larger than %d bytes", path, limit)
		}
		return b, resp.StatusCode, e
	}
	body, code, e := get("/bunker/settings/"+syncPlatform, 1<<20, 2*time.Second)
	if e != nil {
		return e
	}
	if code != http.StatusOK {
		return fmt.Errorf("the computer's server has no settings for devices (%d); start it with -listen", code)
	}
	var s struct {
		Display, Controller *string
		ClientDays          int64
		Text, Server        string
	}
	if e := json.Unmarshal(body, &s); e != nil {
		return fmt.Errorf("settings: %w", e)
	}
	for name, text := range map[string]*string{"display.conf": s.Display, "controller.conf": s.Controller} {
		if e := place(filepath.Join(toolsDir, name), text); e != nil {
			return e
		}
	}
	generation := cmp.Or(s.Server, host) + " " + strconv.FormatInt(s.ClientDays, 10)
	if e := clearDaysOnce(filepath.Join(toolsDir, "client-days.seen"), savesDir, generation); e != nil {
		return e
	}
	if serverRoot == "" {
		return nil
	}
	pack := filepath.Join(serverRoot, "translation", "active.json")
	have := ""
	if b, e := os.ReadFile(pack); e == nil {
		sum := sha256.Sum256(b)
		have = hex.EncodeToString(sum[:])
	}
	switch {
	case s.Text == have:
	case s.Text == "":
		return place(pack, nil)
	default:
		b, code, e := get("/bunker/text", 64<<20, 30*time.Second)
		if e != nil {
			return e
		}
		if code != http.StatusOK || !json.Valid(b) {
			return fmt.Errorf("the computer's language pack could not be read (%d)", code)
		}
		text := string(b)
		return place(pack, &text)
	}
	return nil
}

// clearDaysOnce asks the game to clear its day markers (client-days.reset in
// savesDir) unless seen already holds this generation, which it then keeps.
func clearDaysOnce(seen, savesDir, generation string) error {
	if b, _ := os.ReadFile(seen); string(b) == generation {
		return nil
	}
	empty := ""
	if e := place(filepath.Join(savesDir, "client-days.reset"), &empty); e != nil {
		return e
	}
	return place(seen, &generation)
}

// place writes text to path through a temporary file, or removes path for nil.
func place(path string, text *string) error {
	if text == nil {
		if e := os.Remove(path); e != nil && !os.IsNotExist(e) {
			return e
		}
		return nil
	}
	if e := os.MkdirAll(filepath.Dir(path), 0o755); e != nil {
		return e
	}
	tmp := path + ".tmp"
	if e := os.WriteFile(tmp, []byte(*text), 0o644); e != nil {
		return e
	}
	return os.Rename(tmp, path)
}
