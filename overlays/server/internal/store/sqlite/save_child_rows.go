package sqlite

import (
	"database/sql"
	"slices"
)

// Save only the parents whose ordered child rows changed. A removed key has no replacement rows.
func saveChildRows[T comparable](tx *sql.Tx, uid int64, table, parentColumn string, before, after map[string][]T, insert func(string, int, T) error) error {
	remove := "DELETE FROM " + table + " WHERE user_id=? AND " + parentColumn + "=?"
	for parent, old := range before {
		if len(old) > 0 && !slices.Equal(old, after[parent]) {
			if _, err := tx.Exec(remove, uid, parent); err != nil {
				return err
			}
		}
	}
	for parent, rows := range after {
		if slices.Equal(before[parent], rows) {
			continue
		}
		for i, v := range rows {
			if err := insert(parent, i, v); err != nil {
				return err
			}
		}
	}
	return nil
}
