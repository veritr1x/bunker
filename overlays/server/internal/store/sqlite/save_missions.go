package sqlite

import (
	"database/sql"
	"strings"

	"lunar-tear/server/internal/store"
)

func loadMissions(db *saveRead, uid int64, missions map[int32]store.UserMissionState, ids []int32) {
	query := `SELECT mission_id, start_datetime, progress_value, mission_progress_status_type,
        clear_datetime, latest_version FROM user_missions WHERE user_id=?`
	args := []any{uid}
	if len(ids) != 0 {
		query += " AND mission_id IN (?" + strings.Repeat(",?", len(ids)-1) + ")"
		for _, id := range ids {
			args = append(args, id)
		}
	}
	readRows(db, func(rows *sql.Rows) {
		var m store.UserMissionState
		db.scan(rows, &m.MissionId, &m.StartDatetime, &m.ProgressValue, &m.MissionProgressStatusType,
			&m.ClearDatetime, &m.LatestVersion)
		missions[m.MissionId] = m
	}, query, args...)
}

func saveMissions(tx *sql.Tx, uid int64, before, after map[int32]store.UserMissionState, observed *saleSettingsWrites) error {
	var upsert *sql.Stmt
	record := func(id int32, result sql.Result) {
		if observed != nil {
			observed.record(result.RowsAffected())
			observed.missionIDs = append(observed.missionIDs, id)
		}
	}
	for id, m := range after {
		if old, ok := before[id]; ok && old == m {
			continue
		}
		if upsert == nil {
			stmt, err := tx.Prepare(`INSERT OR REPLACE INTO user_missions
                (user_id, mission_id, start_datetime, progress_value, mission_progress_status_type, clear_datetime, latest_version)
                VALUES (?,?,?,?,?,?,?)`)
			if err != nil {
				return err
			}
			upsert = stmt
			defer upsert.Close()
		}
		result, err := upsert.Exec(uid, id, m.StartDatetime, m.ProgressValue, m.MissionProgressStatusType, m.ClearDatetime, m.LatestVersion)
		if err != nil {
			return err
		}
		record(id, result)
	}
	for id := range before {
		if _, ok := after[id]; !ok {
			result, err := tx.Exec("DELETE FROM user_missions WHERE user_id=? AND mission_id=?", uid, id)
			if err != nil {
				return err
			}
			record(id, result)
		}
	}
	return nil
}
