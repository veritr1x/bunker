package service

import (
	"os"
	"path/filepath"
	"regexp"
	"testing"
	"time"

	"lunar-tear/server/internal/masterdata/memorydb"
)

func TestMamaNewsMediaVersion(t *testing.T) {
	setOriginalDates(t, false)
	master := viewMasterDir(t, true)
	t.Cleanup(func() { SetMamaNewsMedia(nil) })
	base := masterVersion(t, master)
	install := func(ids ...int) string {
		images := make(map[int]bool)
		for _, id := range ids {
			images[id] = true
		}
		SetMamaNewsMedia(map[string]*memorydb.MamaNewsMedia{
			"android": {Images: map[int]bool{119: true}},
			"ios":     {Images: images},
		})
		return masterVersion(t, master)
	}
	first := install(118, 119)
	if base == first || install(119, 118) != first {
		t.Fatal("news asset version should be stable across launches")
	}
	if install(118) == first || install(118, 119) != first {
		t.Fatal("missing or restored files must refresh the download")
	}
	setOriginalDates(t, true)
	if install(118, 119) == install(118) {
		t.Fatal("original dates use a stale copy")
	}
	setOriginalDates(t, false)
	SetMamaNewsMedia(map[string]*memorydb.MamaNewsMedia{"": nil})
	if masterVersion(t, master) != base {
		t.Fatal("Global inherited Japanese media")
	}
}

func masterVersion(t *testing.T, master string) string {
	t.Helper()
	res, err := NewDataServiceServerWithMasterPath(nil, nil, nil, master).GetLatestMasterDataVersion(nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	return res.LatestMasterDataVersion
}

func touch(t *testing.T, path string, at time.Time) {
	t.Helper()
	if err := os.Chtimes(path, at, at); err != nil {
		t.Fatal(err)
	}
}

// The version follows the served bytes, not the file's modification time:
// a restart or reload that touches or rewrites equal bytes keeps it.
func TestVersionFollowsMasterContent(t *testing.T) {
	setOriginalDates(t, false)
	master := viewMasterDir(t, false)
	first := masterVersion(t, master)
	if !regexp.MustCompile(`^20240404193219_\d+_w4$`).MatchString(first) {
		t.Fatalf("unexpected version format %q", first)
	}

	touch(t, master, time.Now().Add(2*time.Hour))
	if v := masterVersion(t, master); v != first {
		t.Fatalf("touch changed the version: %s -> %s", first, v)
	}
	if err := os.WriteFile(master, []byte("loop"), 0o600); err != nil {
		t.Fatal(err)
	}
	touch(t, master, time.Now().Add(3*time.Hour))
	if v := masterVersion(t, master); v != first {
		t.Fatalf("rewriting equal bytes changed the version: %s -> %s", first, v)
	}
	// A fresh server (no cached stamp) on an equal copy elsewhere agrees.
	other := viewMasterDir(t, false)
	touch(t, other, time.Now().Add(-time.Hour))
	if v := masterVersion(t, other); v != first {
		t.Fatalf("equal bytes at another path: %s vs %s", v, first)
	}

	if err := os.WriteFile(master, []byte("lOop"), 0o600); err != nil {
		t.Fatal(err)
	}
	touch(t, master, time.Now().Add(4*time.Hour))
	changed := masterVersion(t, master)
	if changed == first {
		t.Fatalf("changed bytes kept version %s", first)
	}
	if !regexp.MustCompile(`^20240404193219_\d+_w4$`).MatchString(changed) {
		t.Fatalf("unexpected version format %q", changed)
	}
}

// The original-dates view serves another file: its version carries both
// that file's stamp and the view suffix.
func TestViewVersionStampsTheViewFile(t *testing.T) {
	master := viewMasterDir(t, true)
	setOriginalDates(t, true)
	on := masterVersion(t, master)
	if !regexp.MustCompile(`^20240404193219_\d+_w4_view$`).MatchString(on) {
		t.Fatalf("unexpected view version %q", on)
	}
	view := filepath.Join(filepath.Dir(master), ViewMasterName)
	if err := os.WriteFile(view, []byte("loop"), 0o600); err != nil {
		t.Fatal(err)
	}
	touch(t, view, time.Now().Add(2*time.Hour))
	same := masterVersion(t, master)
	setOriginalDates(t, false)
	off := masterVersion(t, master)
	if same == on {
		t.Fatal("view bytes changed but the version did not")
	}
	if same != off+"_view" {
		t.Fatalf("equal bytes should differ only by the suffix: %s vs %s", same, off)
	}
}
