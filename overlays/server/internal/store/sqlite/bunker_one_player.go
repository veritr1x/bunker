package sqlite

import "database/sql"

// One player on every device (interceptor.OnePlayer): the device ID every
// device signs in with is the save's own, the one Pod Programs' Players treat
// as this device's (android_players._device_id).

// SharedDeviceID is the ID behind the newest sign-in; before any, after a
// save import (which ends the sign-ins), the most recently started player's,
// as mobile's devicePlayer reads it; "" in an empty save.
func (s *SQLiteStore) SharedDeviceID() (string, error) {
	var uuid string
	err := s.db.QueryRow(`SELECT uuid FROM sessions ORDER BY rowid DESC LIMIT 1`).Scan(&uuid)
	if err == sql.ErrNoRows {
		err = s.db.QueryRow(`SELECT uuid FROM users ORDER BY game_start_datetime DESC, user_id DESC LIMIT 1`).Scan(&uuid)
	}
	if err == sql.ErrNoRows {
		return "", nil
	}
	return uuid, err
}

// EndOtherSessions ends every sign-in but sessionKey's: the newest sign-in plays.
func (s *SQLiteStore) EndOtherSessions(sessionKey string) error {
	_, err := s.db.Exec(`DELETE FROM sessions WHERE session_key <> ?`, sessionKey)
	return err
}
