package lunarbase

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/questflow"
	"lunar-tear/server/internal/store"
)

func TestStoryJumpEventTutorials(t *testing.T) {
	for env, master := range storyMasters(t) {
		t.Run(env, func(t *testing.T) {
			h, p, err := storyHandler(master)
			if err != nil {
				t.Fatal(err)
			}
			for _, route := range []int32{2, 3} {
				u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
				u.Costumes["c1"] = store.CostumeState{UserCostumeUuid: "c1", CostumeId: 10100}
				u.MainQuest.HeadQuestSceneId = 2
				jump := func(target int32, want map[int32]int32) {
					t.Helper()
					_, err := h.JumpMainStory(u, p, questflow.StoryTarget{QuestId: target, Season2Route: route}, 1000)
					if err != nil {
						t.Fatalf("jump to %d: %v", target, err)
					}
					for id, phase := range want {
						if got, ok := u.Tutorials[id]; got.ProgressPhase != phase || ok != (phase != 0) {
							t.Fatalf("quest %d, tutorial %d: %+v, want phase %d", target, id, got, phase)
						}
					}
				}
				jump(5, map[int32]int32{27: 10, 6: 0, 37: 0})
				jump(8, map[int32]int32{6: 10, 37: 10, 10: 0})
				if len(u.CageOrnamentRewards) != 0 {
					t.Fatal("jump claimed a bird")
				}
				jump(32, map[int32]int32{10: 0})
				base := (route + 1) * 100
				jump(base+8, map[int32]int32{10: 20, 101: 0, 102: 0, 401: 0})
				jump(base+11, map[int32]int32{101: 10, 102: 0})
				jump(base+21, map[int32]int32{102: 10, 401: 0})
				jump(519, map[int32]int32{401: 10, 1901: 0, 1907: 0})
				jump(520, map[int32]int32{1901: 20, 1902: 20, 1906: 20, 1907: 20,
					1903: 0, 1904: 0, 1905: 0, 9: 0, 38: 0, 39: 0})
			}
		})
	}
}
