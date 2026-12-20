package sqlite

import (
	"database/sql"
	"errors"
	"fmt"
	"strings"
	"sync/atomic"

	"lunar-tear/server/internal/store"
)

// SQLite's data_version counts commits from other connections. total_changes()
// covers writes made through this connection. The schema version also catches
// local DDL, which can change a query's result without changing any rows.
type collectionVersion struct {
	userID, connection, external, local, schema int64
}

type collectionSnapshot struct {
	version collectionVersion
	user    store.UserState
}

var nextReadConnection atomic.Int64

func readCollectionVersion(tx *sql.Tx, userID int64) (collectionVersion, bool) {
	const query = `SELECT id, data_version, total_changes(), schema_version
		FROM temp.reincomp_read_connection, pragma_data_version, pragma_schema_version`
	version := collectionVersion{userID: userID}
	read := func() error {
		return tx.QueryRow(query).Scan(&version.connection, &version.external, &version.local, &version.schema)
	}
	if read() == nil {
		return version, true
	}
	// Counters from different pooled connections cannot be compared. Give
	// each connection an identity for its lifetime, including after pool churn.
	if _, err := tx.Exec(`CREATE TEMP TABLE IF NOT EXISTS reincomp_read_connection AS SELECT ? AS id`, nextReadConnection.Add(1)); err != nil {
		return version, false
	}
	err := read()
	return version, err == nil
}

type saveRead struct {
	*sql.Tx
	rowsFailed bool
	err        error // the first failed read, for LoadUser to return
}

// fail records a read error. A save read with one is incomplete and must
// not be cached, returned or written back.
func (r *saveRead) fail(err error) {
	r.rowsFailed = true
	if r.err == nil {
		r.err = err
	}
}

func (r *saveRead) scan(rows *sql.Rows, fields ...any) {
	if err := rows.Scan(fields...); err != nil {
		r.fail(err)
	}
}

// one reads a one-row-per-player table. A missing row keeps the zero
// values: new players and older databases may not have every table's row.
func (r *saveRead) one(query string, uid int64, dest ...any) {
	err := r.QueryRow(query, uid).Scan(dest...)
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		r.fail(fmt.Errorf("load %s: %w", tableOf(query), err))
	}
}

// tableOf names the table a save query reads, for error messages.
func tableOf(query string) string {
	f := strings.Fields(query)
	for i := 0; i+1 < len(f); i++ {
		if strings.EqualFold(f[i], "FROM") {
			return f[i+1]
		}
	}
	return "save"
}

// Reuse the user row and map tables from the same SQLite snapshot. The
// transaction reads the profile, battle state and extension document on each
// call. Return private maps since callers update the result in place.
func (s *SQLiteStore) loadCollections(read *saveRead, userID int64) (store.UserState, error) {
	version, identified := readCollectionVersion(read.Tx, userID)
	if cached := s.collections.Load(); identified && cached != nil && cached.version == version {
		return store.CloneUserState(cached.user), nil
	}
	user, err := readUserCollections(read, userID)
	if err == nil && identified && !read.rowsFailed {
		s.collections.Store(&collectionSnapshot{version: version, user: user})
		return store.CloneUserState(user), nil
	}
	return user, err
}
