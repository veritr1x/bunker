//go:build unix && (!linux || android)

package mobile

import "syscall"

// syncStorage writes everything buffered through to storage.
func syncStorage(_ string) error {
	syscall.Sync()
	return nil
}
