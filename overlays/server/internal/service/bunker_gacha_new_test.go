package service

import (
	"context"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestSummonNewAfterWeaponEvolution(t *testing.T) {
	holder := loadMaster(t)
	cat := holder.Get()
	const akeha, blade, evolvedBlade, texts = 31015, 310371, 310372, 311139
	const standalone, evolvedStandalone = 330491, 330492

	// Guarantee a single result while keeping the real weapon and costume grants.
	const banner, phase = 888888, 8888881
	cat.GachaEntries = []store.GachaCatalogEntry{{
		GachaId: banner, GachaLabelType: model.GachaLabelPremium, IsUserGachaUnlock: true,
		PricePhases: []store.GachaPricePhaseEntry{{PhaseId: phase, DrawCount: 1, FixedCount: 1, FixedRarityMin: model.RaritySSRare}},
	}}
	for _, tc := range []struct {
		name        string
		weapon      int32
		ownedWeapon int32
		ownsAkeha   bool
	}{
		{"first weapon", standalone, 0, false},
		{"unevolved copy", standalone, standalone, false},
		{"evolved copy", standalone, evolvedStandalone, false},
		{"first Fractured Akeha and Treasonous Blade", blade, 0, false},
		{"first Fractured Akeha with evolved blade", blade, evolvedBlade, false},
		{"repeat Fractured Akeha with evolved blade", blade, evolvedBlade, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			users := newMemUsers()
			u := &users.user
			if tc.ownedWeapon != 0 {
				u.Weapons["only"] = store.WeaponState{UserWeaponUuid: "only", WeaponId: tc.ownedWeapon}
			}
			if tc.ownsAkeha {
				u.Costumes["akeha"] = store.CostumeState{CostumeId: akeha}
			}
			paired := tc.weapon == blade
			cat.GachaPool.BannerPools[banner] = &masterdata.BannerPool{
				CostumesOnlyFour: paired, WeaponsOnlyFour: !paired,
				// Populate the lower tiers so a three-star costume roll cannot
				// fall back to Akeha before the four-star guarantee is applied.
				CostumesByRarity: map[int32][]masterdata.GachaPoolItem{
					model.RaritySRare:  cat.GachaPool.CostumesByRarity[model.RaritySRare],
					model.RaritySSRare: {cat.GachaPool.CostumeById[akeha]},
				},
				WeaponsByRarity: map[int32][]masterdata.GachaPoolItem{
					model.RarityRare:   cat.GachaPool.WeaponsByRarity[model.RarityRare],
					model.RaritySRare:  cat.GachaPool.WeaponsByRarity[model.RaritySRare],
					model.RaritySSRare: {cat.GachaPool.WeaponById[standalone]},
				},
			}
			before := len(u.Weapons)
			res, err := NewGachaServiceServer(users, users, holder).Draw(context.Background(),
				&pb.DrawRequest{GachaId: banner, GachaPricePhaseId: phase, ExecCount: 1})
			if err != nil || len(res.GetGachaResult()) != 1 {
				t.Fatalf("draw: %v, %v", res, err)
			}
			result := res.GachaResult[0]
			weapon := result.GachaItem
			if paired {
				if result.GachaItem.GetPossessionId() != akeha || result.GachaItem.IsNew == tc.ownsAkeha {
					t.Errorf("incorrect costume flag: %v", result)
				}
				if tc.ownsAkeha && (len(result.DuplicationBonus) == 0 || u.Materials[texts] == 0) {
					t.Errorf("missing duplicate texts: %v", result)
				}
				weapon = result.GachaItemBonus
			}
			if weapon.GetPossessionId() != tc.weapon || weapon.IsNew != (tc.ownedWeapon == 0) {
				t.Errorf("held weapon %d, drew %v", tc.ownedWeapon, weapon)
			}
			if len(u.Weapons) != before+1 {
				t.Errorf("weapon count %d -> %d, want one new copy", before, len(u.Weapons))
			}
		})
	}
}
