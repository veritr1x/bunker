package mobile

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func TestRenameWaitsForAFileOpenElsewhere(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("only Windows refuses to rename a folder with an open file")
	}
	root := t.TempDir()
	from, to := filepath.Join(root, "new"), filepath.Join(root, "current")
	if e := os.Mkdir(from, 0o755); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(filepath.Join(from, "file"), []byte("x"), 0o644); e != nil {
		t.Fatal(e)
	}
	held, e := os.Open(filepath.Join(from, "file"))
	if e != nil {
		t.Fatal(e)
	}
	if e := os.Rename(from, to); e == nil {
		held.Close()
		t.Skip("this file system renames a folder with an open file")
	}
	go func() {
		time.Sleep(300 * time.Millisecond)
		held.Close()
	}()
	if e := Rename(from, to); e != nil {
		t.Fatalf("Rename gave up while the file was briefly open: %v", e)
	}
	if _, e := os.Stat(filepath.Join(to, "file")); e != nil {
		t.Fatal(e)
	}
}

func TestRenameGivesUpWhenTheFileStaysOpen(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("only Windows refuses to rename a folder with an open file")
	}
	root := t.TempDir()
	from := filepath.Join(root, "new")
	if e := os.Mkdir(from, 0o755); e != nil {
		t.Fatal(e)
	}
	held, e := os.Create(filepath.Join(from, "file"))
	if e != nil {
		t.Fatal(e)
	}
	defer held.Close()
	if e := os.Rename(from, filepath.Join(root, "probe")); e == nil {
		t.Skip("this file system renames a folder with an open file")
	}
	wait := renameWait
	renameWait = 200 * time.Millisecond
	defer func() { renameWait = wait }()
	if e := Rename(from, filepath.Join(root, "current")); e == nil {
		t.Fatal("Rename reported success while the file was still open")
	}
	if _, e := os.Stat(from); e != nil {
		t.Fatalf("the folder was not left in place: %v", e)
	}
}

func TestRenameReportsAMissingSourceAtOnce(t *testing.T) {
	root := t.TempDir()
	start := time.Now()
	if e := Rename(filepath.Join(root, "absent"), filepath.Join(root, "current")); !os.IsNotExist(e) {
		t.Fatalf("got %v, want a not-exist error", e)
	}
	if time.Since(start) > 5*time.Second {
		t.Fatal("Rename waited on an error that waiting cannot fix")
	}
}
