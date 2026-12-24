package questflow

import (
	"reflect"
	"slices"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestFitResultWindow(t *testing.T) {
	gems := func(n int32) RewardGrant {
		return RewardGrant{PossessionType: model.PossessionTypeFreeGem, Count: n}
	}
	item := func(kind model.PossessionType, id, n int32) RewardGrant {
		return RewardGrant{PossessionType: kind, PossessionId: id, Count: n}
	}
	material := func(id, n int32) RewardGrant { return item(model.PossessionTypeMaterial, id, n) }
	materials := map[int32]masterdata.EntityMMaterial{}
	for rarity, ids := range map[int32][]int32{
		10: {100001, 200001, 300001, 300002, 300003, 300004, 300005, 300006, 300007, 401001},
		20: {100002, 200002, 401002},
		30: {100003, 200003, 100004, 200004},
	} {
		for _, id := range ids {
			materials[id] = masterdata.EntityMMaterial{MaterialId: id, RarityType: rarity}
		}
	}
	ticket := item(model.PossessionTypeConsumableItem, 1015, 1)
	six := []RewardGrant{ticket, material(300001, 3), material(200001, 4), material(100002, 2), material(401001, 2), material(401002, 1)}
	missions := []RewardGrant{gems(20), gems(20), gems(20)}
	complete := []RewardGrant{gems(20)}
	costume, weapon := item(model.PossessionTypeCostumeEnhanced, 10111, 1), item(model.PossessionTypeWeapon, 101111, 1)
	story := []RewardGrant{
		item(model.PossessionTypeImportantItem, 210016, 1), item(model.PossessionTypeImportantItem, 210017, 1),
		item(model.PossessionTypeImportantItem, 210018, 1), item(model.PossessionTypeImportantItem, 100041, 1),
	}
	memoir := item(model.PossessionTypeParts, 461, 1)
	join := func(lists ...[]RewardGrant) []RewardGrant { return slices.Concat(lists...) }

	for _, tc := range []struct {
		name  string
		from  FinishOutcome
		icons int
		want  FinishOutcome
	}{
		{
			"twelve stay as they are",
			FinishOutcome{FirstClearRewards: []RewardGrant{gems(100), costume}, MissionClearRewards: missions, MissionClearCompleteRewards: complete, DropRewards: six}, 12,
			FinishOutcome{FirstClearRewards: []RewardGrant{gems(100), costume}, MissionClearRewards: missions, MissionClearCompleteRewards: complete, DropRewards: six},
		},
		{
			// As reported: gems, a costume and a weapon, three missions, the bonus and six drops.
			"thirteen: the missions share an icon",
			FinishOutcome{FirstClearRewards: []RewardGrant{gems(100), costume, weapon}, MissionClearRewards: missions, MissionClearCompleteRewards: complete, DropRewards: six}, 13,
			FinishOutcome{FirstClearRewards: []RewardGrant{gems(100), costume, weapon}, MissionClearRewards: []RewardGrant{gems(60)}, MissionClearCompleteRewards: complete, DropRewards: six},
		},
		{
			// A new player's campaign adds two materials.
			"fifteen: the bonus joins the missions",
			FinishOutcome{FirstClearRewards: []RewardGrant{gems(100), costume, weapon}, MissionClearRewards: missions, MissionClearCompleteRewards: complete, DropRewards: join(six, []RewardGrant{material(100004, 10), material(200004, 10)})}, 15,
			FinishOutcome{FirstClearRewards: []RewardGrant{gems(100), costume, weapon}, MissionClearRewards: []RewardGrant{gems(80)}, DropRewards: join(six, []RewardGrant{material(100004, 10), material(200004, 10)})},
		},
		{
			// Quest 528.
			"sixteen: all gems share an icon",
			FinishOutcome{FirstClearRewards: join([]RewardGrant{gems(100)}, story), MissionClearRewards: missions, MissionClearCompleteRewards: complete, DropRewards: join(six, []RewardGrant{material(100003, 1)})}, 16,
			FinishOutcome{FirstClearRewards: join([]RewardGrant{gems(180)}, story), DropRewards: join(six, []RewardGrant{material(100003, 1)})},
		},
		{
			// Quest 81: what is left out is common, and the last of it.
			"too many different drops",
			FinishOutcome{
				FirstClearRewards: []RewardGrant{gems(100), item(model.PossessionTypeImportantItem, 100008, 1)}, MissionClearRewards: missions, MissionClearCompleteRewards: complete,
				DropRewards: join(six, []RewardGrant{material(300002, 1), material(300003, 2), material(300004, 1), material(300005, 1), material(300006, 2), material(100004, 10), material(401001, 1)}),
			}, 18,
			FinishOutcome{
				FirstClearRewards: []RewardGrant{gems(180), item(model.PossessionTypeImportantItem, 100008, 1)},
				DropRewards:       join(six, []RewardGrant{material(300002, 1), material(300003, 2), material(300004, 1), material(100004, 10), material(401001, 1)}),
			},
		},
		{
			// The game shows drops of one item as one icon, but each memoir on its own.
			"drops of the same item",
			FinishOutcome{ReplayFlowFirstClearRewards: []RewardGrant{gems(50)}, DropRewards: join(six, six, []RewardGrant{memoir, memoir, memoir, memoir, memoir})}, 12,
			FinishOutcome{ReplayFlowFirstClearRewards: []RewardGrant{gems(50)}, DropRewards: join(six, six, []RewardGrant{memoir, memoir, memoir, memoir, memoir})},
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := windowIcons(tc.from); got != tc.icons {
				t.Fatalf("%d icons, want %d", got, tc.icons)
			}
			given := FinishOutcome{
				DropRewards: slices.Clone(tc.from.DropRewards), FirstClearRewards: slices.Clone(tc.from.FirstClearRewards), ReplayFlowFirstClearRewards: slices.Clone(tc.from.ReplayFlowFirstClearRewards),
				MissionClearRewards: slices.Clone(tc.from.MissionClearRewards), MissionClearCompleteRewards: slices.Clone(tc.from.MissionClearCompleteRewards),
			}
			got := FitResultWindow(tc.from, materials)
			if !reflect.DeepEqual(got, tc.want) {
				t.Errorf("window shows\n%+v, want\n%+v", got, tc.want)
			}
			if n := windowIcons(got); n > resultWindowIcons {
				t.Errorf("still %d icons", n)
			}
			// A story replay keeps the lists for a second look (QuestReplayResult).
			if !reflect.DeepEqual(tc.from, given) {
				t.Errorf("the win's own lists changed to %+v", tc.from)
			}
		})
	}
}

// The game opens the small window for a quest with a half result, on its first
// clear and in a story replay. Any other win gets the screen that scrolls.
func TestOpensResultWindow(t *testing.T) {
	const scarecrow, barrier int32 = 31, 34
	h := testHandler()
	h.SceneIdsByQuestId = map[int32][]int32{scarecrow: {1, 2}, barrier: {3, 4}}
	h.SceneById = map[int32]masterdata.EntityMQuestScene{
		1: {QuestSceneId: 1, QuestResultType: int32(model.QuestResultTypeNone)}, 2: {QuestSceneId: 2, QuestResultType: int32(model.QuestResultTypeHalfResult)},
		3: {QuestSceneId: 3, QuestResultType: int32(model.QuestResultTypeNone)}, 4: {QuestSceneId: 4, QuestResultType: int32(model.QuestResultTypeFullResult)},
	}
	for _, tc := range []struct {
		name   string
		quest  int32
		clears int32
		replay bool
		want   bool
	}{
		{"first clear after a scarecrow", scarecrow, 1, false, true},
		{"cleared before", scarecrow, 2, false, false},
		{"story replay", scarecrow, 5, true, true},
		{"first clear at a barrier", barrier, 1, false, false},
		{"story replay at a barrier", barrier, 5, true, false},
	} {
		u := testUser()
		u.Quests[tc.quest] = store.UserQuestState{QuestId: tc.quest, ClearCount: tc.clears}
		if got := h.OpensResultWindow(u, tc.quest, tc.replay); got != tc.want {
			t.Errorf("%s: %v, want %v", tc.name, got, tc.want)
		}
	}
}
