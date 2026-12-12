package mobile

import (
	"archive/zip"
	"context"
	"crypto/md5"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"lunar-tear/server/internal/translation"
	"lunar-tear/server/mobile/remotefile"
)

// Adding a texture pack, from a link or a file on the device: the import's
// part of Packs (packs.go).
//
//	{"op":"add_link","url"}            starts it; the work goes on beside the game
//	{"op":"add_file","path","delete"}  the same from a zip here; delete removes that file when done
//	{"op":"progress"}                  {"running","id","name","done","total","finished","error"}
//	{"op":"cancel"}
//	{"op":"discard"}                   removes what an import that stopped left to carry on from
//
// A pack comes from strangers and may be several GB. Its index is read first
// and the pack is refused there, before its files are fetched, when the index
// is not valid, the zip holds anything else than the index names, or the pack
// was not made for the game files here. Each file is then written beside the
// packs (texture-packs/.import/<id>.<platform>/), checked against the index's
// size and md5, and the pack is moved into place only when all are. A file
// that is already complete there is kept, so an import that stopped (the
// connection, Cancel, the app closed) carries on when the pack is added again.

// importRunning is set while game files are imported (archive.go): only one
// import runs at a time, since both fill the same storage.
var importRunning atomic.Bool

// afterPackBundle runs when a bundle was written; a test hook.
var afterPackBundle func(objectID string)

// packJob is the one pack import that runs, and how the last one ended.
var packJob struct {
	mu          sync.Mutex
	running     bool
	id, name    string
	finished    bool
	fault       *packFault
	done, total atomic.Int64
	cancelled   atomic.Bool
}

func importState() any {
	packJob.mu.Lock()
	defer packJob.mu.Unlock()
	return map[string]any{"running": packJob.running, "id": packJob.id, "name": packJob.name, "done": packJob.done.Load(),
		"total": packJob.total.Load(), "finished": packJob.finished, "error": packJob.fault}
}

// stageDir holds the pack being added, in the packs' folder, until it is whole.
const stageDir = ".import"

// importingAny reports whether an import runs.
func importingAny() bool {
	packJob.mu.Lock()
	defer packJob.mu.Unlock()
	return packJob.running
}

// stagedPack is what an import that stopped left to carry on from: the
// pack's id and the bytes kept, or nil when there is nothing or an import runs.
func stagedPack(root string) any {
	if importingAny() {
		return nil
	}
	stages, _ := os.ReadDir(filepath.Join(root, stageDir))
	for _, stage := range stages {
		id, _, _ := strings.Cut(stage.Name(), ".")
		var size int64
		files, _ := os.ReadDir(filepath.Join(root, stageDir, stage.Name(), "bundles"))
		for _, f := range files {
			if info, err := f.Info(); err == nil {
				size += info.Size()
			}
		}
		return map[string]any{"id": id, "size": size}
	}
	return nil
}

// importingID is the pack being added, or "".
func importingID() string {
	packJob.mu.Lock()
	defer packJob.mu.Unlock()
	if !packJob.running {
		return ""
	}
	return packJob.id
}

func importRequest(assetRoot, root string, r packRequest) (string, bool) {
	switch r.Op {
	case "progress":
		return packAnswer(importState().(map[string]any)), true
	case "cancel":
		packJob.cancelled.Store(true)
		return packAnswer(map[string]any{}), true
	case "discard":
		packsMu.Lock()
		defer packsMu.Unlock()
		if importingAny() {
			return packRefusal("busy", ""), true
		}
		if err := os.RemoveAll(filepath.Join(root, stageDir)); err != nil {
			return packRefusal("failed", err.Error()), true
		}
		return packAnswer(map[string]any{}), true
	case "add_link":
		if !remotefile.IsLink(r.URL) {
			return packRefusal("not_a_link", ""), true
		}
		return startPackImport(func() *packFault { return importPackLink(assetRoot, root, r.URL) }), true
	case "add_file":
		return startPackImport(func() *packFault {
			if r.Delete {
				defer os.Remove(r.Path)
			}
			return importPackFile(assetRoot, root, r.Path)
		}), true
	}
	return "", false
}

// startPackImport runs work beside the caller, unless an import already runs.
func startPackImport(work func() *packFault) string {
	packJob.mu.Lock()
	if packJob.running || importRunning.Load() {
		packJob.mu.Unlock()
		return packRefusal("busy", "")
	}
	packJob.running, packJob.id, packJob.name, packJob.finished, packJob.fault = true, "", "", false, nil
	packJob.done.Store(0)
	packJob.total.Store(0)
	packJob.cancelled.Store(false)
	packJob.mu.Unlock()
	go func() {
		defer releaseMemory()
		fault := work()
		packJob.mu.Lock()
		packJob.running, packJob.fault, packJob.finished = false, fault, fault == nil
		packJob.mu.Unlock()
	}()
	return packAnswer(map[string]any{})
}

func fault(code, detail string) *packFault { return &packFault{code, detail} }

// faultOf puts an index refusal (translation.PackError) in the page's terms.
func faultOf(err error) *packFault {
	var pe *translation.PackError
	if errors.As(err, &pe) {
		return fault(pe.Code, pe.Detail)
	}
	return fault("failed", err.Error())
}

func importPackFile(assetRoot, root, path string) *packFault {
	f, err := os.Open(path)
	if err != nil {
		return fault("failed", err.Error())
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		return fault("failed", err.Error())
	}
	fault := importPack(assetRoot, root, f, info.Size(), "failed")
	if fault != nil && fault.Code == "cancelled" {
		// Nothing to carry on from: the file was the player's upload, and that goes with the import.
		os.RemoveAll(filepath.Join(root, stageDir))
	}
	return fault
}

func importPackLink(assetRoot, root, link string) *packFault {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() { // Cancel also stops a download that is waiting to retry
		for ctx.Err() == nil {
			if packJob.cancelled.Load() {
				cancel()
				return
			}
			time.Sleep(200 * time.Millisecond)
		}
	}()
	f, err := remotefile.Open(ctx, link, nil)
	if err != nil {
		if packJob.cancelled.Load() {
			return fault("cancelled", "")
		}
		return fault("download", err.Error())
	}
	defer f.Close()
	return importPack(assetRoot, root, f, f.Size(), "download")
}

// importPack adds the pack in a zip. readFault is the code for a read that
// fails: "download" for a link, "failed" for a file.
func importPack(assetRoot, root string, source io.ReaderAt, size int64, readFault string) *packFault {
	reading := func(err error) *packFault {
		if packJob.cancelled.Load() {
			return fault("cancelled", "")
		}
		return fault(readFault, err.Error())
	}
	archive, err := zip.NewReader(source, size)
	if errors.Is(err, zip.ErrFormat) || (err != nil && readFault == "failed") {
		return fault("not_zip", "")
	} else if err != nil {
		return reading(err)
	}
	// The index, and nothing else in the zip than what it names.
	var indexEntry *zip.File
	for _, f := range archive.File {
		if f.Name == "pack.json" {
			indexEntry = f
		}
	}
	if indexEntry == nil {
		return fault("no_index", "")
	}
	if indexEntry.UncompressedSize64 > translation.MaxPackIndexBytes {
		return fault("bad_index", "index is too large")
	}
	index, err := readZipEntry(indexEntry, translation.MaxPackIndexBytes)
	if err != nil {
		return reading(err)
	}
	pack, err := translation.ParseTexturePack(index)
	if err != nil {
		return faultOf(err)
	}
	packJob.mu.Lock()
	packJob.id, packJob.name = pack.ID, pack.Name
	packJob.mu.Unlock()
	packJob.total.Store(int64(pack.Size()))
	entries := map[string]*zip.File{}
	for _, f := range archive.File {
		if f.Name == "pack.json" || f.Name == "bundles/" {
			continue
		}
		id, ok := strings.CutPrefix(f.Name, "bundles/")
		if ok {
			id, ok = strings.CutSuffix(id, ".assetbundle")
		}
		if _, named := pack.Bundles[id]; !ok || !named || entries[id] != nil || f.FileInfo().IsDir() {
			return fault("stray_file", f.Name)
		}
		entries[id] = f
	}
	for id, b := range pack.Bundles {
		if entries[id] == nil {
			return fault("missing_file", id)
		}
		if entries[id].UncompressedSize64 != b.Size {
			return fault("bad_file", id)
		}
	}
	// Made for the game files here.
	listPath, ok := gameLists(assetRoot)[pack.Platform]
	if !ok {
		return fault("wrong_platform", pack.Platform)
	}
	list, err := translation.ReadGameList(listPath, pack.Platform)
	if err != nil {
		return fault("failed", err.Error())
	}
	if err := pack.Fits(list); err != nil {
		return faultOf(err)
	}
	final := filepath.Join(root, pack.Folder())
	if installedAndOn(root, pack.ID, final) {
		return fault("enabled", pack.ID)
	}
	// The stage: this pack's alone, with what an earlier try left complete.
	stages := filepath.Join(root, stageDir)
	stage := filepath.Join(stages, pack.Folder())
	if others, _ := os.ReadDir(stages); len(others) > 0 {
		for _, other := range others {
			if other.Name() != pack.Folder() {
				os.RemoveAll(filepath.Join(stages, other.Name()))
			}
		}
	}
	if err := os.MkdirAll(filepath.Join(stage, "bundles"), 0o755); err != nil {
		return fault("failed", err.Error())
	}
	staged := func(id string) string { return filepath.Join(stage, "bundles", id+".assetbundle") }
	complete := map[string]bool{}
	var remaining int64
	for id, b := range pack.Bundles {
		if st, err := os.Stat(staged(id)); err == nil && uint64(st.Size()) == b.Size && fileMD5(staged(id)) == b.MD5 {
			complete[id] = true
			packJob.done.Add(int64(b.Size))
		} else {
			remaining += int64(b.Size)
		}
	}
	if free, err := freeSpace(root); err == nil && remaining+spaceMargin > free {
		os.RemoveAll(stage)
		removeIfEmpty(stages)
		return fault("no_space", strconv.FormatInt(remaining+spaceMargin-free, 10))
	}
	// The files, in the zip's order (one stream forward for a link).
	for _, f := range archive.File {
		id, _ := strings.CutSuffix(strings.TrimPrefix(f.Name, "bundles/"), ".assetbundle")
		b, named := pack.Bundles[id]
		if !named || entries[id] != f || complete[id] {
			continue
		}
		if packJob.cancelled.Load() {
			return fault("cancelled", "") // the stage stays: adding the pack again carries on
		}
		sum, err := writeZipEntry(f, staged(id), int64(b.Size))
		if err != nil && !errors.Is(err, errPackFileSize) {
			return reading(err)
		}
		if err != nil || sum != b.MD5 {
			os.RemoveAll(stage) // not the file the index names: nothing of this zip is kept
			removeIfEmpty(stages)
			return fault("bad_file", id)
		}
		if afterPackBundle != nil {
			afterPackBundle(id)
		}
	}
	if packJob.cancelled.Load() {
		return fault("cancelled", "")
	}
	if err := os.WriteFile(filepath.Join(stage, "pack.json"), index, 0o644); err != nil {
		return fault("failed", err.Error())
	}
	// Into place, in the place of a build of it that is off.
	packsMu.Lock()
	defer packsMu.Unlock()
	if installedAndOn(root, pack.ID, final) {
		return fault("enabled", pack.ID)
	}
	if _, err := os.Stat(final); err == nil {
		if err := deleteBuild(assetRoot, root, final); err != nil {
			return fault("failed", err.Error())
		}
	}
	if err := os.Rename(stage, final); err != nil {
		return fault("failed", err.Error())
	}
	removeIfEmpty(stages)
	return nil
}

// installedAndOn reports whether a build is at dir and its pack is switched on.
func installedAndOn(root, id, dir string) bool {
	if _, err := os.Stat(dir); err != nil {
		return false
	}
	for _, e := range translation.ReadEnabled(root) {
		if e == id {
			return true
		}
	}
	return false
}

func removeIfEmpty(dir string) {
	if entries, err := os.ReadDir(dir); err == nil && len(entries) == 0 {
		os.Remove(dir)
	}
}

func readZipEntry(f *zip.File, limit int64) ([]byte, error) {
	r, err := f.Open()
	if err != nil {
		return nil, err
	}
	defer r.Close()
	return io.ReadAll(io.LimitReader(r, limit))
}

// errPackFileSize: an entry holds more than its header and the index say.
var errPackFileSize = errors.New("the file is larger than the index says")

// writeZipEntry writes a zip entry of size bytes to target (through
// target.part, renamed when whole) and returns the md5 of what it wrote. It
// adds to the import's progress, stops when the import is cancelled, and
// never writes more than size.
func writeZipEntry(f *zip.File, target string, size int64) (string, error) {
	r, err := f.Open()
	if err != nil {
		return "", err
	}
	defer r.Close()
	part := target + ".part"
	out, err := os.Create(part)
	if err != nil {
		return "", err
	}
	sum := md5.New()
	buffer := make([]byte, 1<<20)
	var wrote int64
	fail := func(err error) (string, error) {
		out.Close()
		os.Remove(part)
		packJob.done.Add(-wrote) // only whole files count
		return "", err
	}
	for {
		if packJob.cancelled.Load() {
			return fail(errors.New("cancelled"))
		}
		n, err := r.Read(buffer)
		if wrote+int64(n) > size {
			return fail(errPackFileSize)
		}
		if n > 0 {
			if _, werr := out.Write(buffer[:n]); werr != nil {
				return fail(werr)
			}
			sum.Write(buffer[:n])
			wrote += int64(n)
			packJob.done.Add(int64(n))
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return fail(err)
		}
	}
	if err := out.Close(); err != nil {
		return fail(err)
	}
	if err := os.Rename(part, target); err != nil {
		return fail(err)
	}
	return hex.EncodeToString(sum.Sum(nil)), nil
}

// fileMD5 is a file's md5, or "" when it cannot be read.
func fileMD5(path string) string {
	f, err := os.Open(path)
	if err != nil {
		return ""
	}
	defer f.Close()
	sum := md5.New()
	if _, err := io.Copy(sum, f); err != nil {
		return ""
	}
	return hex.EncodeToString(sum.Sum(nil))
}
