package mobile

import (
	"os"
	"path/filepath"
	"strings"
	"time"

	"lunar-tear/server/mobile/overview"
)

// The launcher's home on a Lunar Tear server. The save is on that server and
// Bunker cannot read it there, so the home shows the player from the copy of
// the save on this device (MirrorSave): name, level, gems, gold, stamina, the
// story's chapter, missions and the collection. Once the game has signed in
// the copy is taken again first, so the figures are the server's own.

// mirrorHost names the file beside the copy that holds the server it is from.
const mirrorHost = "host"

// homeCopyAge is how old the copy may be before the home takes it again, and
// homeCopyWait how long the home waits for that before it shows the copy it has.
const (
	homeCopyAge  = 20 * time.Second
	homeCopyWait = 5 * time.Second
)

func currentForward() *forwarder {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	return forwarding
}

// lunarTearPlayer is the player for the launcher's home while this device
// plays on a Lunar Tear server, or nil: on Bunker's server, before a first
// copy, or when the copy is from another server.
func lunarTearPlayer() *overview.Snapshot {
	if !lifecycle.TryLock() {
		return nil // starting or stopping: the home must not wait for that
	}
	f := forwarding
	lifecycle.Unlock()
	saves := deviceSaves()
	if f == nil || saves == "" || f.server(false) != serverLunarTear {
		return nil
	}
	dir := filepath.Join(saves, MirrorDir)
	if f.gameUUID() != "" {
		refreshCopy(dir, saves)
	}
	from, err := os.ReadFile(filepath.Join(dir, mirrorHost))
	if err != nil || strings.TrimSpace(string(from)) != f.host {
		return nil
	}
	player, err := overview.ReadCopy(dir)
	if err != nil {
		return nil
	}
	return player
}

// refreshCopy takes the copy again when it is older than homeCopyAge, unless
// a Pod Programs action is at work. It gives up waiting after homeCopyWait;
// the copy then still finishes, for the next time the home is shown.
func refreshCopy(dir, saves string) {
	if info, err := os.Stat(filepath.Join(dir, "game.db")); err == nil && time.Since(info.ModTime()) < homeCopyAge {
		return
	}
	if !podBusy.TryLock() {
		return
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		defer podBusy.Unlock()
		MirrorSave("", saves)
	}()
	select {
	case <-done:
	case <-time.After(homeCopyWait):
	}
}
