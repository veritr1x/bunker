//go:build linux && !android

package mobile

import (
	"os"

	"golang.org/x/sys/unix"
)

// Flush the filesystem containing the extracted files before recording progress.
// A global sync can hang on unrelated FUSE mounts shared by Docker containers.
func syncStorage(stage string) error {
	dir, err := os.Open(stage)
	if err != nil {
		return err
	}
	defer dir.Close()
	return unix.Syncfs(int(dir.Fd()))
}
