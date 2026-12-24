package sqlite

import (
	"database/sql"
	"fmt"
)

// reopenLaterPvpWeeks lets this week and later ones be settled when they really
// end. Only weeks that are over are settled, so any of these was settled on a
// later date, before the calendar was turned off. A battle counts for one
// weekly reward: those settled there count no more. A standing goes once it is
// in its player's save (store.pullBackArenaRewards), not before.
func reopenLaterPvpWeeks(tx *sql.Tx, currentWeeklyVersion int64) error {
	for _, q := range []string{
		`UPDATE pvp_battles SET weekly_version = 0 WHERE weekly_version IN
			(SELECT weekly_version FROM pvp_weekly_settlements WHERE weekly_version >= ?)`,
		`DELETE FROM pvp_weekly_settlements WHERE weekly_version >= ?`,
		`DELETE FROM pvp_weekly_standings AS s WHERE s.weekly_version >= ? AND EXISTS (SELECT 1 FROM user_pvp_weekly_results r
			WHERE r.user_id = s.user_id AND r.pvp_weekly_version = s.weekly_version)`,
	} {
		if _, err := tx.Exec(q, currentWeeklyVersion); err != nil {
			return fmt.Errorf("reopen later pvp weeks: %w", err)
		}
	}

	return nil
}
