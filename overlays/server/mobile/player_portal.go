package mobile

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"html/template"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

//go:embed player_portal.html
var playerPage string

var csrfKey = []byte(rand.Text())

func formToken(device string) string {
	mac := hmac.New(sha256.New, csrfKey)
	mac.Write([]byte(device))
	return hex.EncodeToString(mac.Sum(nil))
}

type preference struct{ Key, Label, Scope, Effective, Player, Device string }
type pairedDevice struct {
	ID, Label    string
	Active, Here bool
}
type playerView struct {
	Media                                      string
	Approved                                   bool
	Token, Account, Revision, Playing, Message string
	Devices                                    []pairedDevice
	Options                                    []preference
	PlayerRev, DeviceRev                       int
	Packs                                      []string
}

var clientKeys = []preference{
	{Key: "realTimeBattles", Label: "Real-time battles"},
	{Key: "freeCamera", Label: "Free camera"},
	{Key: "skipStartup", Label: "Skip startup"},
	{Key: "skipMamaNews", Label: "Skip Mama’s daily news"},
	{Key: "hideRewardCounts", Label: "Hide reward counts"},
	{Key: "hideRoulette", Label: "Hide roulette"},
	{Key: "noDeath", Label: "No death"},
	{Key: "oneHit", Label: "One hit"},
	{Key: "zeroCooldown", Label: "Zero cooldown"},
	{Key: "storyBattles", Label: "Battle mods in story battles"},
}

func overrides(raw string) map[string]bool {
	var result map[string]bool
	if json.Unmarshal([]byte(raw), &result) != nil {
		return nil
	}
	return result
}

func option(m map[string]bool, k string) string {
	if v, ok := m[k]; ok {
		if v {
			return "on"
		}
		return "off"
	}
	return ""
}

func (m *multiStore) preferences(device string, view *playerView) (string, error) {
	var a, b string
	err := m.accounts.QueryRow(`SELECT a.options,d.options,a.revision,d.revision FROM accounts a JOIN devices d ON a.name=d.account WHERE d.id=? AND a.name=?`, device, view.Account).Scan(&a, &b, &view.PlayerRev, &view.DeviceRev)
	if err != nil {
		return "", err
	}
	player, local := overrides(a), overrides(b)
	data, _ := os.ReadFile(filepath.Join(m.root, "player-defaults.json"))
	defaults := overrides(string(data))
	if defaults == nil {
		defaults = make(map[string]bool)
	}
	// A published pack can only supply typed client settings. No paths, native
	// plugin approvals, server rule changes or library names cross this boundary.
	var out []string
	data, _ = os.ReadFile(filepath.Join(m.root, "external-player.conf"))
	for _, line := range strings.Split(string(data), "\n") {
		k, v, ok := strings.Cut(strings.TrimSpace(line), "=")
		if !ok {
			continue
		}
		if strings.HasPrefix(k, "follow.") {
			if n, err := strconv.Atoi(v); err == nil && len(k) < 48 {
				out = append(out, fmt.Sprintf("%s=%d", k, n))
			}
		} else if v == "0" || v == "1" {
			defaults[k] = v == "1"
		}
	}
	for _, item := range clientKeys {
		item.Effective, item.Scope = option(defaults, item.Key), "Server"
		item.Player, item.Device = option(player, item.Key), option(local, item.Key)
		if item.Player != "" {
			item.Effective, item.Scope = item.Player, "Player"
		}
		if item.Device != "" {
			item.Effective, item.Scope = item.Device, "Device"
		}
		if item.Effective == "" {
			item.Effective, item.Scope = "local", "Installation"
		} else {
			out = append(out, item.Key+"="+map[string]string{"off": "0", "on": "1"}[item.Effective])
		}
		view.Options = append(view.Options, item)
	}
	sort.Strings(out)
	return strings.Join(out, "\n") + "\n", nil
}

func (m *multiStore) saveOptions(r *http.Request, name, device string) error {
	options := map[string]bool{}
	for _, item := range clientKeys {
		switch v := r.PostForm.Get(item.Key); v {
		case "on", "off":
			options[item.Key] = v == "on"
		case "inherit":
		default:
			return fmt.Errorf("missing option")
		}
	}
	raw, _ := json.Marshal(options)
	rev, err := strconv.Atoi(r.PostForm.Get("rev"))
	if err != nil {
		return err
	}
	var result sql.Result
	switch r.PostForm.Get("scope") {
	case "player":
		result, err = m.accounts.Exec("UPDATE accounts SET options=?,revision=revision+1 WHERE name=? AND revision=? AND EXISTS(SELECT 1 FROM devices WHERE id=? AND account=?)", string(raw), name, rev, device, name)
	case "device":
		result, err = m.accounts.Exec("UPDATE devices SET options=?,revision=revision+1 WHERE id=? AND account=? AND revision=?", string(raw), device, name, rev)
	default:
		return fmt.Errorf("invalid scope")
	}
	if err != nil {
		return err
	}
	if n, _ := result.RowsAffected(); n != 1 {
		return fmt.Errorf("settings changed")
	}
	return nil
}

func (m *multiStore) portal() http.Handler {
	page := template.Must(template.New("player").Parse(playerPage))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'; base-uri 'none'")
		device := certID(r.TLS)
		if device == "" || r.Host != local(8090) {
			http.Error(w, "Open Pod Programs from the launcher", 403)
			return
		}
		name, _, _ := m.identity(device)
		view := playerView{Account: name, Token: formToken(device)}
		conflict := func() { http.Error(w, "This page changed. Reopen Pod Programs and try again.", 409) }
		if r.Method == "POST" {
			r.Body = http.MaxBytesReader(w, r.Body, 8192)
			if r.Header.Get("Origin") != "http://"+r.Host || r.ParseForm() != nil || r.PostForm.Get("token") != view.Token {
				http.Error(w, "Reopen Pod Programs", 403)
				return
			}
			form := r.PostForm
			if name == "" {
				account := strings.ToLower(strings.TrimSpace(form.Get("name")))
				label := strings.TrimSpace(form.Get("label"))
				digest := sha256.Sum256([]byte(form.Get("password")))
				var expected []byte
				if r.URL.Path != "/login" || label == "" || len(label) > 80 || m.accounts.QueryRow("SELECT secret FROM accounts WHERE name=?", account).Scan(&expected) != nil || !hmac.Equal(expected, digest[:]) {
					http.Error(w, "Check the account, password and device name.", 403)
					return
				}
				if _, err := m.accounts.Exec("INSERT INTO devices(id,account,label) VALUES(?,?,?)", device, account, label); err != nil {
					conflict()
					return
				}
			} else {
				if form.Get("account") != name {
					conflict()
					return
				}
				switch r.URL.Path {
				case "/switch":
					p := m.slot(name)
					p.Lock()
					if p.revision != form.Get("revision") || p.active == device {
						p.Unlock()
						conflict()
						return
					}
					p.approved, p.until, p.revision = device, time.Now().Add(5*time.Minute), rand.Text()
					p.Unlock()
				case "/media":
					version, approved, _ := m.media(device)
					if version == "" || form.Get("version") != version {
						conflict()
						return
					}
					if approved {
						version = ""
					}
					if _, err := m.accounts.Exec("INSERT OR REPLACE INTO media_approval(device,revision) VALUES(?,?)", device, version); err != nil {
						conflict()
						return
					}
				case "/revoke":
					if err := m.logout(name, form.Get("id")); err != nil {
						conflict()
						return
					}
				case "/preferences":
					if err := m.saveOptions(r, name, device); err != nil {
						conflict()
						return
					}
				default:
					http.NotFound(w, r)
					return
				}
			}
			http.Redirect(w, r, "/", http.StatusSeeOther)
			return
		}
		if r.Method != "GET" {
			http.Error(w, "Method not allowed", 405)
			return
		}
		if name != "" {
			p := m.slot(name)
			p.Lock()
			active := p.active
			view.Revision = p.revision
			view.Media, view.Approved, _ = m.media(device)
			if p.approved == device && time.Now().Before(p.until) {
				view.Message = "Switch approved. Start the game on this device within five minutes."
			}
			p.Unlock()
			rows, err := m.accounts.Query("SELECT id,label FROM devices WHERE account=? ORDER BY label", name)
			if err != nil {
				conflict()
				return
			}
			defer rows.Close()
			for rows.Next() {
				var d pairedDevice
				if rows.Scan(&d.ID, &d.Label) != nil {
					conflict()
					return
				}
				d.Here, d.Active = d.ID == device, d.ID == active
				if d.Active && !d.Here {
					view.Playing = d.Label
				}
				view.Devices = append(view.Devices, d)
			}
			if _, err = m.preferences(device, &view); err != nil {
				conflict()
				return
			}
			if data, err := os.ReadFile(filepath.Join(m.root, "shared-packs.json")); err == nil {
				json.Unmarshal(data, &view.Packs)
			}
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		page.Execute(w, view)
	})
}

func onlyHealth(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path == "/companion/health" {
		healthHandler(w, r)
		return
	}
	http.NotFound(w, r)
}

func (m *multiStore) protectFiles(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/companion/health" || strings.HasPrefix(r.URL.Path, "/bunker/settings/") || r.URL.Path == "/bunker/text" {
			next.ServeHTTP(w, r)
			return
		}
		device := certID(r.TLS)
		name, _, err := m.identity(device)
		if r.URL.Path == "/bunker/player" {
			w.Header().Set("Cache-Control", "no-store")
			if err != nil {
				w.WriteHeader(204)
				return
			}
			result, err := m.preferences(device, &playerView{Account: name})
			if err != nil {
				http.Error(w, "Reopen settings", 409)
				return
			}
			p := m.slot(name)
			p.Lock()
			ready := p.active == "" || p.active == device || (p.approved == device && time.Now().Before(p.until))
			p.Unlock()
			if ready {
				w.Header().Set("X-Bunker-Ready", "1")
			}
			if version, approved, _ := m.media(device); approved {
				w.Header().Set("X-Bunker-Media", version)
			}
			fmt.Fprint(w, result)
			return
		}
		if err != nil {
			http.Error(w, "Sign in through Pod Programs", 403)
			return
		}
		if strings.HasPrefix(r.URL.Path, "/bunker/media/") {
			m.serveMedia(w, r, device)
			return
		}
		next.ServeHTTP(w, r)
	})
}
