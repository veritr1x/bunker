package mobile

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"lunar-tear/server/internal/database"
)

// AddPlayers keeps this installation's sign-in, players, settings and world.
// The installation needs an existing device player before an import.
func AddPlayers(dataRoot, source string) string {
	lifecycle.Lock()
	defer lifecycle.Unlock()
	if active != nil {
		return "Stop the server before adding players"
	}
	if err := addPlayers(dataRoot, source); err != nil {
		return "Cannot add players: " + err.Error()
	}
	return ""
}

func addPlayers(dataRoot, source string) error {
	live := filepath.Join(dataRoot, "game.db")
	if _, err := os.Lstat(live); os.IsNotExist(err) {
		return errors.New("open the game once before adding players")
	} else if err != nil {
		return err
	}
	stage, err := os.MkdirTemp(filepath.Dir(dataRoot), ".add-players-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(stage)
	found, err := extractSaves(source, stage)
	if err != nil {
		return err
	}
	if !found["game.db"] {
		return errors.New("no game.db in this backup")
	}
	incoming := filepath.Join(stage, "game.db")
	if err = checkSave(incoming, true); err != nil {
		return err
	}
	if found[storyArchive] {
		if err = restoreStories(stage); err != nil {
			return err
		}
	}
	// Close out any WAL before copying. Do not rotate the previous full import:
	// it may hold the only remaining copy of a displaced player.
	if err = database.RequireIdle(live); err != nil {
		return err
	}
	merged := filepath.Join(stage, "merged.db")
	if err = copyFile(live, merged); err != nil {
		return err
	}
	if err = checkSave(merged, true); err != nil {
		return err
	}
	profiles, err := mergePlayers(merged, incoming)
	if err != nil {
		return err
	}
	if err = checkSave(merged, true); err != nil {
		return err
	}
	if err = database.RequireIdle(merged); err != nil {
		return err
	}
	// Only validated, player-scoped checkpoints follow their owners. Never
	// replace an existing file or leave new files behind on a failed install.
	var created []string
	installed := false
	defer func() {
		if !installed {
			for _, f := range created {
				os.Remove(f)
			}
		}
	}()
	files, err := os.ReadDir(stage)
	if err != nil {
		return err
	}
	for _, f := range files {
		name := f.Name()
		parts := checkpointName.FindStringSubmatch(name)
		if parts == nil {
			parts = journalName.FindStringSubmatch(name)
		}
		if parts == nil {
			continue
		}
		dest, ok := profiles[parts[1]]
		if !ok {
			return invalidStory
		}
		out := filepath.Join(dataRoot, strings.Replace(name, parts[1], dest, 1))
		if err = os.Link(filepath.Join(stage, name), out); err != nil {
			return fmt.Errorf("add checkpoint: %w", err)
		}
		created = append(created, out)
	}
	// The device's files stay in place until the new database has passed
	// integrity checks. Keep a separate recovery copy for this operation.
	before := dataRoot + ".before-add"
	if err = os.MkdirAll(before, 0700); err != nil {
		return err
	}
	backup := filepath.Join(stage, "before.db")
	if err = copyFile(live, backup); err != nil {
		return err
	}
	if err = os.Rename(backup, filepath.Join(before, "game.db")); err != nil {
		return err
	}
	if err = os.Rename(merged, live); err != nil {
		return err
	}
	installed = true
	return nil
}

func mergePlayers(path, incoming string) (map[string]string, error) {
	db, err := database.Open(path)
	if err != nil {
		return nil, err
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	if _, err = db.Exec("ATTACH DATABASE ? AS incoming", incoming); err != nil {
		return nil, err
	}
	tx, err := db.BeginTx(context.Background(), nil)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	// IDs, public player numbers, UUIDs and external sign-in links can all
	// collide across devices. Sessions and linked accounts stay local.
	_, err = tx.Exec(`CREATE TEMP TABLE remap(old INTEGER PRIMARY KEY, fresh INTEGER UNIQUE NOT NULL);
 INSERT INTO remap SELECT user_id,
 (SELECT max(0,ifnull(max(user_id),0),ifnull(max(player_id),0)) FROM main.users)
 + row_number() OVER (ORDER BY user_id) FROM incoming.users;`)
	if err != nil {
		return nil, err
	}
	rows, err := tx.Query(`SELECT r.old, r.fresh, u.register_datetime FROM remap r JOIN incoming.users u ON u.user_id=r.old`)
	if err != nil {
		return nil, err
	}
	profiles := map[string]string{}
	for rows.Next() {
		var old, id, stamp int64
		if err := rows.Scan(&old, &id, &stamp); err != nil {
			rows.Close()
			return nil, err
		}
		profiles[fmt.Sprintf("%d-%d", old, stamp)] = fmt.Sprintf("%d-%d", id, stamp)
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	rows.Close()
	if len(profiles) == 0 {
		return nil, errors.New("no players found")
	}
	// Drive the copy exclusively from the local schema. Include all per-player
	// tables and relationships among the incoming players. Arena opponents,
	// match history, shared seasons and live matchmaking belong to this world.
	rows, err = tx.Query(`SELECT t.name,c.name FROM main.sqlite_master t, pragma_table_info(t.name,'main') c
 WHERE t.type='table' AND (t.name='users' OR t.name GLOB 'user_*' OR t.name IN
 ('friendships','friend_requests','friend_cheers','pvp_season_entries','pvp_weekly_standings'))
 ORDER BY t.name!='users', t.name,c.cid`)
	if err != nil {
		return nil, err
	}
	var names []string
	cols := map[string][]string{}
	for rows.Next() {
		var table, column string
		if err = rows.Scan(&table, &column); err != nil {
			rows.Close()
			return nil, err
		}
		if len(cols[table]) == 0 {
			names = append(names, table)
		}
		cols[table] = append(cols[table], column)
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	rows.Close()
	quote := func(s string) string { return `"` + strings.ReplaceAll(s, `"`, `""`) + `"` }
	for _, name := range names {
		var fields, values, joins []string
		for _, col := range cols[name] {
			field := quote(col)
			value := "src." + field
			if col == "user_id" || strings.HasSuffix(col, "_user_id") {
				alias := fmt.Sprintf("r%d", len(joins))
				joins = append(joins, " JOIN remap "+alias+" ON "+alias+".old="+value)
				value = alias + ".fresh"
			}
			if name == "users" {
				switch col {
				case "uuid":
					value = "'spare-'||lower(hex(randomblob(16)))"
				case "player_id":
					value = "r0.fresh"
				case "facebook_id":
					value = "NULL"
				case "backup_token":
					value = "'mock-backup-token'"
				}
			}
			fields = append(fields, field)
			values = append(values, value)
		}
		if len(joins) == 0 {
			continue
		}
		stmt := "INSERT INTO main." + quote(name) + "(" + strings.Join(fields, ",") + ") SELECT " + strings.Join(values, ",") + " FROM incoming." + quote(name) + " src" + strings.Join(joins, "")
		if _, err = tx.Exec(stmt); err != nil {
			return nil, fmt.Errorf("import %s: %w", name, err)
		}
	}
	if err = tx.Commit(); err != nil {
		return nil, err
	}
	return profiles, nil
}
