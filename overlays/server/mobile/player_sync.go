package mobile

import (
	"bytes"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"time"
)

// Keep remote overrides separate from personal files and local pack approvals.
func (f *forwarder) refreshPlayer(dir string) error {
	f.profileMu.Lock()
	defer f.profileMu.Unlock()
	target := filepath.Join(dir, "remote-player.conf")
	client := http.Client{Timeout: 4 * time.Second, Transport: &http.Transport{DisableKeepAlives: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, err := client.Get("http://" + local(8080) + "/bunker/player")
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode != 200 && res.StatusCode != 204 {
		return fmt.Errorf("player settings: %d", res.StatusCode)
	}
	raw, err := io.ReadAll(io.LimitReader(res.Body, 8193))
	if err != nil || len(raw) > 8192 {
		return fmt.Errorf("invalid player settings")
	}
	select {
	case <-f.done:
		return nil
	default:
	}
	// This marker is only a launcher hint. The server rechecks ownership
	// and the handoff grant at Auth, even when the file is out of date.
	marker := filepath.Join(dir, "remote-player.ready")
	ready := res.Header.Get("X-Bunker-Ready") == "1"
	if !ready {
		if err := place(marker, nil); err != nil {
			return err
		}
	}
	if len(raw) == 0 {
		if err := place(target, nil); err != nil {
			return err
		}
	} else if old, err := os.ReadFile(target); err != nil || !bytes.Equal(old, raw) {
		text := string(raw)
		if err := place(target, &text); err != nil {
			return err
		}
	}
	if ready {
		if _, err := os.Stat(marker); os.IsNotExist(err) {
			text := "ready"
			if err = place(marker, &text); err != nil {
				return err
			}
		}
	}
	return f.syncMedia(dir, res.Header.Get("X-Bunker-Media"))
}
