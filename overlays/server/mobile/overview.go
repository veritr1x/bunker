package mobile

import "lunar-tear/server/mobile/overview"

// LauncherHome renders local navigation even before the first player signs in.
// Native import, update and connection controls remain with their hosts.
func LauncherHome(data, assets, tools string) string {
	// All hosts call from a worker. A concurrent database check during
	// startup must not be mistaken for a missing local player.
	lifecycle.Lock()
	if forwarding != nil {
		lifecycle.Unlock()
		return ""
	}
	snapshot, err := overview.Read(data)
	lifecycle.Unlock()
	if err != nil {
		// Never borrow a previous player when this device has no session.
		snapshot = overview.Guest()
	}
	defer releaseMemorySoon()
	html, err := snapshot.Render(data, assets, tools)
	if err != nil {
		return ""
	}
	return html
}
