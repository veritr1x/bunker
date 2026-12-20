package questflow

import (
	"testing"

	"lunar-tear/server/internal/campaign"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// Parts ids are group*100 + rarity/10*10 + rank: group 1-3 of one series.
func partsDropHandler() *QuestHandler {
	parts := &masterdata.PartsCatalog{PartsById: map[int32]masterdata.EntityMParts{}, PartsSeriesByGroupId: map[int32]int32{1: 7, 2: 7, 3: 7}}
	for group := int32(1); group <= 3; group++ {
		for rarity := int32(30); rarity <= 40; rarity += 10 {
			for rank := int32(1); rank <= 5; rank++ {
				id := group*100 + rarity + rank
				parts.PartsById[id] = masterdata.EntityMParts{PartsId: id, RarityType: rarity, PartsGroupId: group, PartsInitialLotteryId: rank}
			}
		}
	}
	parts.IndexVariants()
	run := []int32{144, 244, 344} // SS-rare, rank 4
	cat := &masterdata.QuestCatalog{
		PickupRewardIdsByGroupId: map[int32][]int32{1: {11}},
		BattleDropRewardById: map[int32]masterdata.EntityMBattleDropReward{
			11: {BattleDropRewardId: 11, PossessionType: int32(model.PossessionTypeParts), PossessionId: 144, Count: 1},
		},
		PartsRunByDropRewardId:     map[int32][]int32{11: run, 12: run, 13: run},
		DungeonFloorByQuestId:      map[int32]int32{1: 3, 8: 8, 9: 9, 10: 10, 11: 11},
		DropInitialLotteryByRarity: map[int32][]masterdata.PartsLotteryWeight{40: {{InitialLotteryId: 4, Weight: 1}, {InitialLotteryId: 5, Weight: 1}}},
		PartsCatalog:               parts,
	}
	return &QuestHandler{QuestCatalog: cat}
}

func questWithPickups(id int32) masterdata.EntityMQuest {
	return masterdata.EntityMQuest{QuestId: id, QuestPickupRewardGroupId: 1}
}

// A drop row's memoir keeps the row's rank and is a piece of its run.
func TestPartsDropKeepsTheRowsRank(t *testing.T) {
	h := partsDropHandler()
	drops := h.rollPartsDrops(questWithPickups(1), campaign.QuestTarget{}, []RewardGrant{
		{PossessionType: model.PossessionTypeParts, PossessionId: 144, Count: 60},
	}, nil)
	if len(drops) != 60 {
		t.Fatalf("%d grants, want one per memoir (60)", len(drops))
	}
	seen := map[int32]bool{}
	for _, d := range drops {
		p := h.PartsById[d.PossessionId]
		if d.Count != 1 || p.PartsInitialLotteryId != 4 || p.RarityType != 40 || h.PartsSeriesByGroupId[p.PartsGroupId] != 7 {
			t.Fatalf("dropped %+v (%+v), want a rank-4 SS-rare piece of series 7", d, p)
		}
		seen[d.PossessionId] = true
	}
	if len(seen) != 3 {
		t.Fatalf("60 drops picked %v of the run's 3 pieces", seen)
	}
}

// On a memories dungeon's floors 8-10 an SS-rare drop can come down to its
// S-rare row, same piece and rank; on no other floor.
func TestPartsDropFloorDowngrade(t *testing.T) {
	saved := partsRandIntn
	t.Cleanup(func() { partsRandIntn = saved })
	partsRandIntn = func(n int) int { return n - 1 } // last piece; never keeps the SS-rare roll
	h := partsDropHandler()
	for quest, want := range map[int32]int32{1: 344, 8: 334, 9: 334, 10: 334, 11: 344, 99: 344} {
		drops := h.rollPartsDrops(questWithPickups(quest), campaign.QuestTarget{}, []RewardGrant{
			{PossessionType: model.PossessionTypeParts, PossessionId: 144, Count: 1},
		}, nil)
		if len(drops) != 1 || drops[0].PossessionId != want {
			t.Errorf("floor %d: dropped %+v, want parts %d", h.DungeonFloorByQuestId[quest], drops, want)
		}
	}
	partsRandIntn = func(int) int { return 0 } // within the measured SS-rare share
	if drops := h.rollPartsDrops(questWithPickups(9), campaign.QuestTarget{}, []RewardGrant{
		{PossessionType: model.PossessionTypeParts, PossessionId: 144, Count: 1},
	}, nil); drops[0].PossessionId != 144 {
		t.Errorf("floor 9 lucky roll dropped %d, want SS-rare 144", drops[0].PossessionId)
	}
}

// Bunker's own memoir drops draw a rank as the drop rows of their rarity
// carry them; other memoirs (a campaign's bonus) stay the row they name.
func TestUnlistedPartsDropRank(t *testing.T) {
	h := partsDropHandler()
	drops := h.rollPartsDrops(masterdata.EntityMQuest{QuestId: 1}, campaign.QuestTarget{}, []RewardGrant{
		{PossessionType: model.PossessionTypeParts, PossessionId: 241, Count: 40},
		{PossessionType: model.PossessionTypeParts, PossessionId: 341, Count: 2},
		{PossessionType: model.PossessionTypeMaterial, PossessionId: 241, Count: 5},
	}, map[int32]bool{241: true})
	ranks := map[int32]int{}
	for _, d := range drops {
		switch {
		case d.PossessionType == model.PossessionTypeMaterial:
			if d.Count != 5 || d.PossessionId != 241 {
				t.Fatalf("material changed: %+v", d)
			}
		case d.PossessionId == 341:
			if d.Count != 2 {
				t.Fatalf("bonus memoir changed: %+v", d)
			}
		default:
			p := h.PartsById[d.PossessionId]
			if p.PartsGroupId != 2 || p.RarityType != 40 {
				t.Fatalf("unlisted drop became %+v", p)
			}
			ranks[p.PartsInitialLotteryId]++
		}
	}
	if len(ranks) != 2 || ranks[4]+ranks[5] != 40 {
		t.Fatalf("unlisted ranks %v, want ranks 4 and 5 over 40 drops", ranks)
	}
}
