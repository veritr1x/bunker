package mobile

import (
	"bytes"
	"io"
	"log"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"lunar-tear/server/mobile/bundleplatform"
)

func dump7z(t *testing.T) []byte {
	t.Helper()
	data, err := os.ReadFile("testdata/dump.7z")
	if err != nil {
		t.Fatal(err)
	}
	// The first solid block is a stored LZMA2 chunk holding two 10-byte
	// entries. Leave the index intact so these tests exercise extraction.
	if len(data) < 32 || !bytes.HasPrefix(data[32:], []byte("\x01\x00\x13bundle-onebundle-two\x00")) {
		t.Fatal("unexpected test archive layout")
	}
	return data
}

func TestLocal7zDiagnostics(t *testing.T) {
	onDevice(t, bundleplatform.Android)
	for _, tc := range []struct {
		name, message, diagnostic string
		completed                 int64
		change                    func([]byte) []byte
	}{
		{"incomplete copy", "Finish downloading", "incomplete=true", 0, func(b []byte) []byte { return b[:len(b)-10] }},
		{"bad index", "file list", "incomplete=false", 0, func(b []byte) []byte { b[8] ^= 1; return b }},
		// Previously this accepted four bytes, then showed "sevenzip: read
		// error: sevenzip: error seeking: EOF" when opening the second file.
		{"early end", "ended early", "read=4 expected=10", 0, func(b []byte) []byte { b[34], b[39] = 3, 0; return b }},
		// At the last file in a block there is no next seek to catch this.
		{"missing last entry", "ended early", "read=0 expected=10", 1, func(b []byte) []byte { b[34], b[45] = 9, 0; return b }},
		{"changed bytes", "integrity check", "expected_crc=cfa5ffc2", 0, func(b []byte) []byte { b[35] ^= 1; return b }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data := tc.change(dump7z(t))
			var logged bytes.Buffer
			defer log.SetOutput(log.Writer())
			log.SetOutput(&logged)
			resetProgress()
			err := extractArchive(bytes.NewReader(data), int64(len(data)), t.TempDir(), extractOptions{free: 1 << 50, workers: 1})
			if err == nil || !strings.Contains(err.Error(), tc.message) || strings.Contains(err.Error(), "sevenzip:") {
				t.Fatalf("player message: %v", err)
			}
			if tc.name != "incomplete copy" && !strings.Contains(err.Error(), "Export logs") {
				t.Fatalf("no reporting instructions: %v", err)
			}
			if !strings.Contains(logged.String(), tc.diagnostic) {
				t.Fatalf("missing %q in %s", tc.diagnostic, &logged)
			}
			if importFiles.Load() != tc.completed {
				t.Fatalf("bad file counted as complete: %s", ImportProgress())
			}
		})
	}
}

// The index and physical size are correct, but the provider stops supplying
// bytes at the start of the first data block.
type unreadableBlock struct{ io.ReaderAt }

func (r unreadableBlock) ReadAt(p []byte, off int64) (int, error) {
	if off == 32 {
		return 0, io.EOF
	}
	return r.ReaderAt.ReadAt(p, off)
}

func TestLocal7zStorageFailure(t *testing.T) {
	data := dump7z(t)
	var logged bytes.Buffer
	defer log.SetOutput(log.Writer())
	log.SetOutput(&logged)
	resetProgress()
	err := extractArchive(unreadableBlock{bytes.NewReader(data)}, int64(len(data)), t.TempDir(), extractOptions{free: 1 << 50})
	if err == nil || !strings.Contains(err.Error(), "storage") || strings.Contains(err.Error(), "damaged") {
		t.Fatalf("storage failure on a good archive: %v", err)
	}
	if !strings.Contains(logged.String(), "offset=32 read=0") {
		t.Fatalf("missing storage offset: %s", &logged)
	}
}

func TestArchiveFdLogsShortEntry(t *testing.T) {
	onDevice(t, bundleplatform.Android)
	data := dump7z(t)
	data[32] = 0 // end of the first block, before either file
	name := filepath.Join(t.TempDir(), "private-name.7z")
	if err := os.WriteFile(name, data, 0600); err != nil {
		t.Fatal(err)
	}
	f, err := os.Open(name)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	dir := t.TempDir()
	defer closeLog()
	if msg := SetLogDir(dir); msg != "" {
		t.Fatal(msg)
	}
	if msg := ImportArchiveFd(int(f.Fd()), t.TempDir()); !strings.Contains(msg, "Export logs") || strings.Contains(msg, "sevenzip:") {
		t.Fatalf("phone message: %q", msg)
	}
	raw, err := os.ReadFile(filepath.Join(dir, logName))
	if err != nil || !bytes.Contains(raw, []byte("block=0 entry=5 read=0 expected=10")) || bytes.Contains(raw, []byte("private-name")) {
		t.Fatalf("server.log: %s (%v)", raw, err)
	}
}

func TestImportLinkDoesNotKeepShort7zBlock(t *testing.T) {
	data := dump7z(t)
	data[34], data[45] = 9, 0
	path := filepath.Join(t.TempDir(), "dump.7z")
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	stage := t.TempDir()
	if msg := ImportLink(serveFile(t, path), stage, 1<<50); !strings.Contains(msg, "download failed") {
		t.Fatalf("short entry: %q", msg)
	}
	if record := loadLinkRecord(stage); record == nil || record.done(0) {
		t.Fatal("the broken block must be retried")
	}
}
