package service

import (
	"context"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"
)

// After a battle the list holds three opponents of the grade the player is in
// now, none of the old three among them. No game data needed.
func TestRenewOpponents(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	st := sqlite.New(db, time.Now)
	uid, err := st.CreateUser("arena", model.DefaultPlatform)
	if err != nil {
		t.Fatal(err)
	}
	const season, group, now = 7, 1, int64(1_800_000_000_000)
	if err := st.OpenPvpSeason(season, false, now); err != nil {
		t.Fatal(err)
	}
	// Three grades of ten computer players each: 2,000s, 1,000s and below.
	var bots []store.PvpBot
	for i := range 30 {
		bots = append(bots, store.PvpBot{Name: "bot", PvpPoint: int32(2900 - i*100), Deck: []byte{1}})
	}
	if err := st.CreatePvpBotLadder(season, bots); err != nil {
		t.Fatal(err)
	}
	// The player has just won their way from the lowest grade into the middle
	// one; the three on the list are still from the lowest.
	if _, err := st.EnsurePvpEntry(season, uid, 1050, now); err != nil {
		t.Fatal(err)
	}
	old := []store.PvpMatchingSlot{{Slot: 0, BotId: store.PvpBotIdBase + 21}, {Slot: 1, BotId: store.PvpBotIdBase + 22}, {Slot: 2, BotId: store.PvpBotIdBase + 23}}
	if err := st.ReplacePvpMatching(uid, old); err != nil {
		t.Fatal(err)
	}
	s := &PvpServiceServer{users: st, sessions: st, arena: st}
	state := arenaState{active: true, nowMillis: now, season: masterdata.EntityMPvpSeason{PvpSeasonId: season, PvpGradeGroupId: group},
		cat: &runtime.Catalogs{Pvp: &masterdata.PvpCatalog{GradesByGroup: map[int32][]masterdata.EntityMPvpGradeGroup{group: {
			{PvpGradeGroupId: group, PvpGradeId: 1}, {PvpGradeGroupId: group, PvpGradeId: 2, NecessaryPvpPoint: 1000}, {PvpGradeGroupId: group, PvpGradeId: 3, NecessaryPvpPoint: 2000}}}}}}

	shown := old
	for battle := 1; battle <= 5; battle++ {
		if err := s.renewOpponents(uid, state); err != nil {
			t.Fatal(err)
		}
		slots, err := st.PvpMatching(uid)
		if err != nil || len(slots) != pvp.MatchingSlots {
			t.Fatalf("after battle %d: %v %v", battle, slots, err)
		}
		for i, slot := range slots {
			if slices.ContainsFunc(shown, func(o store.PvpMatchingSlot) bool { return o.BotId == slot.BotId }) {
				t.Fatalf("after battle %d: opponent %d is still on the list", battle, slot.BotId)
			}
			bot, ok, err := st.PvpBot(slot.BotId)
			if err != nil || !ok || bot.PvpPoint < 1000 || bot.PvpPoint >= 2000 || slot.Slot != int32(i) {
				t.Fatalf("after battle %d: slot %+v, %d points: not the player's grade (%v)", battle, slot, bot.PvpPoint, err)
			}
		}
		shown = slots
	}
}
