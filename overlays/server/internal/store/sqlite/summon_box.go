package sqlite

import (
	"database/sql"

	"lunar-tear/server/internal/store"
)

// LoadSummonBox reads the level and prize counts together so the details page
// sees one draw state even if a draw or reset commits during the request.
func (s *SQLiteStore) LoadSummonBox(userID int64, bannerID int32) (store.GachaBannerState, error) {
	var box store.GachaBannerState
	rows, err := s.db.Query(`SELECT COALESCE(b.box_number, 0), d.box_item_id, COALESCE(d.count, 0)
		FROM users u
		LEFT JOIN user_gacha_banners b ON b.user_id = u.user_id AND b.gacha_id = ?
		LEFT JOIN user_gacha_banner_box_drew_counts d ON d.user_id = b.user_id AND d.gacha_id = b.gacha_id
		WHERE u.user_id = ?`, bannerID, userID)
	if err != nil {
		return box, err
	}
	defer rows.Close()

	found := false
	for rows.Next() {
		var item sql.NullInt32
		var count int32
		if err := rows.Scan(&box.BoxNumber, &item, &count); err != nil {
			return store.GachaBannerState{}, err
		}
		found = true
		if item.Valid {
			if box.BoxDrewCounts == nil {
				box.BoxDrewCounts = make(map[int32]int32)
			}
			box.BoxDrewCounts[item.Int32] = count
		}
	}
	if err := rows.Err(); err != nil {
		return store.GachaBannerState{}, err
	}
	if !found {
		return box, store.ErrNotFound
	}
	return box, nil
}
