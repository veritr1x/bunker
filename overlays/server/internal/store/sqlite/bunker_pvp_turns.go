package sqlite

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// Bunker: season turns (store.PvpTurnRepository, pvp/bunker_season.go).

func (s *SQLiteStore) PvpSeasonClosed(seasonId int32) (bool, error) {
	return exists(s.db, `SELECT 1 FROM pvp_seasons WHERE season_id = ? AND closed_at != 0`, seasonId)
}

func (s *SQLiteStore) PvpUnclaimedSeasonUserIds(seasonId int32) ([]int64, error) {
	rows, err := s.db.Query(`SELECT user_id FROM pvp_season_entries
		WHERE season_id = ? AND final_rank > 0 AND season_reward_claimed = 0 ORDER BY user_id`, seasonId)
	if err != nil {
		return nil, fmt.Errorf("query unclaimed pvp season %d: %w", seasonId, err)
	}
	defer rows.Close()

	return scanInt64s(rows)
}

func (s *SQLiteStore) ResetPvpSeason(seasonId int32) error {
	return inTx(s.db, func(tx *sql.Tx) error {
		closed, err := exists(tx, `SELECT 1 FROM pvp_seasons WHERE season_id = ? AND closed_at != 0`, seasonId)
		if err != nil || !closed {
			return err
		}
		for _, q := range []string{
			`DELETE FROM pvp_matchings WHERE bot_id IN (SELECT bot_id FROM pvp_bots WHERE season_id = ?1)`,
			`DELETE FROM pvp_battles WHERE season_id = ?1`,
			`DELETE FROM bunker_pvp_bot_attacks WHERE season_id = ?1`,
			`DELETE FROM pvp_bots WHERE season_id = ?1`,
			`DELETE FROM pvp_season_entries WHERE season_id = ?1`,
			`DELETE FROM pvp_seasons WHERE season_id = ?1`,
		} {
			if _, err := tx.Exec(q, seasonId); err != nil {
				return fmt.Errorf("reset pvp season %d: %w", seasonId, err)
			}
		}

		return nil
	})
}

func (s *SQLiteStore) RetirePvpBotLadder(seasonId int32) error {
	return inTx(s.db, func(tx *sql.Tx) error {
		if _, err := tx.Exec(`DELETE FROM pvp_matchings WHERE bot_id IN (SELECT bot_id FROM pvp_bots WHERE season_id = ?)`, seasonId); err != nil {
			return fmt.Errorf("clear pvp matchings of season %d: %w", seasonId, err)
		}
		if _, err := tx.Exec(`UPDATE pvp_bots SET season_id = -season_id WHERE season_id = ?`, seasonId); err != nil {
			return fmt.Errorf("retire pvp bots of season %d: %w", seasonId, err)
		}

		return nil
	})
}

func (s *SQLiteStore) PvpBotPosition(botId int64) (int, bool, error) {
	var position sql.NullInt64
	err := s.db.QueryRow(`SELECT ?1 - (SELECT MIN(f.bot_id) FROM pvp_bots f WHERE f.season_id = b.season_id)
		FROM pvp_bots b WHERE b.bot_id = ?1 AND b.season_id > 0`, botId).Scan(&position)
	if err == sql.ErrNoRows || err == nil && !position.Valid {
		return 0, false, nil
	}
	if err != nil {
		return 0, false, fmt.Errorf("query pvp bot position: %w", err)
	}

	return int(position.Int64), true, nil
}

func (s *SQLiteStore) RecordPvpBotAttacks(seasonId int32, userId int64, attacks []store.PvpBotAttack, settle store.PvpSettleFunc) error {
	return inTx(s.db, func(tx *sql.Tx) error {
		var point int32
		if err := tx.QueryRow(`SELECT pvp_point FROM pvp_season_entries WHERE season_id = ? AND user_id = ?`, seasonId, userId).Scan(&point); err != nil {
			if err == sql.ErrNoRows {
				return nil
			}
			return fmt.Errorf("load pvp entry for bot attacks: %w", err)
		}
		for _, a := range attacks {
			_, after := settle(a.AttackerPoint, point, a.AttackerWon)
			after = max(after, 0)
			costumeIds, err := json.Marshal(a.AttackerCostumeIds)
			if err != nil {
				return err
			}
			won, lost := 1, 0
			if a.AttackerWon {
				won, lost = 0, 1
			}
			if _, err := tx.Exec(`UPDATE pvp_season_entries SET pvp_point = ?, point_updated_at = ?,
					defense_win_count = defense_win_count + ?, defense_lose_count = defense_lose_count + ?,
					defense_pvp_point = defense_pvp_point + ?
				WHERE season_id = ? AND user_id = ?`, after, a.FinishedAt, won, lost, after-point, seasonId, userId); err != nil {
				return fmt.Errorf("apply pvp bot attack: %w", err)
			}
			if _, err := tx.Exec(`INSERT INTO bunker_pvp_bot_attacks (season_id, defender_user_id, bot_id, finished_at,
					is_attacker_victory, attacker_point, attacker_rank, defender_before_point, defender_after_point,
					attacker_deck_power, attacker_costume_ids)
				VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`, seasonId, userId, a.BotId, a.FinishedAt, a.AttackerWon,
				a.AttackerPoint, a.AttackerRank, point, after, a.AttackerDeckPower, string(costumeIds)); err != nil {
				return fmt.Errorf("record pvp bot attack: %w", err)
			}
			point = after
		}

		return nil
	})
}

func (s *SQLiteStore) PvpBotAttackLog(userId int64, seasonId int32, limit int) ([]store.PvpBotAttack, error) {
	rows, err := s.db.Query(`SELECT season_id, defender_user_id, bot_id, finished_at, is_attacker_victory, attacker_point,
			attacker_rank, defender_before_point, defender_after_point, attacker_deck_power, attacker_costume_ids
		FROM bunker_pvp_bot_attacks WHERE defender_user_id = ? AND season_id = ?
		ORDER BY finished_at DESC, attack_id DESC LIMIT ?`, userId, seasonId, limit)
	if err != nil {
		return nil, fmt.Errorf("query pvp bot attacks: %w", err)
	}
	defer rows.Close()

	var out []store.PvpBotAttack
	for rows.Next() {
		var a store.PvpBotAttack
		var costumeIds string
		if err := rows.Scan(&a.SeasonId, &a.DefenderUserId, &a.BotId, &a.FinishedAt, &a.AttackerWon, &a.AttackerPoint,
			&a.AttackerRank, &a.DefenderBeforePoint, &a.DefenderAfterPoint, &a.AttackerDeckPower, &costumeIds); err != nil {
			return nil, fmt.Errorf("scan pvp bot attack: %w", err)
		}
		if err := json.Unmarshal([]byte(costumeIds), &a.AttackerCostumeIds); err != nil {
			return nil, fmt.Errorf("decode pvp bot attack costumes: %w", err)
		}
		out = append(out, a)
	}

	return out, rows.Err()
}

func (s *SQLiteStore) PvpBotAtPlace(seasonId int32, place int) (int64, bool, error) {
	var botId sql.NullInt64
	err := s.db.QueryRow(`SELECT bot_id FROM pvp_bots WHERE season_id = ?1
		AND bot_id = (SELECT MIN(bot_id) FROM pvp_bots WHERE season_id = ?1) + ?2`, seasonId, place).Scan(&botId)
	if err == sql.ErrNoRows {
		return 0, false, nil
	}
	if err != nil {
		return 0, false, fmt.Errorf("query pvp bot at place: %w", err)
	}

	return botId.Int64, botId.Valid, nil
}

// SetPvpEntryPoint gives a player point Arena points in seasonId (Pod
// Programs › Players › Arena points); the entry must exist.
func (s *SQLiteStore) SetPvpEntryPoint(seasonId int32, userId int64, point int32, nowMillis int64) error {
	_, err := s.db.Exec(`UPDATE pvp_season_entries SET pvp_point = ?, point_updated_at = ? WHERE season_id = ? AND user_id = ?`,
		point, nowMillis, seasonId, userId)
	if err != nil {
		return fmt.Errorf("set pvp points: %w", err)
	}

	return nil
}

func (s *SQLiteStore) ImportPvpEntry(e store.PvpSeasonEntry, bestRank int32) error {
	_, err := s.db.Exec(`INSERT OR IGNORE INTO pvp_season_entries (season_id, user_id, pvp_point, point_updated_at,
			attack_win_count, attack_lose_count, defense_win_count, defense_lose_count, defense_pvp_point, best_rank)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`, e.SeasonId, e.UserId, e.PvpPoint, e.PointUpdatedAt,
		e.AttackWinCount, e.AttackLoseCount, e.DefenseWinCount, e.DefenseLoseCount, e.DefensePvpPoint, bestRank)
	if err != nil {
		return fmt.Errorf("import pvp entry: %w", err)
	}

	return nil
}

// ImportPvpWeek stands in for the battles a 2.7.0 save fought in its last
// week: a finished battle with no opponent (the attack log skips it), which
// the weekly settlement picks up; or, once the week is settled, the player's
// standing in it.
func (s *SQLiteStore) ImportPvpWeek(seasonId int32, userId, weeklyVersion, playedAt int64) error {
	return inTx(s.db, func(tx *sql.Tx) error {
		var settled int
		if err := tx.QueryRow(`SELECT COUNT(*) FROM pvp_weekly_settlements WHERE weekly_version = ?`, weeklyVersion).Scan(&settled); err != nil {
			return fmt.Errorf("query pvp weekly settlement: %w", err)
		}
		if settled > 0 {
			if _, err := tx.Exec(`INSERT OR IGNORE INTO pvp_weekly_standings (weekly_version, user_id, season_id, final_point, final_rank)
				SELECT ?1, e.user_id, e.season_id, e.pvp_point, `+pvpEntryRank+`
				FROM pvp_season_entries e WHERE e.season_id = ?2 AND e.user_id = ?3`, weeklyVersion, seasonId, userId); err != nil {
				return fmt.Errorf("import pvp weekly standing: %w", err)
			}
			return nil
		}
		if _, err := tx.Exec(`INSERT INTO pvp_battles (season_id, weekly_version, attacker_user_id, state, started_at, finished_at,
				attacker_deck_power, attacker_costume_ids, defender_deck_power, defender_costume_ids)
			VALUES (?, ?, ?, ?, ?, ?, 0, '[]', 0, '[]')`, seasonId, weeklyVersion, userId, model.PvpBattleStateFinished, playedAt, playedAt); err != nil {
			return fmt.Errorf("import pvp week: %w", err)
		}
		return nil
	})
}
