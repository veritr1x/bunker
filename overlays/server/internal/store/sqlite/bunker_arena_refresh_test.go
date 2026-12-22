package sqlite

import (
	"testing"

	"lunar-tear/server/internal/store"
)

func TestArenaLadderRefresh(t *testing.T) {
	db, s, uid := openLoadTestStore(t)
	// The app can write to the save directory but has no system temp directory.
	t.Setenv("TMPDIR", "")
	t.Setenv("SQLITE_TMPDIR", "")
	const season = 202001
	if err := s.OpenPvpSeason(season, false, 1); err != nil {
		t.Fatal(err)
	}
	if _, err := s.EnsurePvpEntry(season, uid, 4002, 1); err != nil {
		t.Fatal(err)
	}
	bots := make([]store.PvpBot, 4000)
	for i := range bots {
		bots[i] = store.PvpBot{PvpPoint: 18000, Deck: make([]byte, 2048)}
	}
	if err := s.CreatePvpBotLadder(season, bots); err != nil {
		t.Fatal(err)
	}
	id := int64(store.PvpBotIdBase) + 1
	if err := s.ReplacePvpMatching(uid, []store.PvpMatchingSlot{{Slot: 1, BotId: id}}); err != nil {
		t.Fatal(err)
	}
	if err := s.RecordPvpBotAttacks(season, uid, []store.PvpBotAttack{{BotId: id, FinishedAt: 2}},
		func(a, d int32, won bool) (int32, int32) { return a, d + 204 }); err != nil {
		t.Fatal(err)
	}
	if err := s.RetirePvpBotLadder(season); err != nil {
		t.Fatal(err)
	}
	if err := s.CreatePvpBotLadder(season, bots); err != nil {
		t.Fatal(err)
	}
	if match, err := s.PvpMatching(uid); err != nil || len(match) != 0 {
		t.Fatalf("old matching: %v, %v", match, err)
	}
	if entry, found, err := s.PvpEntry(season, uid); err != nil || !found || entry.PvpPoint != 4206 {
		t.Fatalf("player entry: %+v, %v", entry, err)
	}
	var active, retired int
	if err := db.QueryRow("SELECT sum(season_id = ?1), sum(season_id = -?1) FROM pvp_bots", season).Scan(&active, &retired); err != nil {
		t.Fatal(err)
	}
	if active != len(bots) || retired != 1 {
		t.Fatalf("active bots %d, retained for battle history %d", active, retired)
	}
	if _, ok, err := s.PvpBot(id); err != nil || !ok {
		t.Fatalf("defence log's attacker lost: %v", err)
	}
}
