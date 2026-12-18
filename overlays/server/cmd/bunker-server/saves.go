package main

import (
	"archive/zip"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"

	"lunar-tear/server/internal/userdump"
	"lunar-tear/server/mobile"
)

// bunker-server saves keeps and restores the player's save, in the format the
// phone app's Export save backup writes (a ZIP of game.db, auth.db and
// auth.key), so a save moves between a phone and a computer either way:
//
//	bunker-server saves export -data <save directory> -out <backup.zip>
//	bunker-server saves import -data <save directory> -from <backup.zip, game.db or dump.zip>
//	bunker-server saves convert -from <dump.zip> -out <game.db>
//
// Run them while the server is stopped. An import keeps the saves it replaces
// in <save directory>.before-import. A dump is a ZIP of an official account's
// user tables (EntityIUser...Table.json; internal/userdump): import takes one
// like a backup, and convert only writes the game.db it would import and says
// what each table became.
func savesCommand(arguments []string) {
	usage := func() {
		fmt.Fprintln(os.Stderr, "usage: bunker-server saves export -data <save directory> -out <backup.zip>\n"+
			"       bunker-server saves import -data <save directory> -from <backup.zip, game.db or dump.zip>\n"+
			"       bunker-server saves convert -from <dump.zip> -out <game.db>")
		os.Exit(2)
	}
	if len(arguments) == 0 {
		usage()
	}
	flags := flag.NewFlagSet("saves "+arguments[0], flag.ExitOnError)
	data := flags.String("data", "", "the save directory the server is started with")
	out := flags.String("out", "", "the backup to write")
	from := flags.String("from", "", "the backup to restore")
	flags.Parse(arguments[1:])
	if *data != "" {
		if _, err := os.Stat(filepath.Join(*data, "multiplayer.enabled")); !os.IsNotExist(err) {
			fail("back up or restore the complete multiplayer directory with the server stopped")
		}
	}
	switch {
	case arguments[0] == "export" && *data != "" && *out != "":
		if e := exportSaves(*data, *out); e != nil {
			fail(e.Error())
		}
	case arguments[0] == "import" && *data != "" && *from != "":
		if e := os.MkdirAll(*data, 0o755); e != nil {
			fail(e.Error())
		}
		if problem := mobile.ImportSaves(*data, *from); problem != "" {
			fail(problem)
		}
	case arguments[0] == "convert" && *data == "" && *from != "" && *out != "":
		if e := convertDump(*from, *out); e != nil {
			fail(e.Error())
		}
	default:
		usage()
	}
}

// convertDump writes the game.db an import of the dump would bring in, and
// prints the rows read from each table and the tables left out.
func convertDump(from, out string) error {
	tables, e := userdump.ReadFile(from)
	if e != nil {
		return e
	}
	if len(tables) == 0 {
		return fmt.Errorf("%s holds no user tables (EntityIUser...Table.json).", from)
	}
	player, report, e := userdump.Convert(tables)
	if e != nil {
		return e
	}
	if e := userdump.WriteSave(out, player); e != nil {
		return e
	}
	names := make([]string, 0, len(report.Imported))
	for name := range report.Imported {
		names = append(names, name)
	}
	sort.Strings(names)
	rows := 0
	for _, name := range names {
		fmt.Printf("%-42s %6d\n", name, report.Imported[name])
		rows += report.Imported[name]
	}
	for _, s := range report.Skipped {
		fmt.Printf("left out %-33s %6d  %s\n", s.Table, s.Rows, s.Why)
	}
	fmt.Printf("%s: %d rows from %d tables\n", out, rows, len(names))
	return nil
}

func exportSaves(data, out string) error {
	if !exists(filepath.Join(data, "game.db")) {
		return fmt.Errorf("There is no save in %s yet.", data)
	}
	// Fold in what the server had not written into the database files yet.
	if problem := mobile.PrepareBackup(data); problem != "" {
		return fmt.Errorf("%s", problem)
	}
	temp := out + ".writing"
	file, e := os.Create(temp)
	if e != nil {
		return e
	}
	archive := zip.NewWriter(file)
	for _, name := range []string{"game.db", "auth.db", "auth.key", "external-checkpoints.json"} {
		source, e := os.Open(filepath.Join(data, name))
		if os.IsNotExist(e) {
			continue
		}
		if e == nil {
			var entry io.Writer
			if entry, e = archive.Create(name); e == nil {
				_, e = io.Copy(entry, source)
			}
			source.Close()
		}
		if e != nil {
			file.Close()
			os.Remove(temp)
			return e
		}
	}
	e = archive.Close()
	if c := file.Close(); e == nil {
		e = c
	}
	if e != nil {
		os.Remove(temp)
		return e
	}
	return os.Rename(temp, out)
}
