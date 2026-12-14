// Package testlinks probes the test filesystem's link capabilities.
package testlinks

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"syscall"
	"testing"
)

// Symbolic allows Windows accounts without Create symbolic links to exercise
// the hard-link cache used on those machines. All other errors fail the test.
func Symbolic(t *testing.T) bool {
	t.Helper()
	if runtime.GOOS != "windows" {
		return true
	}
	const privilegeNotHeld = syscall.Errno(1314)
	err := os.Symlink("target", filepath.Join(t.TempDir(), "probe"))
	if errors.Is(err, privilegeNotHeld) {
		t.Log("Windows denied symbolic links; checking the unprivileged cache path")
		return false
	}
	if err != nil {
		t.Fatal(err)
	}
	return true
}
