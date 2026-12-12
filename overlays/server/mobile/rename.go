package mobile

import (
	"errors"
	"os"
	"runtime"
	"syscall"
	"time"
)

// renameWait is how long Rename keeps trying on Windows.
var renameWait = 30 * time.Second

// Rename is os.Rename that waits for other programs on Windows. There a file
// or folder cannot be renamed while another process has it, or a file inside
// it, open. A virus scanner or the search indexer opens new files for a
// moment after they are written, so the rename of a folder that was just
// filled is refused although nothing is wrong. Rename tries again until the
// other program lets go or renameWait has passed, then returns the last error.
func Rename(from, to string) error {
	e := os.Rename(from, to)
	if runtime.GOOS != "windows" {
		return e
	}
	pause, end := 50*time.Millisecond, time.Now().Add(renameWait)
	for e != nil && heldByAnother(e) && time.Now().Before(end) {
		time.Sleep(pause)
		if pause < time.Second {
			pause *= 2
		}
		e = os.Rename(from, to)
	}
	return e
}

// heldByAnother reports Windows' "access is denied" (5) and "used by another
// process" (32), the two errors a rename gets while a file is open elsewhere.
func heldByAnother(e error) bool {
	return errors.Is(e, syscall.Errno(5)) || errors.Is(e, syscall.Errno(32))
}
