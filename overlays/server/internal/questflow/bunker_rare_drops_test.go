package questflow

import (
	"testing"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/model"
)

func TestZenithsBrillianceIsRolled(t *testing.T) {
	m := model.PossessionTypeMaterial
	shown := []RewardGrant{{PossessionType: m, PossessionId: 322002, Count: 1}, {PossessionType: m, PossessionId: 100001, Count: 3}}
	miss := func(n int64) int64 { return n - 1 }
	hit := func(int64) int64 { return 0 }
	dark := campaign.QuestTarget{QuestType: campaign.QuestTypeEventQuest, EventQuestType: eventQuestTypeEndContents}
	if got := rollRareDrops(shown, dark, nil, miss); len(got) != 1 || got[0].PossessionId != 100001 {
		t.Fatalf("missed roll: %+v", got)
	}
	if got := rollRareDrops(shown, dark, nil, hit); len(got) != 2 {
		t.Fatalf("hit roll: %+v", got)
	}
	// About 1 in 333 runs, as the live game.
	n, hits := int64(0), 0
	for range 333 {
		if len(rollRareDrops(shown[:1], dark, nil, func(k int64) int64 { r := n % k; n++; return r })) == 1 {
			hits++
		}
	}
	if hits != 1 {
		t.Fatalf("%d hits in 333 runs", hits)
	}
	// A drop rate bonus raises it.
	if got := rollRareDrops(shown[:1], dark, func(model.PossessionType, int32) int64 { return 1000 }, func(int64) int64 { return 1500 }); len(got) != 1 {
		t.Fatal("+100% bonus: roll 1500 of 333000 should hit")
	}
	if len(shown) != 2 {
		t.Fatal("shown drops changed")
	}
	// Only Dark Memory quests roll it; another quest pays what it shows.
	for _, other := range []campaign.QuestTarget{
		{QuestType: campaign.QuestTypeEventQuest, EventQuestType: 9},
		{QuestType: campaign.QuestTypeMainQuest},
	} {
		if got := rollRareDrops(shown, other, nil, miss); len(got) != 2 {
			t.Fatalf("%+v: %+v", other, got)
		}
	}
}
