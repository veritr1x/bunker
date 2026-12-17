package mobile

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

const sceneIndex = "external-scenes.bin"
const cameraCode = "camera-v1.wasm"
const gameCode = "game-v1.bin"

var mediaName = regexp.MustCompile(`^[0-9a-f]{64}\.(png|jpg|jpeg|field|mp3|ogg|wav)$`)

func digest(raw []byte) string { h := sha256.Sum256(raw); return hex.EncodeToString(h[:]) }
func (m *multiStore) media(device string) (string, bool, map[string]map[string]string) {
	data, err := os.ReadFile(filepath.Join(m.root, "shared-media.json"))
	if err != nil || len(data) > 1<<20 {
		return "", false, nil
	}
	var files map[string]map[string]string
	if json.Unmarshal(data, &files) != nil || len(files["windows"]) == 0 {
		return "", false, nil
	}
	version := digest(data)
	var approved string
	_ = m.accounts.QueryRow("SELECT revision FROM media_approval WHERE device=?", device).Scan(&approved)
	return version, version == approved, files
}

func blobName(name, hash string) (string, bool) {
	if name == sceneIndex || name == cameraCode || name == gameCode {
		raw, err := hex.DecodeString(hash)
		return hash, err == nil && len(raw) == 32
	}
	return name, mediaName.MatchString(name) && name[:64] == hash
}

func (m *multiStore) serveMedia(w http.ResponseWriter, r *http.Request, device string) {
	rev, approved, files := m.media(device)
	parts := strings.Split(strings.TrimPrefix(r.URL.Path, "/bunker/media/"), "/")
	if r.Method != "GET" || !approved || len(parts) != 3 || parts[0] != rev {
		http.NotFound(w, r)
		return
	}
	entries, ok := files[parts[1]]
	if !ok {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	if parts[2] == "manifest" {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(entries)
		return
	}
	key, ok := blobName(parts[2], entries[parts[2]])
	if !ok {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	http.ServeFile(w, r, filepath.Join(m.root, "shared-blobs", key))
}

// Verify all content before publishing a story index or opt-in sandbox program.
// Native libraries and replacement game bundles never enter this cache.
func (f *forwarder) syncMedia(dir, rev string) error {
	dir = filepath.Join(dir, "shared-mods")
	index := filepath.Join(dir, sceneIndex)
	camera := filepath.Join(dir, cameraCode)
	game := filepath.Join(dir, gameCode)
	stamp := filepath.Join(dir, "revision")
	if rev != "" {
		if b, e := os.ReadFile(stamp); e == nil && string(b) == rev {
			return nil
		}
	}
	for _, path := range []string{stamp, index, camera, game} {
		if err := place(path, nil); err != nil {
			return err
		}
	}
	if rev == "" {
		return nil
	}
	if b, err := hex.DecodeString(rev); err != nil || len(b) != 32 {
		return errors.New("bad media revision")
	}
	prefix := "http://" + local(8080) + "/bunker/media/" + rev + "/" + syncPlatform + "/"
	client := http.Client{Timeout: 60 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	get := func(name string, max int64) ([]byte, error) {
		resp, e := client.Get(prefix + name)
		if e != nil {
			return nil, e
		}
		defer resp.Body.Close()
		if resp.StatusCode != 200 {
			return nil, fmt.Errorf("shared media HTTP %d", resp.StatusCode)
		}
		data, err := io.ReadAll(io.LimitReader(resp.Body, max+1))
		if err != nil || int64(len(data)) > max {
			return nil, errors.New("invalid shared file")
		}
		return data, nil
	}
	manifest, err := get("manifest", 1<<20)
	if err != nil {
		return err
	}
	var entries map[string]string
	if json.Unmarshal(manifest, &entries) != nil || len(entries) > 1024 || (entries[sceneIndex] == "" && entries[cameraCode] == "" && entries[gameCode] == "") {
		return errors.New("invalid shared catalog")
	}
	budget := int64(256 << 20)
	var encoded, code, script []byte
	for name, hash := range entries {
		if _, ok := blobName(name, hash); !ok {
			return errors.New("invalid shared media name")
		}
		limit := budget
		if name == sceneIndex {
			limit = min(limit, 16<<20)
		} else if name == cameraCode {
			limit = min(limit, 512<<10)
		} else if name == gameCode {
			limit = min(limit, 524288+16384)
		}
		data, e := get(name, limit)
		if e != nil {
			return e
		}
		if digest(data) != hash {
			return errors.New("shared media digest mismatch")
		}
		budget -= int64(len(data))
		if name == sceneIndex {
			if !bytes.HasPrefix(data, []byte("RCS")) {
				return errors.New("invalid shared story")
			}
			encoded = data
		} else if name == cameraCode {
			if !bytes.HasPrefix(data, []byte("\x00asm\x01\x00\x00\x00")) {
				return errors.New("invalid camera program")
			}
			code = data
		} else if name == gameCode {
			if !bytes.HasPrefix(data, []byte("RGH1")) {
				return errors.New("invalid game program")
			}
			script = data
		} else {
			value := string(data)
			if e := place(filepath.Join(dir, "external-files", name), &value); e != nil {
				return e
			}
		}
	}
	select {
	case <-f.done:
		return nil
	default:
	}
	for path, data := range map[string][]byte{index: encoded, camera: code, game: script} {
		if data == nil {
			continue
		}
		value := string(data)
		if err = place(path, &value); err != nil {
			_ = place(index, nil)
			_ = place(camera, nil)
			_ = place(game, nil)
			return err
		}
	}
	return place(stamp, &rev)
}
