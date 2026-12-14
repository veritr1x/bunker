package memorydb

import (
	"bytes"
	"crypto/aes"
	"fmt"
	"io"
	"os"
	"runtime"
)

// Windows blocks renaming a replacement master over a file held open by
// the server. Retain the encrypted bytes Init already read on that platform.
// Other platforms keep their existing lazy file-backed reads.
func masterSource(f *os.File, encrypted []byte) io.ReaderAt {
	if runtime.GOOS == "windows" {
		f.Close()
		return bytes.NewReader(encrypted)
	}
	return f
}

// Reader is a private view of an installed master file. Unlike Init, it
// never changes the server's live tables. Use it for short, read-only work
// such as the launcher, which can run before or alongside the server.
type Reader struct {
	tableFile
	// The desktop server can use an in-memory ReaderAt for tableFile.
	// Keep ownership of the launcher's short-lived handle separate.
	source *os.File
}

func OpenReader(path string) (*Reader, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	r := &Reader{tableFile: tableFile{file: f}, source: f}
	if err := r.index(); err != nil {
		f.Close()
		return nil, err
	}
	return r, nil
}

func (r *Reader) index() error {
	stat, err := r.source.Stat()
	if err != nil {
		return err
	}
	size := stat.Size()
	if size <= 0 || size%aes.BlockSize != 0 || !stat.Mode().IsRegular() {
		return fmt.Errorf("invalid master data file")
	}
	// The 607-entry index fits in the first 64 KiB. Decrypt only this
	// prefix and the individual tables requested by the caller.
	prefix, err := r.read(0, int(min(size, 64<<10)))
	if err != nil {
		return err
	}
	toc, remaining, err := parseHeader(prefix)
	if err != nil {
		return err
	}
	r.base = len(prefix) - len(remaining)
	for name, span := range toc {
		if span[0] < 0 || span[1] < 0 || int64(span[0]) > size-int64(r.base)-int64(span[1]) {
			return fmt.Errorf("table %q lies outside the file", name)
		}
	}
	r.toc = toc
	return nil
}

func (r *Reader) Close() error { return r.source.Close() }

func ReadFrom[T any](r *Reader, key string) ([]T, error) {
	span, ok := r.toc[key]
	if !ok {
		return nil, fmt.Errorf("table %q not found in master data", key)
	}
	raw, err := r.read(r.base+span[0], span[1])
	if err != nil {
		return nil, err
	}
	return decompressAndUnmarshal[T](raw)
}
