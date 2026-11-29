package store

import (
	"slices"
	"testing"
)

func TestRerunMissionsUseOnlyRegisteredFamilyMembers(t *testing.T) {
	const first, second, copyOffset = 381, 382, 1_000_000_000
	const unlisted = first + copyOffset + 10_000_000
	SetQuestCopies([]int32{first + copyOffset, second + copyOffset})
	t.Cleanup(func() { SetQuestCopies(nil) })

	// The caller owns the returned list of quests.
	members := QuestFamily(first)
	members[0] = second
	if !slices.Equal(QuestFamily(first+copyOffset), []int32{first, first + copyOffset}) {
		t.Fatal("a caller changed the catalog's quest family")
	}
	u := UserState{
		Quests: map[int32]UserQuestState{
			first:  {QuestId: first, ClearCount: 1},
			second: {QuestId: second, ClearCount: 1},
		},
		QuestMissions: map[QuestMissionKey]UserQuestMissionState{},
	}
	for quest, progress := range map[int32]int32{first: 2, first + copyOffset: 3, unlisted: 9, second: 4} {
		key := QuestMissionKey{QuestId: quest, QuestMissionId: 7}
		u.QuestMissions[key] = UserQuestMissionState{QuestId: quest, QuestMissionId: 7, ProgressValue: progress}
	}
	for range 2 {
		LinkQuests(&u)
		if len(u.QuestMissions) != 5 {
			t.Fatalf("got %d mission rows", len(u.QuestMissions))
		}
		for quest, want := range map[int32]int32{first: 3, first + copyOffset: 3, unlisted: 9, second: 4, second + copyOffset: 4} {
			key := QuestMissionKey{QuestId: quest, QuestMissionId: 7}
			if got := u.QuestMissions[key]; got.QuestId != quest || got.ProgressValue != want {
				t.Fatalf("quest %d mission = %+v, want progress %d", quest, got, want)
			}
		}
	}
}
