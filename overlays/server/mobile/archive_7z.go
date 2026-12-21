package mobile

import (
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"log"
	"os"
	"sync/atomic"

	"github.com/bodgit/sevenzip"
)

// A solid block can end in the middle of an entry with a plain EOF. If we
// accept it, the next File.Open fails seeking past the missing bytes, or the
// last entry silently goes into the install (and a link's resume record).
type checked7zEntry struct {
	file  *sevenzip.File
	index int
	io.ReadCloser
	read uint64
	crc  uint32
}

func (e *checked7zEntry) open() (io.ReadCloser, error) {
	r, err := e.file.Open()
	if err != nil {
		return nil, &archive7zError{"open", e, err}
	}
	e.ReadCloser = r
	return e, nil
}

func (e *checked7zEntry) Read(p []byte) (int, error) {
	n, err := e.ReadCloser.Read(p)
	e.read += uint64(n)
	// sevenzip reports zero when no per-file checksum is available.
	if e.file.CRC32 != 0 {
		e.crc = crc32.Update(e.crc, crc32.IEEETable, p[:n])
	}
	if err == nil {
		return n, nil
	}
	if err != io.EOF {
		return n, &archive7zError{"read", e, err}
	}
	if e.read != e.file.UncompressedSize {
		return n, &archive7zError{"length", e, io.ErrUnexpectedEOF}
	}
	if e.file.CRC32 != 0 && e.crc != e.file.CRC32 {
		return n, &archive7zError{"checksum", e, errors.New("file checksum mismatch")}
	}
	return n, io.EOF
}

// Only input failures are translated. Keep cancellation, free space, output
// errors and wrong-platform messages intact.
type archive7zError struct {
	step  string
	entry *checked7zEntry
	cause error
}

func (e *archive7zError) Error() string { return fmt.Sprintf("Cannot read the archive: %v", e.cause) }
func (e *archive7zError) Unwrap() error { return e.cause }

// A document provider can stop returning data before the advertised file
// size. Record that separately from EOF in the decompressed stream. A normal
// read across the physical end (e.g. sevenzip's signature scan) is fine.
type local7zSource struct {
	io.ReaderAt
	size  int64
	fault atomic.Pointer[shortRead]
}

type shortRead struct {
	offset    int64
	got, want int
	err       error
}

func (s *local7zSource) ReadAt(p []byte, off int64) (int, error) {
	n, err := s.ReaderAt.ReadAt(p, off)
	if n < len(p) && off >= 0 && int64(n) < s.size-off {
		s.fault.CompareAndSwap(nil, &shortRead{off, n, len(p), err})
	}
	return n, err
}

func storageReadFailure(size, off int64, got, want int, err error) error {
	var pathErr *os.PathError
	if errors.As(err, &pathErr) {
		err = pathErr.Err // keep the player's path out of the exported log
	}
	log.Printf("[Import] local archive storage size=%d offset=%d read=%d requested=%d: %v", size, off, got, want, err)
	return errors.New("Bunker couldn't read the file from storage. Save a copy in Downloads on this device and choose that copy.")
}

func extractLocal7z(f io.ReaderAt, size int64, stage string, opt extractOptions) error {
	src := &local7zSource{ReaderAt: f, size: size}
	err := extract7z(src, size, stage, opt)
	var failure *archive7zError
	if !errors.As(err, &failure) {
		return err
	}
	if r := src.fault.Load(); r != nil {
		return storageReadFailure(size, r.offset, r.got, r.want, r.err)
	}
	test := " Test this copy with ZArchiver or 7-Zip. If it fails, replace it."
	if devicePlatform != 0 {
		test += " If it passes, choose ⋮ → Export logs."
	}
	if e := failure.entry; e != nil {
		log.Printf("[Import] local 7z %s size=%d block=%d entry=%d read=%d expected=%d crc=%08x expected_crc=%08x: %v",
			failure.step, size, e.file.Stream, e.index, e.read, e.file.UncompressedSize, e.crc, e.file.CRC32, failure.cause)
		if failure.step == "checksum" {
			return errors.New("A file in this .7z failed its integrity check." + test)
		}
		if errors.Is(err, io.EOF) || errors.Is(err, io.ErrUnexpectedEOF) {
			return errors.New("The .7z data ended early." + test)
		}
		return errors.New("Bunker couldn't unpack this .7z." + test)
	}
	incomplete := incomplete7z(f, size)
	log.Printf("[Import] local 7z index size=%d incomplete=%t: %v", size, incomplete, failure.cause)
	if incomplete {
		return errors.New("This .7z looks incomplete. Finish downloading or copying it, then choose it again.")
	}
	return errors.New("Bunker couldn't read the file list in this .7z." + test)
}

// Trust the next-header offset and length only when the start header's CRC
// matches. Avoid adding untrusted offsets and overflowing the file size.
func incomplete7z(f io.ReaderAt, size int64) bool {
	var header [32]byte
	if size < int64(len(header)) {
		return true
	}
	if n, _ := f.ReadAt(header[:], 0); n != len(header) || crc32.ChecksumIEEE(header[12:]) != binary.LittleEndian.Uint32(header[8:]) {
		return false
	}
	remaining := uint64(size) - uint64(len(header))
	offset := binary.LittleEndian.Uint64(header[12:])
	return offset > remaining || binary.LittleEndian.Uint64(header[20:]) > remaining-offset
}
