package sqlite

import (
	"database/sql"
	"maps"

	"lunar-tear/server/internal/store"
)

// Counts rows changed directly by settings, missions, login and the extension document.
// SQLite counts any additional changes separately, invalidating the snapshot.
type saleSettingsWrites struct {
	rows       int64
	uncertain  bool
	missionIDs []int32
	scalars    bool
}

func (w *saleSettingsWrites) record(rows int64, err error) {
	if err != nil || rows != 1 {
		w.uncertain = true
		return
	}
	w.rows++
}

// Reuse collections only when the writer sees the cached database version.
func (s *SQLiteStore) beforeSaleSettingsWrite(tx *sql.Tx, uid int64, before map[int32]store.AutoSaleSettingState) *collectionSnapshot {
	cached := s.collections.Load()
	if cached == nil || !maps.Equal(cached.user.AutoSaleSettings, before) {
		return nil
	}
	version, ok := readCollectionVersion(tx, uid)
	if !ok || cached.version != version {
		return nil
	}
	return cached
}

func saleSettingsSnapshot(tx *sql.Tx, base *collectionSnapshot, after map[int32]store.AutoSaleSettingState, observed *saleSettingsWrites) *collectionSnapshot {
	if base == nil || observed == nil || observed.uncertain {
		return nil
	}
	expected := base.version
	expected.local += observed.rows
	version, ok := readCollectionVersion(tx, expected.userID)
	if !ok || version != expected {
		return nil
	}
	// A trigger could redirect one of the counted writes into another table.
	const triggers = `SELECT EXISTS (
		SELECT 1 FROM main.sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE IN
            ('user_auto_sale_settings', 'user_login', 'user_missions', 'user_bunker_ext')
		UNION ALL
		SELECT 1 FROM temp.sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE IN
            ('user_auto_sale_settings', 'user_login', 'user_missions', 'user_bunker_ext')
	)`
	var hasTrigger bool
	if err := tx.QueryRow(triggers).Scan(&hasTrigger); err != nil || hasTrigger {
		return nil
	}
	rows, err := tx.Query(`SELECT possession_auto_sale_item_type, possession_auto_sale_item_value
		FROM user_auto_sale_settings WHERE user_id=?`, expected.userID)
	if err != nil {
		return nil
	}
	defer rows.Close()
	saved := make(map[int32]store.AutoSaleSettingState, len(after))
	for rows.Next() {
		var setting store.AutoSaleSettingState
		if err := rows.Scan(&setting.PossessionAutoSaleItemType, &setting.PossessionAutoSaleItemValue); err != nil {
			return nil
		}
		saved[setting.PossessionAutoSaleItemType] = setting
	}
	if rows.Err() != nil || !maps.Equal(saved, after) {
		return nil
	}
	updated := *base
	updated.version = version
	updated.user.AutoSaleSettings = saved
	// Read back mission rows in their persisted form, including imported save keys.
	if len(observed.missionIDs) != 0 {
		read := &saveRead{Tx: tx}
		var missions map[int32]store.UserMissionState
		// Leave one of the 999 SQLite bind parameters for the user ID.
		if len(observed.missionIDs) > 998 {
			missions = make(map[int32]store.UserMissionState)
			loadMissions(read, expected.userID, missions, nil)
		} else {
			missions = maps.Clone(base.user.Missions)
			if missions == nil {
				missions = make(map[int32]store.UserMissionState)
			}
			for _, id := range observed.missionIDs {
				delete(missions, id)
			}
			loadMissions(read, expected.userID, missions, observed.missionIDs)
			// REPLACE can also evict an unchanged row if an imported schema
			// has another unique index. SQLite omits that delete from total_changes.
			var count int
			if err := tx.QueryRow("SELECT count(*) FROM user_missions WHERE user_id=?", expected.userID).Scan(&count); err != nil || count != len(missions) {
				return nil
			}
		}
		if read.rowsFailed {
			return nil
		}
		updated.user.Missions = missions
	}
	return &updated
}
