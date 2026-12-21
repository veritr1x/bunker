package service

import (
	"bytes"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"lunar-tear/server/internal/gametime"
)

func viewMasterDir(t *testing.T, withView bool) string {
	t.Helper()
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "20240404193219.bin.e"), []byte("loop"), 0o600)
	if withView {
		os.WriteFile(filepath.Join(dir, ViewMasterName), []byte("view"), 0o600)
		later := time.Now().Add(time.Hour)
		os.Chtimes(filepath.Join(dir, ViewMasterName), later, later)
	}
	return filepath.Join(dir, "20240404193219.bin.e")
}

func setOriginalDates(t *testing.T, on bool) {
	t.Helper()
	gametime.SetCalendar(&gametime.Calendar{Loop: 1, LoopStart: gametime.Launch + 100*7*24*3600*1000, OriginalDates: on})
	t.Cleanup(func() { gametime.SetCalendar(nil) })
}

// The client downloads the unshifted copy only in the original-dates view,
// and only if it was built.
func TestViewMasterUsedOnlyInOriginalDates(t *testing.T) {
	master := viewMasterDir(t, true)
	setOriginalDates(t, false)
	if viewMasterFile(master) != master {
		t.Fatal("view copy with the setting off")
	}
	setOriginalDates(t, true)
	if viewMasterFile(master) != filepath.Join(filepath.Dir(master), ViewMasterName) {
		t.Fatal("loop master in the view")
	}
	missing := viewMasterDir(t, false)
	if viewMasterFile(missing) != missing {
		t.Fatal("missing view copy not replaced by the loop master")
	}
}

// Switching changes the version, so the client downloads the right file.
func TestVersionChangesWithTheView(t *testing.T) {
	master := viewMasterDir(t, true)
	s := NewDataServiceServerWithMasterPath(nil, nil, nil, master)
	setOriginalDates(t, false)
	off, _ := s.GetLatestMasterDataVersion(nil, nil)
	setOriginalDates(t, true)
	on, _ := s.GetLatestMasterDataVersion(nil, nil)
	if off.LatestMasterDataVersion == on.LatestMasterDataVersion {
		t.Fatalf("same version %s in both modes", on.LatestMasterDataVersion)
	}
}

func TestServeClientMasterRanges(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original game data")
	}
	src, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	// Use a private copy so even a broken handler cannot change the fixture.
	master := filepath.Join(t.TempDir(), "master.bin.e")
	if err := os.WriteFile(master, src, 0o600); err != nil {
		t.Fatal(err)
	}
	w := httptest.NewRecorder()
	serveClientMaster(w, httptest.NewRequest(http.MethodGet, "/", nil), master)
	if w.Code != http.StatusOK || w.Body.Len() < 4096 || bytes.Equal(src, w.Body.Bytes()) {
		t.Fatalf("expected an updated client master, HTTP %d", w.Code)
	}
	req := httptest.NewRequest(http.MethodGet, "/", nil)
	req.Header.Set("Range", "bytes=1024-4095")
	part := httptest.NewRecorder()
	serveClientMaster(part, req, master)
	if part.Code != http.StatusPartialContent || !bytes.Equal(part.Body.Bytes(), w.Body.Bytes()[1024:4096]) {
		t.Fatalf("inconsistent range, HTTP %d", part.Code)
	}
	if after, err := os.ReadFile(master); err != nil || !bytes.Equal(src, after) {
		t.Fatal("master on disk changed")
	}
}

// The summon details page prints its dates in the original-dates view too.
func TestGachaDetailsDateInTheView(t *testing.T) {
	at := time.Date(2026, 11, 20, 12, 0, 0, 0, time.UTC).UnixMilli()
	setOriginalDates(t, false)
	if day(at) != "2026/11/20" {
		t.Fatalf("view off: %s", day(at))
	}
	setOriginalDates(t, true)
	if day(at) != time.UnixMilli(at-100*7*24*3600*1000).UTC().Format("2006/01/02") {
		t.Fatalf("view on: %s", day(at))
	}
}
