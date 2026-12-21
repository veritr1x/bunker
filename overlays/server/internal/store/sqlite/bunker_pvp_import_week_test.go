package sqlite

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/migrations"
)

// A 2.7.0 save that battled in the week it moved settles for that week: at
// the reset if the week was still running, at once if it was settled already.
// The stand-in battle stays out of the attack log.
func TestImportPvpWeekSettles(t *testing.T) {
	ctx := context.Background()
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(ctx, db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	const season, week, nextWeek = int32(202038), int64(1_000_000), int64(1_000_000 + 7*24*3600*1000)
	if err := s.OpenPvpSeason(season, false, week); err != nil {
		t.Fatal(err)
	}
	import1 := func(uuid string, point int32) int64 {
		uid, err := s.CreateUser(uuid, model.ClientPlatform{})
		if err != nil {
			t.Fatal(err)
		}
		if err := s.ImportPvpEntry(store.PvpSeasonEntry{SeasonId: season, UserId: uid, PvpPoint: point, PointUpdatedAt: week + 5}, 0); err != nil {
			t.Fatal(err)
		}
		if err := s.ImportPvpWeek(season, uid, week, week+5); err != nil {
			t.Fatal(err)
		}
		return uid
	}

	first := import1("first", 36240)
	if got, err := s.PvpPendingWeeklyStandings(first); err != nil || len(got) != 0 {
		t.Fatalf("before the reset: %v %+v", err, got)
	}
	if err := s.SettlePvpWeeks(nextWeek, nextWeek); err != nil {
		t.Fatal(err)
	}
	got, err := s.PvpPendingWeeklyStandings(first)
	if err != nil || len(got) != 1 || got[0].WeeklyVersion != week || got[0].SeasonId != season || got[0].FinalPoint != 36240 || got[0].FinalRank != 1 {
		t.Fatalf("after the reset: %v %+v", err, got)
	}

	late := import1("late", 100)
	got, err = s.PvpPendingWeeklyStandings(late)
	if err != nil || len(got) != 1 || got[0].WeeklyVersion != week || got[0].FinalRank != 2 {
		t.Fatalf("settled week: %v %+v", err, got)
	}

	if log, err := s.PvpAttackLog(first, season, 10); err != nil || len(log) != 1 || log[0].DefenderBotId != 0 || log[0].DefenderUserId != 0 {
		t.Fatalf("stand-in battle: %v %+v", err, log)
	}
}
