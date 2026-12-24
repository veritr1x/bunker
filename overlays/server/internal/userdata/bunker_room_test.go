package userdata

import (
	"slices"
	"strings"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Reaching the end of the story brings out the lost items in Mama's Room. The
// save's own record of the room does not change, but the game must hear of it.
func TestStorysEndSendsTheRoomsPile(t *testing.T) {
	// One chapter of one quest, scenes 1 to 3.
	story := masterdata.BuildStoryPath(
		[]masterdata.EntityMMainQuestRoute{{MainQuestRouteId: 1, MainQuestSeasonId: 1, SortOrder: 1}},
		[]masterdata.EntityMMainQuestChapter{{MainQuestChapterId: 1, MainQuestRouteId: 1, SortOrder: 1, MainQuestSequenceGroupId: 1}},
		[]masterdata.EntityMMainQuestSequenceGroup{{MainQuestSequenceGroupId: 1, DifficultyType: 1, MainQuestSequenceId: 1}},
		[]masterdata.EntityMMainQuestSequence{{MainQuestSequenceId: 1, SortOrder: 1, QuestId: 1}},
		[]masterdata.EntityMQuestScene{{QuestSceneId: 1, QuestId: 1, SortOrder: 1}, {QuestSceneId: 2, QuestId: 1, SortOrder: 2}, {QuestSceneId: 3, QuestId: 1, SortOrder: 3}})
	old := masterRefsPtr.Load()
	t.Cleanup(func() { masterRefsPtr.Store(old) })
	refs := emptyMasterRefs
	refs.portalCageFruit = &masterdata.PortalCageFruit{MaxStock: 3, IntervalMinutes: 480, Story: story}
	SetMasterRefs(&refs)

	at := func(scene int32) *store.UserState {
		u := &store.UserState{UserId: 1, RegisterDatetime: 1600000000000}
		u.MainQuest.CurrentQuestSceneId, u.MainQuest.HeadQuestSceneId = scene, scene
		return u
	}
	const table = "IUserPortalCageStatus"
	sent := func(before, after *store.UserState) string {
		if tables := ChangedTables(before, after); !slices.Contains(tables, table) {
			return ""
		}
		return ComputeDelta(before, after, []string{table})[table].UpdateRecordsJson
	}
	if row := projectTable(table, *at(1)); !strings.Contains(row, `"dropItemStartDatetime":0`) {
		t.Fatalf("mid-story the map would count a pile the room does not show: %s", row)
	}
	if got := sent(at(1), at(2)); got != "" {
		t.Fatalf("sent again though the story goes on: %s", got)
	}
	// One light: the first pickup is still to come (masterdata.TestFirstRoomPickupIsOneLight).
	if got := sent(at(2), at(3)); !strings.Contains(got, `"dropItemStartDatetime":1600000000000`) || !strings.Contains(got, `"currentDropItemCount":1`) {
		t.Fatalf("the story's end did not send the pile: %q", got)
	}
}
