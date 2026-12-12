package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"lunar-tear/server/mobile"
)

// bunker-server import puts the player's game files where the server reads them,
// as the launcher on a phone does:
//
//	bunker-server import -assets <game files directory> [-dump <resource dump>] [-master <master data>]
//
// -dump is the resource dump as a .7z or .zip. It is extracted beside the
// current files and swapped in only when it is complete, so a failed import
// leaves what was there. On Windows the swap waits for a virus scanner or
// indexer to let go of the new files. If it still cannot be done, the
// extracted files are kept and the next import of the same archive only
// swaps them in. Each platform uses revisions/0/<platform> and keeps the
// other platform's files (mobile/platforms.go). -master is the master data file
// (20240404193219.bin.e); it is checked before it replaces the current one.
// Progress is printed as one JSON object per line.
func importCommand(arguments []string) {
	flags := flag.NewFlagSet("import", flag.ExitOnError)
	root := flags.String("assets", "", "the game files directory the server is started with")
	dump := flags.String("dump", "", "the resource dump, a .7z or .zip")
	master := flags.String("master", "", "the master data file, 20240404193219.bin.e")
	flags.Parse(arguments)
	if *root == "" || (*dump == "" && *master == "") || flags.NArg() != 0 {
		flags.Usage()
		os.Exit(2)
	}
	if e := os.MkdirAll(*root, 0o755); e != nil {
		fail(e.Error())
	}
	assets := filepath.Join(*root, "assets")
	current := filepath.Join(assets, "release", mobile.MasterName)
	if *master != "" {
		say("master", 0, 0)
		if problem := mobile.CheckMaster(*master, filepath.Base(*master)); problem != "" {
			fail(problem)
		}
		if e := copyFile(*master, current); e != nil {
			fail(e.Error())
		}
	}
	if *dump != "" {
		if e := importDump(*root, assets, current, *dump); e != nil {
			fail(e.Error())
		}
	}
	say("done", 0, 0)
}

func importDump(root, assets, master, dump string) error {
	stage := filepath.Join(root, "assets.importing")
	old := filepath.Join(root, "assets.previous")
	// A stage that was extracted in full but could not be moved into place is
	// kept, with a note of the archive it came from, and is finished here.
	note, identity := stage+".complete", dumpIdentity(dump)
	if b, e := os.ReadFile(note); e != nil || identity == "" || string(b) != identity || !holdsFileList(stage) {
		os.Remove(note)
		if e := os.RemoveAll(stage); e != nil {
			return e
		}
		if e := extractDump(dump, stage); e != nil {
			os.RemoveAll(stage)
			return e
		}
	}
	say("finishing", 0, 0)
	// Record a complete stage only after a shared dump is split. A retry can
	// then use either platform's directory without touching the archive.
	held, e := mobile.SplitDump(filepath.Join(stage, "revisions", "0"))
	if e != nil {
		os.Remove(note)
		return e
	}
	if len(held) == 0 {
		return errors.New("That archive holds no game file list (revisions/0). Choose the resource dump.")
	}
	if identity != "" {
		os.WriteFile(note, []byte(identity), 0o644)
	}
	// An earlier import can have stopped with the current files set aside.
	if exists(old) && !exists(assets) {
		if e := mobile.Rename(old, assets); e != nil {
			return notMoved(e)
		}
	}
	// The master data and the calendar's next loop are kept across an import.
	for _, name := range []string{mobile.MasterName, "calendar-next.bin"} {
		from, to := filepath.Join(assets, "release", name), filepath.Join(stage, "release", name)
		if exists(from) {
			if e := copyFile(from, to); e != nil {
				return e
			}
		}
	}
	if e := os.RemoveAll(old); e != nil {
		return e
	}
	if exists(assets) {
		if e := mobile.Rename(assets, old); e != nil {
			return notMoved(e)
		}
	}
	if e := mobile.Rename(stage, assets); e != nil {
		if exists(old) {
			mobile.Rename(old, assets)
		}
		return notMoved(e)
	}
	os.Remove(note)
	if e := mobile.KeepOtherPlatforms(filepath.Join(old, "revisions", "0"), filepath.Join(assets, "revisions", "0"), held); e != nil {
		return fmt.Errorf("%w; the earlier game files are in %s", e, old)
	}
	return os.RemoveAll(old)
}

func notMoved(e error) error {
	return fmt.Errorf("The game files were extracted but could not be moved into place: %v. Close any program that has the game files open, then import the same archive again. It will not be extracted a second time.", e)
}

// extractDump unpacks the archive's game files into stage and prints progress.
func extractDump(dump, stage string) error {
	finished := make(chan string, 1)
	go func() { finished <- mobile.ImportArchive(dump, stage) }()
	for {
		select {
		case problem := <-finished:
			if problem != "" {
				return errors.New(problem)
			}
			if !holdsFileList(stage) {
				return errors.New("That archive holds no game file list (revisions/0). Choose the resource dump.")
			}
			return nil
		case <-time.After(time.Second):
			var state struct{ Done, Total int64 }
			json.Unmarshal([]byte(mobile.ImportProgress()), &state)
			if state.Total > 0 {
				say("extracting", state.Done, state.Total)
			}
		}
	}
}

func holdsFileList(stage string) bool {
	return exists(filepath.Join(stage, "revisions/0/list.bin")) ||
		exists(filepath.Join(stage, "revisions/0/android/list.bin")) ||
		exists(filepath.Join(stage, "revisions/0/ios/list.bin"))
}

// dumpIdentity names an archive by its path, size and time of last change. It
// is "" when the archive cannot be read.
func dumpIdentity(dump string) string {
	path, e := filepath.Abs(dump)
	if e != nil {
		return ""
	}
	info, e := os.Stat(path)
	if e != nil {
		return ""
	}
	return fmt.Sprintf("%s\n%d\n%d\n", path, info.Size(), info.ModTime().UnixNano())
}

func say(step string, done, total int64) {
	b, _ := json.Marshal(map[string]any{"step": step, "done": done, "total": total})
	fmt.Println(string(b))
}

func exists(path string) bool { _, e := os.Stat(path); return e == nil }

// copyFile writes through a temporary name, so the target is whole or absent.
func copyFile(from, to string) error {
	if e := os.MkdirAll(filepath.Dir(to), 0o755); e != nil {
		return e
	}
	in, e := os.Open(from)
	if e != nil {
		return e
	}
	defer in.Close()
	temp := to + ".importing"
	out, e := os.Create(temp)
	if e != nil {
		return e
	}
	if _, e = io.Copy(out, in); e == nil {
		e = out.Sync()
	}
	if c := out.Close(); e == nil {
		e = c
	}
	if e != nil {
		os.Remove(temp)
		return e
	}
	return mobile.Rename(temp, to)
}
