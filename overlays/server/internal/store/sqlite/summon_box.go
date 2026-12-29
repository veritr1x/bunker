package sqlite

import (
	"database/sql"
	"fmt"

	"lunar-tear/server/internal/store"
)

// LoadSummonBox reads the level, counts and refill month together so the details page
// sees one draw state even if a draw or reset commits during the request.
func (s *SQLiteStore) LoadSummonBox(userID int64, bannerID int32) (store.GachaBannerState, int64, error) {
	var box store.GachaBannerState
	var month int64
	rows, err := s.db.Query(`SELECT COALESCE(b.box_number, 0), d.box_item_id, COALESCE(d.count, 0),
		COALESCE((SELECT json_extract(data, ?) FROM user_bunker_ext WHERE user_id = ?), 0)
		FROM users u
		LEFT JOIN user_gacha_banners b ON b.user_id = u.user_id AND b.gacha_id = ?
		LEFT JOIN user_gacha_banner_box_drew_counts d ON d.user_id = b.user_id AND d.gacha_id = b.gacha_id
		WHERE u.user_id = ?`, fmt.Sprintf(`$.boxMonth."%d"`, bannerID), userID, bannerID, userID)
	if err != nil {
		return box, 0, err
	}
	defer rows.Close()

	found := false
	for rows.Next() {
		var item sql.NullInt32
		var count int32
		if err := rows.Scan(&box.BoxNumber, &item, &count, &month); err != nil {
			return store.GachaBannerState{}, 0, err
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
		return store.GachaBannerState{}, 0, err
	}
	if !found {
		return box, 0, store.ErrNotFound
	}
	return box, month, nil
}
