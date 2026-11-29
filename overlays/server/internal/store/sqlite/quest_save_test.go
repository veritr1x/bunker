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

func TestQuestSaveRollsBackWithRewards(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "quest.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	s := New(db, time.Now)
	id, err := s.CreateUser("quests", model.ClientPlatform{})
	if err != nil {
		t.Fatal(err)
	}
	const first int32 = 900001
	const count int32 = 150
	initial, err := s.loadStored(id)
	if err != nil {
		t.Fatal(err)
	}
	apply := func(u *store.UserState) {
		u.Gem.FreeGem += 100
		u.Materials[900105] += 3
		for i := int32(0); i < count; i++ {
			quest := first + i
			u.Quests[quest] = store.UserQuestState{QuestId: quest, QuestStateType: 2, ClearCount: 1, IsRewardGranted: true, UserDeckNumber: 3}
			key := store.QuestMissionKey{QuestId: quest, QuestMissionId: 7}
			u.QuestMissions[key] = store.UserQuestMissionState{QuestId: quest, QuestMissionId: 7, ProgressValue: 1, IsClear: true, LatestVersion: 300}
		}
	}
	for _, reject := range []struct{ table, key string }{
		{"user_quests", "quest_id"}, {"user_quest_missions", "quest_id"}, {"user_materials", "material_id"},
	} {
		t.Run(reject.table, func(t *testing.T) {
			if _, err := db.Exec("CREATE TRIGGER reject_quest BEFORE INSERT ON " + reject.table + " WHEN NEW." + reject.key + "=900105 BEGIN SELECT RAISE(ABORT,'quest write failed'); END"); err != nil {
				t.Fatal(err)
			}
			defer func() {
				if _, err := db.Exec("DROP TRIGGER reject_quest"); err != nil {
					t.Fatal(err)
				}
			}()
			if _, err := s.UpdateUser(id, apply); err == nil {
				t.Fatal("reported a successful clear after SQLite rejected a quest row")
			}
			got, err := s.loadStored(id)
			if err != nil {
				t.Fatal(err)
			}
			if got.Gem != initial.Gem || got.Materials[900105] != initial.Materials[900105] || len(got.Quests) != len(initial.Quests) || len(got.QuestMissions) != len(initial.QuestMissions) {
				t.Fatal("part of the failed clear persisted")
			}
		})
	}
	if _, err := s.UpdateUser(id, apply); err != nil {
		t.Fatal(err)
	}
	got, err := s.loadStored(id)
	if err != nil {
		t.Fatal(err)
	}
	for i := int32(0); i < count; i++ {
		quest := first + i
		key := store.QuestMissionKey{QuestId: quest, QuestMissionId: 7}
		if got.Quests[quest].ClearCount != 1 || got.Quests[quest].UserDeckNumber != 3 || !got.Quests[quest].IsRewardGranted || !got.QuestMissions[key].IsClear || got.QuestMissions[key].LatestVersion != 300 {
			t.Fatalf("missing saved clear or mission for %d", quest)
		}
	}
	if got.Gem.FreeGem != initial.Gem.FreeGem+100 || got.Materials[900105] != initial.Materials[900105]+3 {
		t.Fatal("reward was not granted exactly once")
	}
	key := store.QuestMissionKey{QuestId: first, QuestMissionId: 7}
	remove := func(u *store.UserState) { delete(u.Quests, first); delete(u.QuestMissions, key) }
	if _, err := db.Exec("CREATE TRIGGER reject_remove BEFORE DELETE ON user_quest_missions BEGIN SELECT RAISE(ABORT,'delete failed'); END"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.UpdateUser(id, remove); err == nil {
		t.Fatal("ignored a failed mission removal")
	}
	if _, err := db.Exec("DROP TRIGGER reject_remove"); err != nil {
		t.Fatal(err)
	}
	got, err = s.loadStored(id)
	if err != nil || got.Quests[first].ClearCount != 1 || !got.QuestMissions[key].IsClear {
		t.Fatal("failed deletion removed part of the save", err)
	}
	if _, err := s.UpdateUser(id, remove); err != nil {
		t.Fatal(err)
	}
	got, err = s.loadStored(id)
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := got.Quests[first]; ok {
		t.Fatal("quest was not removed")
	}
	if _, ok := got.QuestMissions[key]; ok {
		t.Fatal("mission was not removed")
	}
}
