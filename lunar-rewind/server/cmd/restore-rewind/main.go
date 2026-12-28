// Restore one player's most recent pre-rewind save with Lunar Tear stopped.
package main

import (
	"flag"
	"log"
	"os"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/store/sqlite"
)

func main() {
	path := flag.String("db", "", "existing Lunar Tear SQLite database")
	id := flag.Int64("user", 0, "server user ID to restore")
	confirm := flag.Bool("confirm", false, "replace this player's progress since the last rewind")
	flag.Parse()
	if *path == "" || *id <= 0 || !*confirm {
		log.Fatal("Stop Lunar Tear and back up the database first. Usage: restore-rewind -db PATH -user ID -confirm")
	}
	if _, err := os.Stat(*path); err != nil {
		log.Fatal(err)
	}
	db, err := database.Open(*path)
	if err != nil {
		log.Fatal(err)
	}
	defer db.Close()
	if err := sqlite.New(db, nil).RestoreRewind(*id); err != nil {
		log.Fatal(err)
	}
	database.Checkpoint(db)
	log.Printf("Restored player %d to the last pre-rewind save", *id)
}
