package sqlite

import (
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"

	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
)

type extReader interface{ QueryRow(string, ...any) *sql.Row }

// loadExt reads Bunker's JSON save document; a missing one is empty. A
// document that cannot be read or decoded is an error: loading it as empty
// would let the next save write the empty document over it.
func loadExt(db extReader, uid int64, u *store.UserState) error {
	var data string
	err := db.QueryRow(`SELECT data FROM user_bunker_ext WHERE user_id = ?`, uid).Scan(&data)
	switch {
	case err == nil:
		if err := json.Unmarshal([]byte(data), &u.Ext); err != nil {
			return fmt.Errorf("decode user_bunker_ext: %w", err)
		}
	case !errors.Is(err, sql.ErrNoRows):
		return fmt.Errorf("load user_bunker_ext: %w", err)
	}
	// Apply to old backups too. A read does not write the save. The next
	// extension update persists the same mapping used by the friend list.
	pvp.RestoreBotFriends(&u.Ext.Friends)
	u.Ext.EnsureMaps()
	return nil
}

func saveExt(tx *sql.Tx, uid int64, ext store.ExtState) error {
	data, err := json.Marshal(ext)
	if err != nil {
		return err
	}
	_, err = tx.Exec(`INSERT INTO user_bunker_ext (user_id, data) VALUES (?, ?)
		ON CONFLICT(user_id) DO UPDATE SET data = excluded.data`, uid, string(data))
	return err
}
