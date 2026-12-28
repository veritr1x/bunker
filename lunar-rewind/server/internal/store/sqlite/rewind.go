package sqlite

import (
	"bytes"
	"database/sql"
	"encoding/gob"
	"errors"

	"lunar-tear/server/internal/store"
)

// The checkpoint and the edit commit together under the same per-player lock
// as ordinary gameplay. Do not run the mission evaluation hook on a save edit.
func (s *SQLiteStore) RewindStory(id int64, change func(*store.UserState) error) error {
	defer s.userLocks.lock(id)()
	before, err := s.LoadUser(id)
	if err != nil {
		return err
	}
	after := store.CloneUserState(before)
	if err := change(&after); err != nil {
		return err
	}
	var snapshot bytes.Buffer
	if err := gob.NewEncoder(&snapshot).Encode(&before); err != nil {
		return err
	}
	return inTx(s.db, func(tx *sql.Tx) error {
		if _, err := tx.Exec(`CREATE TABLE IF NOT EXISTS bunker_rewind_backups (
            user_id INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
            created_ms INTEGER NOT NULL, snapshot BLOB NOT NULL)`); err != nil {
			return err
		}
		if _, err := tx.Exec(`INSERT OR REPLACE INTO bunker_rewind_backups(user_id,created_ms,snapshot)
            VALUES (?,?,?)`, id, s.clock().UnixMilli(), snapshot.Bytes()); err != nil {
			return err
		}
		return diffAndSave(tx, id, &before, &after)
	})
}

// RestoreRewind is only exposed to the offline operator command, never over RPC.
func (s *SQLiteStore) RestoreRewind(id int64) error {
	defer s.userLocks.lock(id)()
	current, err := s.LoadUser(id)
	if err != nil {
		return err
	}
	return inTx(s.db, func(tx *sql.Tx) error {
		var data []byte
		if err := tx.QueryRow("SELECT snapshot FROM bunker_rewind_backups WHERE user_id=?", id).Scan(&data); err != nil {
			return err
		}
		var original store.UserState
		if err := gob.NewDecoder(bytes.NewReader(data)).Decode(&original); err != nil {
			return err
		}
		if original.UserId != id || original.Uuid != current.Uuid {
			return errors.New("backup belongs to a different player")
		}
		if err := diffAndSave(tx, id, &current, &original); err != nil {
			return err
		}
		_, err := tx.Exec("DELETE FROM bunker_rewind_backups WHERE user_id=?", id)
		return err
	})
}
