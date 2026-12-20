package sqlite

import (
	"database/sql"
	"fmt"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/store"
)

// LoadFriendMenu reads the offline friends and Arena score used by both friend lists.
func (s *SQLiteStore) LoadFriendMenu(userID int64) (store.FriendState, int32, error) {
	var user store.UserState
	err := s.db.QueryRow("SELECT user_id FROM users WHERE user_id = ?", userID).Scan(&user.UserId)
	if err == sql.ErrNoRows {
		return store.FriendState{}, 0, store.ErrNotFound
	}
	if err != nil {
		return store.FriendState{}, 0, err
	}

	if err := loadExt(s.db, userID, &user); err != nil {
		return store.FriendState{}, 0, fmt.Errorf("user %d: %w", userID, err)
	}
	store.UpgradeTimeKeys(&user, gametime.NowMillis())
	return user.Ext.Friends, user.Ext.Pvp.Point, nil
}
