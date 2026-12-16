package gacha

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestJapaneseDuplicateSwapKeepsGuaranteedGroup(t *testing.T) {
	const four = model.RaritySSRare
	const weapon = int32(model.PossessionTypeWeapon)
	weapons := []masterdata.GachaPoolItem{
		{PossessionId: 1, PossessionType: weapon, RarityType: four},
		{PossessionId: 2, PossessionType: weapon, RarityType: four},
		{PossessionId: 3, PossessionType: weapon, RarityType: four},
	}
	bp := &masterdata.BannerPool{WeaponsByRarity: map[int32][]masterdata.GachaPoolItem{four: weapons}}
	user := &store.UserState{}
	user.EnsureMaps()
	roll := DrawnItem{PossessionType: weapon, PossessionId: 1, RarityType: four}
	items := []DrawnItem{roll, roll, roll, roll}
	allowed := []masterdata.GachaPoolItem{fourStarCostume(123), weapons[0], weapons[2]}
	swapFourStarSlots(user, items, bp, func(int) int { return 0 }, 2, allowed)
	// 2 is fine outside the guaranteed group. 3 is the only unowned weapon
	// in the restricted group. Keep 1 once there is nothing left to swap.
	for i, want := range []int32{1, 2, 3, 1} {
		if got := items[i]; got.PossessionType != weapon || got.PossessionId != want {
			t.Fatalf("slot %d got %+v, expected weapon %d", i, got, want)
		}
	}
}
