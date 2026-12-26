package mobile

import (
	"database/sql"
	"errors"

	"lunar-tear/server/mobile/overview"
)

// LauncherHome renders local navigation even before the first player signs in.
// A host playing on another computer passes no data folder: the save is there,
// so the page shows navigation only, without this device's player.
func LauncherHome(data, assets, tools string) string {
	// Remember where this device's game data is, even when playing elsewhere
	// (data is then ""): the Lunar Tear Pod Programs page reads it to mirror
	// the save and to find the master data (lunartear_pod.go).
	if assets != "" {
		deviceAssets.Store(assets)
	}
	if tools != "" {
		deviceTools.Store(tools)
	}
	snapshot := overview.Guest()
	if data != "" {
		var ok bool
		if snapshot, ok = localPlayer(data); !ok {
			return ""
		}
	} else if player := lunarTearPlayer(); player != nil {
		snapshot = player
	}
	defer releaseMemorySoon()
	html, err := snapshot.Render(data, assets, tools)
	if err != nil {
		return ""
	}
	return html
}

// localPlayer reads this device's player, or a guest before the first sign-in.
// It is false while the device plays on a server elsewhere.
func localPlayer(data string) (*overview.Snapshot, bool) {
	// Start holds lifecycle until the server answers. The save can be read beside
	// it (a short read-only transaction), so the launcher need not wait to show.
	if !lifecycle.TryLock() {
		snapshot, err := overview.Read(data)
		if err == nil {
			return snapshot, true
		}
		if errors.Is(err, sql.ErrNoRows) {
			return overview.Guest(), true
		}
		// A database check during startup must not be mistaken for a missing player.
		lifecycle.Lock()
	}
	defer lifecycle.Unlock()
	if forwarding != nil {
		return nil, false
	}
	snapshot, err := overview.Read(data)
	if err != nil {
		// Never borrow a previous player when this device has no session.
		return overview.Guest(), true
	}
	return snapshot, true
}
