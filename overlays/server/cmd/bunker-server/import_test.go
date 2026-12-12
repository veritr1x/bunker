package main

import (
	"archive/zip"
	"os"
	"path/filepath"
	"testing"
)

func writeDump(t *testing.T, path string, entries map[string]string) {
	t.Helper()
	f, e := os.Create(path)
	if e != nil {
		t.Fatal(e)
	}
	w := zip.NewWriter(f)
	for name, data := range entries {
		part, e := w.Create(name)
		if e != nil {
			t.Fatal(e)
		}
		part.Write([]byte(data))
	}
	if e := w.Close(); e != nil {
		t.Fatal(e)
	}
	f.Close()
}

func put(t *testing.T, path, data string) {
	t.Helper()
	if e := os.MkdirAll(filepath.Dir(path), 0o755); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(path, []byte(data), 0o644); e != nil {
		t.Fatal(e)
	}
}

func read(t *testing.T, path string) string {
	t.Helper()
	b, e := os.ReadFile(path)
	if e != nil {
		t.Fatal(e)
	}
	return string(b)
}

var dumpFiles = map[string]string{
	"revisions/0/list.bin":               "\x08\x01",
	"revisions/0/info.json":              "[]",
	"revisions/0/assetbundle/a.bundle":   "bundle",
	"revisions/0/resources/sound/a.bank": "sound",
}

func TestImportReplacesTheGameFilesAndKeepsTheMasterData(t *testing.T) {
	root := t.TempDir()
	dump := filepath.Join(root, "dump.zip")
	writeDump(t, dump, dumpFiles)
	assets := filepath.Join(root, "files", "assets")
	master := filepath.Join(assets, "release", "20240404193219.bin.e")
	put(t, master, "master")
	put(t, filepath.Join(assets, "revisions/0/stale.bundle"), "stale")
	if e := importDump(filepath.Dir(assets), assets, master, dump); e != nil {
		t.Fatal(e)
	}
	if got := read(t, filepath.Join(assets, "revisions/0/android/assetbundle/a.bundle")); got != "bundle" {
		t.Fatalf("bundle = %q", got)
	}
	if got := read(t, master); got != "master" {
		t.Fatalf("master data = %q", got)
	}
	for _, gone := range []string{"assets/revisions/0/stale.bundle", "assets.importing", "assets.importing.complete", "assets.previous"} {
		if exists(filepath.Join(root, "files", gone)) {
			t.Fatalf("%s is left behind", gone)
		}
	}
}

func TestImportFinishesAnExtractionThatCouldNotBeMoved(t *testing.T) {
	root := t.TempDir()
	dump := filepath.Join(root, "dump.zip")
	writeDump(t, dump, dumpFiles)
	files := filepath.Join(root, "files")
	assets, stage := filepath.Join(files, "assets"), filepath.Join(files, "assets.importing")
	// What a refused move leaves: the whole extraction and its note.
	put(t, filepath.Join(stage, "revisions/0/list.bin"), "\x08\x01")
	put(t, filepath.Join(stage, "revisions/0/kept.bundle"), "kept")
	put(t, stage+".complete", dumpIdentity(dump))
	put(t, filepath.Join(stage, "release/calendar-next.bin"), "old")
	put(t, filepath.Join(assets, "release/calendar-next.bin"), "latest")
	if e := importDump(files, assets, filepath.Join(assets, "release", "20240404193219.bin.e"), dump); e != nil {
		t.Fatal(e)
	}
	if got := read(t, filepath.Join(assets, "revisions/0/android/kept.bundle")); got != "kept" {
		t.Fatal("the kept extraction was not the one moved into place")
	}
	if got := read(t, filepath.Join(assets, "release/calendar-next.bin")); got != "latest" {
		t.Fatalf("the retry used a stale calendar: %s", got)
	}
	if exists(stage) || exists(stage+".complete") {
		t.Fatal("the stage or its note is left behind")
	}
}

func TestImportExtractsAgainForAnotherArchive(t *testing.T) {
	root := t.TempDir()
	dump, other := filepath.Join(root, "dump.zip"), filepath.Join(root, "other.zip")
	writeDump(t, dump, dumpFiles)
	writeDump(t, other, map[string]string{"revisions/0/list.bin": "\x08\x02"})
	files := filepath.Join(root, "files")
	assets, stage := filepath.Join(files, "assets"), filepath.Join(files, "assets.importing")
	put(t, filepath.Join(stage, "revisions/0/list.bin"), "\x08\x02")
	put(t, filepath.Join(stage, "revisions/0/kept.bundle"), "kept")
	put(t, stage+".complete", dumpIdentity(other))
	if e := importDump(files, assets, filepath.Join(assets, "release", "20240404193219.bin.e"), dump); e != nil {
		t.Fatal(e)
	}
	if exists(filepath.Join(assets, "revisions/0/android/kept.bundle")) {
		t.Fatal("files extracted from another archive were moved into place")
	}
	if got := read(t, filepath.Join(assets, "revisions/0/android/assetbundle/a.bundle")); got != "bundle" {
		t.Fatalf("bundle = %q", got)
	}
}

func TestImportRestoresGameFilesAnEarlierImportSetAside(t *testing.T) {
	root := t.TempDir()
	files := filepath.Join(root, "files")
	assets := filepath.Join(files, "assets")
	put(t, filepath.Join(files, "assets.previous", "release", "calendar-next.bin"), "calendar")
	dump := filepath.Join(root, "dump.zip")
	writeDump(t, dump, dumpFiles)
	if e := importDump(files, assets, filepath.Join(assets, "release", "20240404193219.bin.e"), dump); e != nil {
		t.Fatal(e)
	}
	if got := read(t, filepath.Join(assets, "release", "calendar-next.bin")); got != "calendar" {
		t.Fatalf("calendar = %q", got)
	}
}

func TestImportLeavesNothingAfterAFailedExtraction(t *testing.T) {
	root := t.TempDir()
	dump := filepath.Join(root, "dump.zip")
	writeDump(t, dump, map[string]string{"notes/readme.txt": "no game files"})
	files := filepath.Join(root, "files")
	assets := filepath.Join(files, "assets")
	put(t, filepath.Join(assets, "revisions/0/list.bin"), "current")
	if e := importDump(files, assets, filepath.Join(assets, "release", "20240404193219.bin.e"), dump); e == nil {
		t.Fatal("an archive without game files was imported")
	}
	if got := read(t, filepath.Join(assets, "revisions/0/list.bin")); got != "current" {
		t.Fatal("the current game files were changed")
	}
	if exists(filepath.Join(files, "assets.importing")) || exists(filepath.Join(files, "assets.importing.complete")) {
		t.Fatal("a failed extraction is left behind")
	}
}

func TestImportResumesEitherPlatformAndKeepsTheOther(t *testing.T) {
	for _, platform := range []string{"ios", "android"} {
		t.Run(platform, func(t *testing.T) {
			other := map[string]string{"ios": "android", "android": "ios"}[platform]
			root := t.TempDir()
			dump := filepath.Join(root, "dump.zip")
			name := filepath.Join("revisions", "0", platform, "list.bin")
			kept := filepath.Join("revisions", "0", other, "list.bin")
			writeDump(t, dump, map[string]string{filepath.ToSlash(name): "original"})
			assets := filepath.Join(root, "assets")
			put(t, filepath.Join(assets, kept), "other")
			master := filepath.Join(assets, "release", "20240404193219.bin.e")
			if e := importDump(root, assets, master, dump); e != nil {
				t.Fatal(e)
			}
			if read(t, filepath.Join(assets, name)) != "original" || read(t, filepath.Join(assets, kept)) != "other" {
				t.Fatal("one of the two platforms is missing after import")
			}
			stage := filepath.Join(root, "assets.importing")
			put(t, filepath.Join(stage, name), "completed")
			put(t, stage+".complete", dumpIdentity(dump))
			if e := importDump(root, assets, master, dump); e != nil {
				t.Fatal(e)
			}
			if read(t, filepath.Join(assets, name)) != "completed" || read(t, filepath.Join(assets, kept)) != "other" {
				t.Fatal("the retry lost the completed extraction or the other platform")
			}
		})
	}
}
