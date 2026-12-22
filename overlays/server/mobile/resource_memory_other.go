//go:build (!windows && !linux) || android

package mobile

// Keep the four-worker cap on mobile, where free system memory does not
// describe the app's memory budget.
func availableMemory() uint64 { return 0 }
