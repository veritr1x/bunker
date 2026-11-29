package sqlite

import (
	"database/sql"

	"lunar-tear/server/internal/store"
)

// LoadHeaderNotification reads the badge and the live gift count from the same snapshot.
func (s *SQLiteStore) LoadHeaderNotification(userID, nowMillis int64) (store.NotificationState, error) {
	var header store.NotificationState
	err := s.db.QueryRow(`SELECT
		(SELECT COUNT(*) FROM user_gifts g WHERE g.user_id = u.user_id AND g.is_received = 0
			AND (g.expiration_datetime IS NULL OR g.expiration_datetime = 0 OR g.expiration_datetime >= ?)),
		COALESCE(n.friend_request_receive_count, 0), COALESCE(n.is_exist_unread_information, 0) != 0
		FROM users u LEFT JOIN user_notification n ON n.user_id = u.user_id
		WHERE u.user_id = ?`, nowMillis, userID).
		Scan(&header.GiftNotReceiveCount, &header.FriendRequestReceiveCount, &header.IsExistUnreadInformation)
	if err == sql.ErrNoRows {
		return store.NotificationState{}, store.ErrNotFound
	}
	return header, err
}
