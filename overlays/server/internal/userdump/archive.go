package userdump

import (
	"archive/zip"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"strings"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"
)

// Largest accepted table file, and dump in all. A long-played account's
// largest tables (missions, memoir stats) are around a megabyte each.
const (
	maxTableBytes = 64 << 20
	maxDumpBytes  = 256 << 20
)

// deviceID is the device ID a new save's player has until an import gives it
// the ID of the device it lands on (mobile's adoptDevice).
const deviceID = "official-dump"

// FileTable is the table a dump file holds: EntityIUserCostumeTable.json is
// IUserCostume. ok is false for any other file.
func FileTable(name string) (table string, ok bool) {
	base := path.Base(strings.ReplaceAll(name, `\`, "/"))
	if !strings.HasPrefix(base, "EntityIUser") || !strings.HasSuffix(base, "Table.json") {
		return "", false
	}
	return strings.TrimSuffix(strings.TrimPrefix(base, "Entity"), "Table.json"), true
}

// ReadArchive reads a dump's tables from a ZIP, at any depth; other files are
// passed over. It returns no tables for a ZIP that is not a dump.
func ReadArchive(r *zip.Reader) (Tables, error) {
	tables := Tables{}
	var total uint64
	for _, entry := range r.File {
		table, ok := FileTable(entry.Name)
		if !ok || entry.FileInfo().IsDir() || strings.HasPrefix(entry.Name, "__MACOSX/") {
			continue
		}
		if _, twice := tables[table]; twice {
			return nil, fmt.Errorf("This dump has more than one %s", path.Base(entry.Name))
		}
		total += entry.UncompressedSize64
		if entry.UncompressedSize64 > maxTableBytes || total > maxDumpBytes {
			return nil, fmt.Errorf("%s in this dump is too large", path.Base(entry.Name))
		}
		in, err := entry.Open()
		if err != nil {
			return nil, err
		}
		data, err := io.ReadAll(io.LimitReader(in, maxTableBytes+1))
		in.Close()
		if err != nil {
			return nil, fmt.Errorf("Cannot read %s from the dump: %w", path.Base(entry.Name), err)
		}
		if len(data) > maxTableBytes {
			return nil, fmt.Errorf("%s in this dump is too large", path.Base(entry.Name))
		}
		tables[table] = data
	}
	return tables, nil
}

// ReadFile reads a dump's tables from a ZIP file.
func ReadFile(name string) (Tables, error) {
	r, err := zip.OpenReader(name)
	if err != nil {
		return nil, err
	}
	defer r.Close()
	return ReadArchive(&r.Reader)
}

// WriteSave writes u as a new game.db at name, which must not exist yet. The
// database is made with every migration applied before the player goes in, so
// none of them rewrites the dump's values (the Subjugation score scale).
func WriteSave(name string, u *store.UserState) (err error) {
	if _, e := os.Stat(name); e == nil {
		return fmt.Errorf("%s already exists", name)
	}
	db, err := database.Open(name)
	if err != nil {
		return err
	}
	defer func() {
		database.Checkpoint(db)
		if c := db.Close(); err == nil {
			err = c
		}
		os.Remove(name + "-wal")
		os.Remove(name + "-shm")
		if err != nil {
			os.Remove(name)
		}
	}()
	if err = migrations.Up(context.Background(), db); err != nil {
		return fmt.Errorf("make the save: %w", err)
	}
	player := *u
	if player.Uuid == "" {
		player.Uuid = deviceID
	}
	if err = sqlite.New(db, nil).ImportUser(&player); err != nil {
		return fmt.Errorf("write the player: %w", err)
	}
	var result string
	if err = db.QueryRow("PRAGMA integrity_check").Scan(&result); err == nil && result != "ok" {
		err = errors.New("the new save failed its integrity check")
	}
	return err
}
