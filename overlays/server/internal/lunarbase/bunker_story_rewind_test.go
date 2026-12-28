package lunarbase

import (
	"fmt"
	"reflect"
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func rewindSave(t *testing.T, path string) store.UserState {
	t.Helper()
	db, st, err := openDB(path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	u, err := st.LoadUser(1)
	if err != nil {
		t.Fatal(err)
	}
	return u
}

// The real catalog has separate quest IDs (and often separate reward groups)
// for the same Sun/Moon milestone. Exercise both directions through SQLite.
func TestRewindStorySave(t *testing.T) {
	for env, master := range storyMasters(t) {
		for _, tc := range []struct{ played, other, prologue, scene, battle, original int32 }{
			{2, 3, 401, 1201, 405, 305}, {3, 2, 301, 601, 305, 405},
		} {
			t.Run(fmt.Sprintf("%s/%d-to-%d", env, tc.played, tc.other), func(t *testing.T) {
				path := storySave(t)
				request := func(q, route int32, options string) string {
					return fmt.Sprintf(`{"action":"story_jump","user_id":1,"db_path":%q,"master_data_path":%q,"story":{"quest_id":%d,"season2_route":%d%s}}`, path, master, q, route, options)
				}
				storyRun(t, request(502, tc.played, ""))
				before := rewindSave(t, path)
				if !before.Quests[tc.original].IsRewardGranted || before.Quests[tc.battle].ClearCount != 0 {
					t.Fatal("fixture did not finish exactly one route")
				}
				const rewind = `,"rewind":true,"from_quest_id":502`
				if ok, _ := actionReply(t, request(tc.prologue, tc.other, "")); ok {
					t.Fatal("normal jump rewound the save")
				}
				if ok, _ := actionReply(t, request(tc.prologue, tc.other, `,"rewind":true,"from_quest_id":501`)); ok {
					t.Fatal("stale preview accepted")
				}
				_, dry := storyRun(t, request(tc.prologue, tc.other, rewind+`,"dry_run":true`))
				if dry["rewind"] != true || dry["reset_count"] != float64(64) || dry["carried_count"] != float64(0) || !reflect.DeepEqual(before, rewindSave(t, path)) {
					t.Fatalf("preview changed the save or counted the wrong clears: %v", dry)
				}
				applied, _ := storyRun(t, request(tc.prologue, tc.other, rewind))
				after := rewindSave(t, path)
				m := after.MainQuest
				if applied != 64 || m.MainQuestSeasonId != 2 || m.CurrentMainQuestRouteId != tc.other || m.CurrentQuestFlowType != int32(model.QuestFlowTypeMainFlow) || m.CurrentQuestSceneId != tc.scene || m.HeadQuestSceneId != tc.scene {
					t.Fatalf("wrong rewind destination: %+v", m)
				}
				// Compare the entire stored player except the fields a rewind changes.
				want := before
				want.MainQuest, want.Quests, want.QuestMissions, want.PortalCageStatus, want.LatestVersion = after.MainQuest, after.Quests, after.QuestMissions, after.PortalCageStatus, after.LatestVersion
				if !reflect.DeepEqual(want, after) {
					t.Fatal("rewind changed inventory or unrelated player data")
				}
				h, p, err := storyHandler(master)
				if err != nil {
					t.Fatal(err)
				}
				if got := h.SeasonRoutesFor(&after); got[2] != tc.other || got[3] != 0 {
					t.Fatalf("season routes: %v", got)
				}
				for q := range p.RouteOf {
					if p.SeasonOf(q) == 1 {
						if before.Quests[q] != after.Quests[q] {
							t.Fatalf("earlier quest %d changed", q)
						}
						continue
					}
					v := after.Quests[q]
					if v.ClearCount != 0 || v.QuestStateType == model.UserQuestStateTypeCleared || (p.SeasonOf(q) == 2 && !v.IsRewardGranted) {
						t.Fatalf("wrong clear or payment status for %d: %+v", q, v)
					}
				}
				// Exercise normal victories after reloading the rewound save. Pure
				// cutscenes complete on start. Battles still pay ordinary rewards.
				played := 0
				for _, ch := range p.Chapters[tc.other] {
					for _, q := range ch.QuestIds {
						now := int64(2000 + 2*played)
						h.HandleQuestStart(&after, q, false, true, 1, now)
						if after.Quests[q].QuestStateType == model.UserQuestStateTypeActive {
							reward := h.HandleQuestFinish(&after, q, false, false, now+1)
							if len(reward.FirstClearRewards)+len(reward.MissionClearRewards)+len(reward.MissionClearCompleteRewards) != 0 {
								t.Fatalf("quest %d paid a first clear or mission reward: %+v", q, reward)
							}
						}
						if after.Quests[q].ClearCount != 1 || after.Gem != before.Gem || len(after.Weapons) != len(before.Weapons) {
							t.Fatalf("quest %d failed to progress or paid again", q)
						}
						played++
					}
				}
				if played != 62 {
					t.Fatalf("played %d quests", played)
				}
				// Exercise a forward jump over every reset quest from the on-disk
				// prologue, including the finale, then switch back a second time.
				n, again := storyRun(t, request(502, tc.other, ""))
				back := rewindSave(t, path)
				if n != 64 || again["gems"] != float64(0) || len(again["grants"].([]any)) != 0 || before.Gem != back.Gem || !reflect.DeepEqual(before.Weapons, back.Weapons) || !reflect.DeepEqual(before.ImportantItems, back.ImportantItems) || !reflect.DeepEqual(before.Costumes, back.Costumes) || h.SeasonRoutesFor(&back)[2] != tc.other {
					t.Fatalf("second traversal paid again or reported the wrong route: %+v", again)
				}
				_, mid := storyRun(t, request(tc.original, tc.played, rewind))
				repeated := rewindSave(t, path)
				if mid["carried_count"] != float64(1) || repeated.Quests[tc.original-4].ClearCount != 1 || repeated.Quests[tc.original].ClearCount != 0 || repeated.Gem != before.Gem {
					t.Fatalf("mid-route rewind: %v", mid)
				}
			})
		}
	}
}
