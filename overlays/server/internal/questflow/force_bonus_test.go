package questflow

import (
	"slices"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func forceBonusQuest(power int32) (*QuestHandler, *store.UserState) {
	// The test party includes character 1001 but misses the damage and skill goals.
	h := testHandler(mission(1, 4, 1001), mission(2, 2, 1000), mission(3, 8, 1), mission(4, 9999, 0))
	h.QuestById[testQuest] = masterdata.EntityMQuest{
		QuestId: testQuest, IsCountedAsQuest: true, IsBigWinTarget: true, RecommendedDeckPower: 50000,
	}
	h.SceneIdsByQuestId = map[int32][]int32{testQuest: {101}}
	h.Config.QuestMissionBigWinBonusPower = 30000
	u := testUser()
	key := store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}
	deck := u.Decks[key]
	deck.Power = power
	u.Decks[key] = deck
	return h, u
}

func TestForceBonusThreshold(t *testing.T) {
	for _, tc := range []struct {
		name         string
		power, bonus int32
		eligible     bool
		want         bool
	}{
		{"one short", 79999, 30000, true, false},
		{"exact", 80000, 30000, true, true},
		{"above", 80001, 30000, true, true},
		{"excluded quest", 250000, 30000, false, false},
		{"configured margin", 80000, 30001, true, false},
		{"missing config key", 80000, 0, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			h, u := forceBonusQuest(tc.power)
			q := h.QuestById[testQuest]
			q.IsBigWinTarget = tc.eligible
			h.QuestById[testQuest] = q
			h.Config.QuestMissionBigWinBonusPower = tc.bonus
			h.HandleQuestStart(u, testQuest, false, true, 1, 1000)
			RecordFinishWave(u, &pb.BattleDetail{MaxDamage: 500})
			out := h.HandleQuestFinish(u, testQuest, false, false, 2000)
			var bonusIDs []int32
			if tc.want {
				bonusIDs = []int32{2, 3, 4}
			}
			if out.IsBigWin != tc.want || !slices.Equal(out.BigWinClearedQuestMissionIds, bonusIDs) {
				t.Fatalf("bonus = %v, bonus IDs = %v, want %v, %v", out.IsBigWin, out.BigWinClearedQuestMissionIds, tc.want, bonusIDs)
			}
			for id := int32(1); id <= 4; id++ {
				key := store.QuestMissionKey{QuestId: testQuest, QuestMissionId: id}
				if u.QuestMissions[key].IsClear != (id == 1 || tc.want) {
					t.Errorf("unexpected clear state for mission %d", id)
				}
			}
		})
	}
}

func TestForceBonusUsesBattleDeckAndPaysOnce(t *testing.T) {
	h, u := forceBonusQuest(80000)
	weak := store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 2}
	deck := u.Decks[store.DeckKey{DeckType: model.DeckTypeQuest, UserDeckNumber: 1}]
	deck.UserDeckNumber, deck.Power = 2, 79000
	u.Decks[weak] = deck
	win := func(number int64) FinishOutcome {
		h.HandleEventQuestStart(u, 10, testQuest, false, 1, 1000)
		RecordStartWave(u, []*pb.UserPartyInitialInfo{{DeckType: int32(model.DeckTypeQuest), UserDeckNumber: number}})
		RecordFinishWave(u, &pb.BattleDetail{})
		return h.HandleEventQuestFinish(u, 10, testQuest, false, false, 2000)
	}
	if out := win(2); out.IsBigWin || !slices.Equal(out.clearedMissionIds, []int32{1}) {
		t.Fatalf("the selected deck overrode the weaker battle party: %+v", out)
	}
	out := win(1)
	if !slices.Equal(out.BigWinClearedQuestMissionIds, []int32{2, 3, 4}) ||
		len(out.MissionClearRewards) != 2 || len(out.MissionClearCompleteRewards) != 1 {
		t.Fatalf("remaining mission rewards: %+v", out)
	}
	out = win(1)
	if len(out.BigWinClearedQuestMissionIds)+len(out.MissionClearRewards)+len(out.MissionClearCompleteRewards) != 0 {
		t.Fatalf("repeat win paid missions again: %+v", out)
	}
	for id := int32(1); id <= 4; id++ {
		if got := u.ConsumableItems[id]; got != 1 {
			t.Errorf("mission %d paid %d times, want once", id, got)
		}
	}
}

func TestForceBonusUsesFixedPartyPower(t *testing.T) {
	h, u := forceBonusQuest(250000)
	h.RentalQuestIds = map[int32]bool{testQuest: true}
	h.RentalDeckPowerByQuestId = map[int32]int32{testQuest: 50000}
	h.HandleQuestStart(u, testQuest, false, true, 1, 1000)
	out := h.HandleQuestFinish(u, testQuest, false, false, 2000)
	if out.IsBigWin || len(out.MissionClearCompleteRewards) != 0 {
		t.Fatal("the player's saved party gave a fixed party Force Bonus")
	}
}

func TestForceBonusRequiresVictory(t *testing.T) {
	h, u := forceBonusQuest(80000)
	for _, retired := range []bool{true, false} {
		h.HandleExtraQuestStart(u, testQuest, 1, 1000)
		out := h.HandleExtraQuestFinish(u, testQuest, retired, !retired, 2000)
		if out.IsBigWin || len(out.clearedMissionIds) != 0 {
			t.Fatalf("failed quest cleared missions: %+v", out)
		}
	}
	h.HandleExtraQuestStart(u, testQuest, 1, 3000)
	out := h.HandleExtraQuestFinish(u, testQuest, false, false, 4000)
	if !out.IsBigWin || len(out.clearedMissionIds) != 4 {
		t.Fatalf("extra quest win: %+v", out)
	}
}
