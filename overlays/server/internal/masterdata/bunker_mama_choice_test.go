package masterdata

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestMamaChoiceWeaponSelection(t *testing.T) {
	pool := &GachaCatalog{BannerPools: map[int32]*BannerPool{}}
	wp := func(id int32) GachaPoolItem {
		return GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: id, RarityType: model.RaritySSRare}
	}
	e := store.GachaCatalogEntry{GachaId: ChoiceHappyHome, StartDatetime: 1, EndDatetime: 10}
	bp := &BannerPool{WeaponsByRarity: map[int32][]GachaPoolItem{model.RaritySSRare: {wp(1), wp(2), wp(3), wp(4), wp(5), wp(6)}}}
	pool.BannerPools[e.GachaId] = bp
	pool.applyMamaChoice(&e, map[int32][]int32{
		1: {2000603}, 2: {2000573}, 3: {2000564}, 4: {2000555}, 5: {2000398, 2000591}, 6: {2000398},
	})
	got := bp.WeaponsByRarity[model.RaritySSRare]
	if !bp.WeaponsOnlyFour || len(got) != 5 || len(e.PromotionItems) != 5 {
		t.Fatalf("weapons %v, cards %v", got, e.PromotionItems)
	}
	for i, w := range got {
		if w.PossessionId != int32(i+1) || e.PromotionItems[i].PossessionId != w.PossessionId {
			t.Fatalf("unexpected weapon or card at %d", i)
		}
	}
	pool.applyMamaChoice(&e, nil)
	if e.StartDatetime < e.EndDatetime {
		t.Fatal("missing abilities left the draw open")
	}
}
