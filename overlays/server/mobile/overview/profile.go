// Package overview supplies the same launcher home to the Android, iOS and
// desktop hosts. It never starts the server, prepares Pod Programs or edits a save.
package overview

import (
	"context"
	"database/sql"
	"errors"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"lunar-tear/server/internal/store"
	_ "modernc.org/sqlite"
)

// The public model deliberately excludes identifiers, filenames and credentials.
type profile struct {
	Guest                    bool
	Name                     string
	Level, Free, Paid, Gold  int64
	Stamina                  *remainingStamina
	Story                    chapter
	Content                  content
	Daily, Costumes, Weapons count
	Team                     deck
	Art                      artwork
}

type count struct{ Done, Total int }
type deck struct {
	Arena       bool
	Slot, Power int
	members     [3]int
}
type chapter struct {
	Season, Title string
	Number        int
	Progress      count
	still         string
}
type content struct {
	Mode              string
	Loop, Week, Weeks int
	Banner            string
	Items             count
	Summons           int
	bannerAsset       string
}
type artwork struct {
	Hero, Backdrop, Gem, Gold, Story, Banner, Costume, Weapon, Deck string
	Team                                                            [3]string
}

// Only used while reading the snapshot, never serialized into the view.
type inventory struct {
	favorite, head                   int
	status                           *store.UserStatusState
	costumes, weapons, quests, daily map[int]bool
}

// readSave reads the player of the save at path: the one who signed in last,
// or with lone the only one there, for a copy of one player's save that holds
// no sign-in.
func readSave(path string, lone bool) (profile, inventory, error) {
	var p profile
	var saved inventory
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() == 0 {
		return p, saved, sql.ErrNoRows
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return p, saved, err
	}
	name := filepath.ToSlash(abs)
	if runtime.GOOS == "windows" && !strings.HasPrefix(name, "/") {
		name = "/" + name
	}
	uri := url.URL{Scheme: "file", Path: name, RawQuery: "mode=ro&_pragma=query_only(1)&_pragma=busy_timeout(100)"}
	// Use Lunar Tear's SQLite driver on phones too. In particular do not open
	// the live database in the embedded Python's separate SQLite library.
	db, err := sql.Open("sqlite", uri.String())
	if err != nil {
		return p, saved, err
	}
	defer db.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	tx, err := db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return p, saved, err
	}
	defer tx.Rollback()

	// Match android_players.device_selection. After "new player", the latest
	// device ID can have no owner. Do not fall back to a different player.
	var id int64
	who := "SELECT uuid FROM sessions ORDER BY rowid DESC LIMIT 1"
	if lone {
		who = "SELECT uuid FROM users ORDER BY user_id LIMIT 1"
	}
	err = tx.QueryRowContext(ctx, "SELECT u.user_id, COALESCE(p.name,''), COALESCE(p.favorite_costume_id,0), "+
		"COALESCE(s.level,0), COALESCE(g.free_gem,0), COALESCE(g.paid_gem,0), COALESCE(c.count,0) "+
		"FROM ("+who+") AS last "+
		"JOIN users u ON u.uuid=last.uuid "+
		"LEFT JOIN user_profile p ON p.user_id=u.user_id LEFT JOIN user_status s ON s.user_id=u.user_id "+
		"LEFT JOIN user_gem g ON g.user_id=u.user_id "+
		"LEFT JOIN user_consumable_items c ON c.user_id=u.user_id AND c.consumable_item_id=1").
		Scan(&id, &p.Name, &saved.favorite, &p.Level, &p.Free, &p.Paid, &p.Gold)
	if err != nil {
		return p, saved, err
	}
	// Optional rows vary across save revisions. A missing feature should leave
	// its shortcut usable without displaying a fabricated counter.
	var status store.UserStatusState
	if err := tx.QueryRowContext(ctx, "SELECT stamina_milli_value, stamina_update_datetime FROM user_status WHERE user_id=?", id).
		Scan(&status.StaminaMilliValue, &status.StaminaUpdateDatetime); err == nil {
		saved.status = &status
	}
	readSet := func(query string) map[int]bool {
		rows, err := tx.QueryContext(ctx, query, id)
		if err != nil {
			return nil
		}
		defer rows.Close()
		result := map[int]bool{}
		for rows.Next() {
			var value int
			if rows.Scan(&value) != nil {
				return nil
			}
			result[value] = true
		}
		if rows.Err() != nil {
			return nil
		}
		return result
	}
	saved.costumes = readSet("SELECT DISTINCT costume_id FROM user_costumes WHERE user_id=?")
	saved.weapons = readSet("SELECT DISTINCT weapon_id FROM user_weapons WHERE user_id=?")
	saved.quests = readSet("SELECT quest_id FROM user_quests WHERE user_id=? AND clear_count>0")
	saved.daily = readSet("SELECT mission_id FROM user_missions WHERE user_id=? AND mission_progress_status_type IN (2,9)")
	tx.QueryRowContext(ctx, "SELECT head_quest_scene_id FROM user_main_quest WHERE user_id=?", id).Scan(&saved.head)
	if saved.favorite == 0 || !saved.costumes[saved.favorite] {
		tx.QueryRowContext(ctx, "SELECT costume_id FROM user_costumes WHERE user_id=? ORDER BY level DESC, acquisition_datetime DESC,costume_id LIMIT 1", id).Scan(&saved.favorite)
	}
	var kind int
	// Prefer the first filled Arena loadout. Use a quest deck if the player
	// hasn't equipped an Arena team. Power is the game's stored value.
	err = tx.QueryRowContext(ctx, "SELECT d.deck_type,d.user_deck_number,d.power,"+
		"COALESCE(c1.costume_id,0),COALESCE(c2.costume_id,0),COALESCE(c3.costume_id,0) "+
		"FROM user_decks d "+
		"LEFT JOIN user_deck_characters a ON a.user_id=d.user_id AND a.user_deck_character_uuid=d.user_deck_character_uuid01 "+
		"LEFT JOIN user_deck_characters b ON b.user_id=d.user_id AND b.user_deck_character_uuid=d.user_deck_character_uuid02 "+
		"LEFT JOIN user_deck_characters c ON c.user_id=d.user_id AND c.user_deck_character_uuid=d.user_deck_character_uuid03 "+
		"LEFT JOIN user_costumes c1 ON c1.user_id=d.user_id AND c1.user_costume_uuid=a.user_costume_uuid "+
		"LEFT JOIN user_costumes c2 ON c2.user_id=d.user_id AND c2.user_costume_uuid=b.user_costume_uuid "+
		"LEFT JOIN user_costumes c3 ON c3.user_id=d.user_id AND c3.user_costume_uuid=c.user_costume_uuid "+
		"WHERE d.user_id=? AND d.deck_type IN (1,2) AND (c1.costume_id IS NOT NULL OR c2.costume_id IS NOT NULL OR c3.costume_id IS NOT NULL) "+
		"ORDER BY d.deck_type DESC,d.user_deck_number LIMIT 1", id).
		Scan(&kind, &p.Team.Slot, &p.Team.Power, &p.Team.members[0], &p.Team.members[1], &p.Team.members[2])
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		p.Team = deck{}
	}
	p.Team.Arena = kind == 2
	if saved.favorite == 0 {
		saved.favorite = p.Team.members[0]
	}
	return p, saved, ctx.Err()
}
