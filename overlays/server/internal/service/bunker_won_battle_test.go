package service

import (
	"context"
	"encoding/json"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// storyScenes is where the game starts from, as it reads it at sign-in: the
// quest in progress (0 when none) and the main story's scene.
func storyScenes(t *testing.T, h *harnessData) (playing, current, head int32) {
	t.Helper()
	tables := []string{"IUserMainQuestProgressStatus", "IUserMainQuestMainFlowStatus"}
	r, err := h.data.GetUserData(context.Background(), &pb.UserDataGetRequest{TableName: tables})
	if err != nil {
		t.Fatal(err)
	}
	var rows [2][]struct{ CurrentQuestSceneId, HeadQuestSceneId int32 }
	for i, table := range tables {
		if err := json.Unmarshal([]byte(r.UserDataJson[table]), &rows[i]); err != nil || len(rows[i]) != 1 {
			t.Fatalf("%s: %s (%v)", table, r.UserDataJson[table], err)
		}
	}
	return rows[0][0].CurrentQuestSceneId, rows[1][0].CurrentQuestSceneId, rows[1][0].HeadQuestSceneId
}

type harnessData struct {
	users  *memUsers
	quests *QuestServiceServer
	data   *DataServiceServer
	sign   *UserServiceServer
}

func wonBattleHarness(t *testing.T) *harnessData {
	h, u := harness(t)
	return &harnessData{users: u, quests: NewQuestServiceServer(u, u, h), data: NewDataServiceServer(u, u, h),
		sign: NewUserServiceServer(u, u, h, nil, nil, "", false)}
}

// The game's calls for quest 33 of the main story (fields 117 and 214, battle
// 215 with the win screen, field 277), from a player's log. The game was
// closed on the win screen, before it reported field 277, and the next start
// went into battle 215 again with no quest started.
func TestGameClosedOnAWinScreenStartsInTheNextField(t *testing.T) {
	h := wonBattleHarness(t)
	ctx := context.Background()
	if _, err := h.quests.UpdateMainFlowSceneProgress(ctx, &pb.UpdateMainFlowSceneProgressRequest{QuestSceneId: 214}); err != nil {
		t.Fatal(err)
	}
	if _, err := h.quests.StartMainQuest(ctx, &pb.StartMainQuestRequest{QuestId: 33, IsMainFlow: true, UserDeckNumber: 1}); err != nil {
		t.Fatal(err)
	}
	if _, err := h.quests.UpdateMainQuestSceneProgress(ctx, &pb.UpdateMainQuestSceneProgressRequest{QuestSceneId: 215}); err != nil {
		t.Fatal(err)
	}
	if playing, _, _ := storyScenes(t, h); playing != 215 {
		t.Fatalf("in the battle the quest in progress is on scene %d, want 215", playing)
	}
	if _, err := h.quests.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: 33, IsMainFlow: true}); err != nil {
		t.Fatal(err)
	}
	if playing, current, head := storyScenes(t, h); playing != 0 || current != 277 || head != 277 {
		t.Fatalf("after the win: quest in progress on %d, main story on %d (head %d); want 0, 277, 277", playing, current, head)
	}
	// The game then reports the field itself; nothing changes.
	if _, err := h.quests.UpdateMainFlowSceneProgress(ctx, &pb.UpdateMainFlowSceneProgressRequest{QuestSceneId: 277}); err != nil {
		t.Fatal(err)
	}
	if playing, current, head := storyScenes(t, h); playing != 0 || current != 277 || head != 277 {
		t.Fatalf("in the field: quest in progress on %d, main story on %d (head %d)", playing, current, head)
	}
}

// A save an earlier version left on the won battle is moved at sign-in,
// before the game reads it. Until then each start entered the battle, and
// neither a win nor a retire moved the story (the same calls as in the log).
func TestSignInMovesASaveOffAWonBattle(t *testing.T) {
	ctx := context.Background()
	stuck := func() *harnessData {
		h := wonBattleHarness(t)
		h.users.user.MainQuest.CurrentQuestSceneId, h.users.user.MainQuest.HeadQuestSceneId = 215, 215
		h.users.user.Quests[33] = store.UserQuestState{QuestId: 33, QuestStateType: model.UserQuestStateTypeCleared, ClearCount: 1, IsRewardGranted: true}
		return h
	}

	h := stuck()
	if _, err := h.sign.Auth(ctx, &pb.AuthUserRequest{Uuid: "test"}); err != nil {
		t.Fatal(err)
	}
	if playing, current, head := storyScenes(t, h); playing != 0 || current != 277 || head != 277 {
		t.Fatalf("after sign-in: quest in progress on %d, main story on %d (head %d); want 0, 277, 277", playing, current, head)
	}

	for _, retired := range []bool{false, true} {
		h := stuck()
		if _, err := h.quests.UpdateMainQuestSceneProgress(ctx, &pb.UpdateMainQuestSceneProgressRequest{QuestSceneId: 215}); err != nil {
			t.Fatal(err)
		}
		if _, err := h.quests.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: 33, IsRetired: retired}); err != nil {
			t.Fatal(err)
		}
		if playing, current, head := storyScenes(t, h); playing != 0 || current != 277 || head != 277 {
			t.Fatalf("after the battle (retired %t): quest in progress on %d, main story on %d (head %d); want 0, 277, 277", retired, playing, current, head)
		}
	}
}
