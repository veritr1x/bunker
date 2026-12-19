package masterdata

import (
	"os"
	"testing"

	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/utils"
)

// The general pool from the game data: the regular series and the Dissenting
// ★3s, growing with the catalog dates; no crossover, limited or event
// costume, and no character's weapon on its own.
func TestGeneralPoolHoldsTheRegularSeries(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	oldLineups := onlyLineups
	onlyLineups = map[int32]bool{}
	t.Cleanup(func() { onlyLineups = oldLineups })
	entries, _, err := LoadGachaCatalog()
	if err != nil {
		t.Fatal(err)
	}
	pool, err := LoadGachaPool()
	if err != nil {
		t.Fatal(err)
	}
	shop, err := LoadShopCatalog()
	if err != nil {
		t.Fatal(err)
	}
	pool.BuildShopFeatured(shop)
	pool.PruneUnpairedCostumes()
	pool.BuildFeaturedFromTerms(entries)
	pool.ApplyRuleFeatured()
	pool.BuildBannerPools(entries)

	costumes, _ := utils.ReadTable[EntityMCostume]("m_costume")
	emblem := map[int32]int32{}
	for _, c := range costumes {
		emblem[c.CostumeId] = c.CostumeEmblemAssetId
	}
	four := pool.StandardCostumesByRarity[model.RaritySSRare]
	if len(four) < 70 {
		t.Fatalf("%d ★4 characters in the general pool, want the regular series' 78", len(four))
	}
	for _, c := range four {
		if !generalEmblems[emblem[c.PossessionId]] {
			t.Errorf("★4 %d of series %d is in the general pool", c.PossessionId, emblem[c.PossessionId])
		}
	}
	for _, id := range []int32{35000, 31000, 34000, 34001, 35002} { // 2B, A2, 9S; Mechanical Girl and Exile
		for _, c := range four {
			if c.PossessionId == id {
				t.Errorf("%d is in the general pool", id)
			}
		}
	}
	three := pool.StandardCostumesByRarity[model.RaritySRare]
	if len(three) != 11 {
		t.Errorf("%d ★3 characters, want the 11 Dissenting ones", len(three))
	}
	for _, c := range three {
		if automataCharacters[c.CharacterId] || pool.eventCostumes[c.PossessionId] {
			t.Errorf("★3 %d is a crossover or event costume", c.PossessionId)
		}
	}

	weapons := map[int32]bool{}
	for _, items := range pool.StandardWeaponsByRarity {
		for _, w := range items {
			weapons[w.PossessionId] = true
		}
	}
	for _, id := range append([]int32{310001, 350041}, regularWeaponsFromGlobal...) { // Bloodied Broadknife, Cruel Arrogance
		if !weapons[id] {
			t.Errorf("weapon %d is not in the general pool", id)
		}
	}

	for id, bp := range pool.BannerPools {
		for _, items := range bp.WeaponsByRarity {
			for _, w := range items {
				if pool.IsCharacterWeapon(w.PossessionId) {
					t.Fatalf("gacha %d draws character weapon %d on its own", id, w.PossessionId)
				}
			}
		}
		for _, items := range bp.CostumesByRarity {
			for _, c := range items {
				if pool.eventCostumes[c.PossessionId] {
					t.Fatalf("gacha %d draws event costume %d", id, c.PossessionId)
				}
			}
		}
	}

	// The pool grows: launch day holds the launch's regular characters only.
	var launch int64 = 1<<63 - 1
	for _, c := range four {
		if c.Since > 0 && c.Since < launch {
			launch = c.Since
		}
	}
	bp := &BannerPool{CostumesByRarity: pool.StandardCostumesByRarity, WeaponsByRarity: pool.StandardWeaponsByRarity}
	early, all := len(bp.AsOf(launch-1).CostumesByRarity[model.RaritySSRare]), len(bp.AsOf(1<<62).CostumesByRarity[model.RaritySSRare])
	if early == 0 || early >= all || all != len(four) {
		t.Errorf("★4 characters before the first new one: %d, at the end: %d of %d", early, all, len(four))
	}

	// Global's anniversary free summon features nothing (notice 643).
	if bp := pool.BannerPools[199]; bp != nil && len(bp.Featured) != 0 {
		t.Errorf("summon 199 features %d items", len(bp.Featured))
	}
}
