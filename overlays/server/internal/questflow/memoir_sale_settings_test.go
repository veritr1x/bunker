package questflow

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestBoostedMemoirReceiptsMatchInventoryAndGold(t *testing.T) {
	// Lottery id 3 rolls 1 to 4 sub-statuses: ranks 2 to 5.
	g := &store.PossessionGranter{
		PartsById: map[int32]store.PartsRef{
			11: {PartsGroupId: 1, RarityType: 20, PartsInitialLotteryId: 3, PartsStatusMainLotteryGroupId: 21, PartsStatusSubLotteryGroupId: 2},
		},
		GoldConsumableItemId:     1,
		PartsSellPriceL1ByRarity: map[int32]int32{20: 100},
	}
	h := &QuestHandler{Granter: g}
	u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	material := RewardGrant{PossessionType: model.PossessionTypeMaterial, PossessionId: 19, Count: 3}
	drops := []RewardGrant{
		{PossessionType: model.PossessionTypeParts, PossessionId: 11, Count: 20},
		material,
		{PossessionType: model.PossessionTypePartsEnhanced, PossessionId: 11, Count: 0},
	}
	gold := u.ConsumableItems[1]
	initialMaterial := u.Materials[19]
	receipts := h.grantDropRewards(u, drops, map[int32]bool{20: true}, map[int32]bool{2: true, 4: true}, 1)
	var kept, sold, parts, enhanced, materialRows int32
	for _, r := range receipts {
		switch r.PossessionType {
		case model.PossessionTypeParts:
			if materialRows != 0 {
				t.Fatal("first drop moved after material")
			}
			parts += r.Count
		case model.PossessionTypeMaterial:
			if r != material {
				t.Fatalf("changed material receipt: %+v", r)
			}
			materialRows++
			continue
		case model.PossessionTypePartsEnhanced:
			if materialRows != 1 {
				t.Fatal("last drop moved before material")
			}
			enhanced += r.Count
		default:
			t.Fatalf("unexpected receipt %+v", r)
		}
		if r.PossessionId != 11 {
			t.Fatalf("receipt names parts %d, want the dropped 11", r.PossessionId)
		}
		if r.IsAutoSale {
			sold += r.Count
		} else {
			kept += r.Count
		}
	}
	if parts != 20 || enhanced != 1 || materialRows != 1 || u.Materials[19]-initialMaterial != 3 {
		t.Fatalf("incorrect drop counts, got %+v", receipts)
	}
	if int(kept) != len(u.Parts) || sold*100 != u.ConsumableItems[1]-gold {
		t.Fatalf("receipts say kept %d, sold %d; inventory has %d and gold delta is %d", kept, sold, len(u.Parts), u.ConsumableItems[1]-gold)
	}
	for uuid := range u.Parts {
		n := 0
		for k := range u.PartsStatusSubs {
			if k.UserPartsUuid == uuid {
				n++
			}
		}
		if n+1 == 2 || n+1 == 4 {
			t.Fatalf("kept a rank-%d memoir chosen for sale", n+1)
		}
	}
}

func TestMemoirSaleMenuDrops(t *testing.T) {
	// The quest confirmation screen sends rarity codes and zero-based Sub No. choices.
	settings := func(rarity, sub string) map[int32]store.AutoSaleSettingState {
		return map[int32]store.AutoSaleSettingState{
			1: {PossessionAutoSaleItemType: 1, PossessionAutoSaleItemValue: rarity},
			2: {PossessionAutoSaleItemType: 2, PossessionAutoSaleItemValue: sub},
		}
	}
	for _, tc := range []struct {
		name    string
		choices map[int32]store.AutoSaleSettingState
		sold    []int32
	}{
		// Lottery id 1 rolls one sub-status (rank 2), 5 rolls four (rank 5).
		{"off", nil, nil},
		{"one", settings("10", "0"), nil},
		{"two", settings("10", "1"), []int32{101}},
		{"two and five", settings("20,40", "1,4"), []int32{201, 205, 401, 405}},
		{"five", settings("40", "4"), []int32{405}},
		{"all", settings("10,20,30,40", "0,1,2,3,4"), []int32{101, 105, 201, 205, 301, 305, 401, 405}},
		{"no rarity", settings("", "0,1,2,3,4"), nil},
		{"no sub number", settings("10,20,30,40", ""), nil},
		{"out of range", settings("10", "-1,5,11,2147483648,2x"), nil},
		{"unrecognized setting", map[int32]store.AutoSaleSettingState{
			1: {PossessionAutoSaleItemValue: "20"},
			9: {PossessionAutoSaleItemValue: "1,3"},
		}, nil},
	} {
		t.Run(tc.name, func(t *testing.T) {
			g := &store.PossessionGranter{
				PartsById:                map[int32]store.PartsRef{},
				GoldConsumableItemId:     1,
				PartsSellPriceL1ByRarity: map[int32]int32{10: 50, 20: 100, 30: 150, 40: 200},
			}
			h := &QuestHandler{Granter: g}
			user := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
			var drops []RewardGrant
			for rarity := int32(10); rarity <= 40; rarity += 10 {
				for _, lottery := range []int32{1, 5} {
					id := rarity*10 + lottery
					g.PartsById[id] = store.PartsRef{RarityType: rarity, PartsInitialLotteryId: lottery, PartsStatusMainLotteryGroupId: rarity + 1, PartsStatusSubLotteryGroupId: rarity / 10}
					drops = append(drops, RewardGrant{PossessionType: model.PossessionTypeParts, PossessionId: id, Count: 1})
				}
			}
			raritySet, rankSet := parseAutoSaleRules(tc.choices)
			goldBefore := user.ConsumableItems[1]
			drops = h.grantDropRewards(user, drops, raritySet, rankSet, 1)
			expectedSales := map[int32]bool{}
			var gold int32
			for _, id := range tc.sold {
				expectedSales[id] = true
				gold += g.PartsSellPriceL1ByRarity[g.PartsById[id].RarityType]
			}
			kept := map[int32]int{}
			for _, part := range user.Parts {
				kept[part.PartsId]++
			}
			for _, d := range drops {
				id := d.PossessionId
				if expectedSales[id] {
					if !d.IsAutoSale || kept[id] != 0 {
						t.Errorf("memoir %d: sold=%t, in inventory=%d; want sold", id, d.IsAutoSale, kept[id])
					}
				} else if d.IsAutoSale || kept[id] != 1 {
					t.Errorf("memoir %d: sold=%t, in inventory=%d; want one kept", id, d.IsAutoSale, kept[id])
				}
			}
			if got := user.ConsumableItems[1] - goldBefore; got != gold {
				t.Errorf("gold delta %d, want %d", got, gold)
			}
		})
	}
}
