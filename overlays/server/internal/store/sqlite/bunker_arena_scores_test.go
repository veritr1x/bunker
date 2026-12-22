package sqlite

import (
	"context"
	"testing"

	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

func TestArenaScoreUpgrade(t *testing.T) {
	db, s, uid := openLoadTestStore(t)
	if err := s.OpenPvpSeason(1, false, 1); err != nil {
		t.Fatal(err)
	}
	if _, err := s.EnsurePvpEntry(1, uid, 4002, 1); err != nil {
		t.Fatal(err)
	}
	bots := make([]store.PvpBot, 4000)
	for i := range bots {
		var score int32
		switch {
		case i < 950:
			score = 36240
		case i < 2000:
			score = 36000
		case i < 2800:
			score = 29000
		case i < 3500:
			score = 22000
		default:
			score = 18000
		}
		bots[i] = store.PvpBot{PvpPoint: score, Deck: []byte{1}}
	}
	bots[1999].PvpPoint += 204
	bots[3750].DeckPower = 100000
	bots[3750].PvpPoint -= 204
	if err := s.CreatePvpBotLadder(1, bots); err != nil {
		t.Fatal(err)
	}
	if err := s.ReplacePvpMatching(uid, []store.PvpMatchingSlot{
		{Slot: 1, BotId: int64(store.PvpBotIdBase) + 3501},
		{Slot: 2, BotId: int64(store.PvpBotIdBase) + 3889},
	}); err != nil {
		t.Fatal(err)
	}
	// Re-run the migration with saved battles, and verify that applying it
	// to an already upgraded season cannot subtract the old scores twice.
	for range 2 {
		if _, err := db.Exec("DELETE FROM goose_db_version WHERE version_id IN (20261222120000, 20261222121000)"); err != nil {
			t.Fatal(err)
		}
		if err := migrations.Up(context.Background(), db); err != nil {
			t.Fatal(err)
		}
		for pos, want := range map[int]int{950: 36240, 951: 36150, 2000: 29204, 2800: 22000, 3500: 18000, 3751: 17760, 4000: 0} {
			var got int
			if err := db.QueryRow("SELECT pvp_point FROM pvp_bots WHERE bot_id = ? AND season_id = 1 AND deck = x'01'", int64(store.PvpBotIdBase)+int64(pos)).Scan(&got); err != nil {
				t.Fatal(err)
			}
			if got != want {
				t.Fatalf("position %d: score %d, want %d", pos, got, want)
			}
		}
		if entry, ok, err := s.PvpEntry(1, uid); err != nil || !ok || entry.PvpPoint != 4002 || entry.Rank >= 4000 {
			t.Fatalf("migrated player: %+v, %v", entry, err)
		}
		if slots, err := s.PvpMatching(uid); err != nil || len(slots) != 1 || slots[0].Slot != 2 {
			t.Fatalf("expected only the nearby opponent to stay: %v, %v", slots, err)
		}
		for _, point := range []int32{0, 4002, 8000, 16500} {
			var nearby int
			if err := db.QueryRow("SELECT count(*) FROM pvp_bots WHERE season_id = 1 AND abs(pvp_point - ?) <= 204", point).Scan(&nearby); err != nil || nearby < 3 {
				t.Fatalf("%d AP: %d nearby bots, %v", point, nearby, err)
			}
		}
	}
}
