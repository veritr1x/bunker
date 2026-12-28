package masterdata

import (
	"os"
	"slices"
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
	if len(four) != 54 {
		t.Fatalf("%d ★4 characters in the general pool, want the regular series' 54", len(four))
	}
	for _, c := range four {
		if !generalEmblems[emblem[c.PossessionId]] {
			t.Errorf("★4 %d of series %d is in the general pool", c.PossessionId, emblem[c.PossessionId])
		}
	}
	// 2B, A2, 9S; Mechanical Girl and Exile; Abyssal Gunman and Songstress, Divine Assassin and Girl
	for _, id := range []int32{35000, 31000, 34000, 34001, 35002, 32015, 32036, 32026, 33033} {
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
	early, all := len(bp.AsOf(launch - 1).CostumesByRarity[model.RaritySSRare]), len(bp.AsOf(1 << 62).CostumesByRarity[model.RaritySSRare])
	if early == 0 || early >= all || all != len(four) {
		t.Errorf("★4 characters before the first new one: %d, at the end: %d of %d", early, all, len(four))
	}

	// Global's anniversary free summon features nothing (notice 643).
	if bp := pool.BannerPools[199]; bp != nil && len(bp.Featured) != 0 {
		t.Errorf("summon 199 features %d items", len(bp.Featured))
	}
}

// Abyssal and Divine characters are limited: the notices list them under
// "Limited-Time Characters" and keep them from the Premium Summon Tickets. An
// Abyssal summon from Abyssal Assassin's on brings the earlier Abyssal
// characters back, off its pickup; the first four, the Divine summons and
// the fixed lineups do not. A paid multi-step summon brings them back on
// Step 1 alone. The weapons their
// exchanges sold on their own stay general: "not limited-time weapons".
func TestAbyssalAndDivineStayOnTheirOwnSummons(t *testing.T) {
	master := os.Getenv("BUNKER_TEST_MASTER")
	if master == "" {
		t.Skip("BUNKER_TEST_MASTER not set")
	}
	if err := memorydb.Init(master); err != nil {
		t.Fatal(err)
	}
	entries, _, err := LoadGachaCatalog()
	if err != nil {
		t.Fatal(err)
	}
	// ApplySummonRules sets these for the whole package: put them back.
	rules, cards, open, medals, only := phaseRules, artCards, medalShopOpen, medalRows, onlyLineups
	t.Cleanup(func() { phaseRules, artCards, medalShopOpen, medalRows, onlyLineups = rules, cards, open, medals, only })
	entries = ApplySummonRules(entries)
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
	ApplyPanelPromotions(entries, pool)

	costumes, _ := utils.ReadTable[EntityMCostume]("m_costume")
	emblem := map[int32]int32{}
	for _, c := range costumes {
		emblem[c.CostumeId] = c.CostumeEmblemAssetId
	}
	stepped := 0
	// "Previously released Abyssal characters can only appear in Step 1":
	// the later steps turn every ★4 into a featured one.
	for _, e := range entries {
		if !slices.Contains([]int32{570001, 584001, 590001, 602001, 603001, 609001}, e.GachaId) {
			continue
		}
		stepped++
		if len(e.PricePhases) != 4 {
			t.Fatal("steps", e.GachaId, len(e.PricePhases))
		}
		for i, p := range e.PricePhases {
			if r := phaseRules[p.PhaseId]; r.Feat4 != (i > 0) || (r.Guar == "set10:abyssal") != (i == 0) {
				t.Fatal("step rule", e.GachaId, i+1, r.Guar, r.Feat4)
			}
			if want := map[bool]int32{true: model.RaritySRare, false: model.RaritySSRare}[i == 1 || i == 2]; p.FixedRarityMin != want || p.FixedCount != 1 || p.Price != 3000 {
				t.Fatal("step slot", e.GachaId, i+1, p.FixedRarityMin, p.FixedCount, p.Price)
			}
		}
	}
	if stepped != 6 {
		t.Fatal("paid Abyssal multi-step summons", stepped)
	}
	const four = model.RaritySSRare
	limited := func(id int32) (abyssal, divine int) {
		bp := pool.BannerPools[id]
		if bp == nil {
			t.Fatalf("summon %d has no pool", id)
		}
		for _, c := range bp.CostumesByRarity[four] {
			switch emblem[c.PossessionId] {
			case 14:
				abyssal++
			case 19:
				divine++
			}
		}
		return
	}
	for _, c := range []struct {
		name            string
		id              int32
		abyssal, divine int
	}{
		{"Premium Summons", 50, 0, 0},
		{"Abyssal Gunman, the first", 173, 1, 0},
		{"Abyssal Exile, the fourth", 403, 1, 0},
		{"Abyssal Assassin", 412, 5, 0},
		{"Paid Only: Abyssal Assassin", 413, 5, 0},
		{"Abyssal Weapon/Prisoner", 423, 7, 0},
		{"Abyssal Songstress, the last", 591, 19, 0},
		{"Divine Assassin", 496, 0, 1},
		{"Divine Girl, the last", 594, 0, 1},
		{"Paid Only: Abyssal Guaranteed", 536, 9, 0},
		{"Abyssal Festival Vol. 1", 472, 3, 0},
		{"Paid Only: Abyssal Belle Multi-Step, before the Step 1 rule", 569001, 1, 0},
		{"Paid Only: Abyssal Boor Multi-Step", 570001, 14, 0},
		{"Paid Only: Abyssal Student Multi-Step, in the game data", 590001, 16, 0},
		{"Paid Only: Abyssal Songstress Multi-Step", 609001, 19, 0},
	} {
		if a, d := limited(c.id); a != c.abyssal || d != c.divine {
			t.Errorf("%s (%d): %d Abyssal and %d Divine ★4 characters, want %d and %d", c.name, c.id, a, d, c.abyssal, c.divine)
		}
	}
	// The returning ones are not a pickup.
	if n := len(pool.BannerPools[591].Featured); n != len(pool.BannerPools[173].Featured) {
		t.Errorf("Abyssal Songstress features %d items, Abyssal Gunman %d", n, len(pool.BannerPools[173].Featured))
	}
	// Abyssal Gunman's exchange sold Courtly Duty and Courtly Conviction beside
	// Mire Blossom, which is the character's.
	general := map[int32]bool{}
	for _, items := range pool.StandardWeaponsByRarity {
		for _, w := range items {
			general[w.PossessionId] = true
		}
	}
	if len(general) != 228 {
		t.Errorf("%d general weapons, want 228", len(general))
	}
	for _, id := range pool.CostumeWeaponMap {
		if general[id] {
			t.Errorf("character weapon %d is a general weapon", id)
		}
	}
}
