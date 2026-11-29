package sqlite

import (
	"database/sql"
	"strings"

	"lunar-tear/server/internal/store"
)

// A calendar change can mirror hundreds of quest clears at once. Each
// statement stays below 999 parameters, including the 12-column quest rows.
type questInserts struct {
	tx            *sql.Tx
	prefix, tuple string
	args          []any
	rows          int
}

func (q *questInserts) add(values ...any) error {
	q.args = append(q.args, values...)
	q.rows++
	if q.rows == 64 {
		return q.flush()
	}
	return nil
}

func (q *questInserts) flush() error {
	if q.rows == 0 {
		return nil
	}
	values := q.tuple + strings.Repeat(","+q.tuple, q.rows-1)
	_, err := q.tx.Exec(q.prefix+values, q.args...)
	q.rows = 0
	q.args = q.args[:0]
	return err
}

func saveQuestProgress(tx *sql.Tx, uid int64, before, after *store.UserState) error {
	quests := questInserts{
		tx: tx,
		prefix: `INSERT OR REPLACE INTO user_quests (
            user_id, quest_id, quest_state_type, is_battle_only, user_deck_number, latest_start_datetime,
            clear_count, daily_clear_count, last_clear_datetime, shortest_clear_frames, is_reward_granted, latest_version
        ) VALUES `,
		tuple: "(?,?,?,?,?,?,?,?,?,?,?,?)",
	}
	for id, q := range after.Quests {
		if old, ok := before.Quests[id]; ok && old == q {
			continue
		}
		if err := quests.add(uid, id, int32(q.QuestStateType), boolToInt(q.IsBattleOnly), q.UserDeckNumber,
			q.LatestStartDatetime, q.ClearCount, q.DailyClearCount, q.LastClearDatetime, q.ShortestClearFrames,
			boolToInt(q.IsRewardGranted), q.LatestVersion); err != nil {
			return err
		}
	}
	if err := quests.flush(); err != nil {
		return err
	}
	for id := range before.Quests {
		if _, ok := after.Quests[id]; !ok {
			if _, err := tx.Exec("DELETE FROM user_quests WHERE user_id=? AND quest_id=?", uid, id); err != nil {
				return err
			}
		}
	}

	missions := questInserts{
		tx: tx,
		prefix: `INSERT OR REPLACE INTO user_quest_missions (
            user_id, quest_id, quest_mission_id, progress_value, is_clear, latest_clear_datetime, latest_version
        ) VALUES `,
		tuple: "(?,?,?,?,?,?,?)",
	}
	for key, m := range after.QuestMissions {
		if old, ok := before.QuestMissions[key]; ok && old == m {
			continue
		}
		if err := missions.add(uid, key.QuestId, key.QuestMissionId, m.ProgressValue, boolToInt(m.IsClear),
			m.LatestClearDatetime, m.LatestVersion); err != nil {
			return err
		}
	}
	if err := missions.flush(); err != nil {
		return err
	}
	for key := range before.QuestMissions {
		if _, ok := after.QuestMissions[key]; !ok {
			if _, err := tx.Exec("DELETE FROM user_quest_missions WHERE user_id=? AND quest_id=? AND quest_mission_id=?",
				uid, key.QuestId, key.QuestMissionId); err != nil {
				return err
			}
		}
	}
	return nil
}
