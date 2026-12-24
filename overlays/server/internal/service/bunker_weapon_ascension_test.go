package service

import (
	"context"
	"os"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Every weapon with its own ascension materials ascends to the top with each
// of them, at the count the game asks for: ten a step for the five Blackhorn
// weapons from the Subjugation missions, one for the others (reincomp #50).
func TestWeaponsAscendAtTheirListedCost(t *testing.T) {
	for region, path := range map[string]string{"Global": os.Getenv("BUNKER_TEST_MASTER"), "Japan": os.Getenv("BUNKER_TEST_MASTER_JP")} {
		t.Run(region, func(t *testing.T) { ascendAllWeapons(t, loadMasterFile(t, path)) })
	}
}

func ascendAllWeapons(t *testing.T, holder *runtime.Holder) {
	rows, err := utils.ReadTable[masterdata.EntityMWeaponSpecificLimitBreakMaterialGroup]("m_weapon_specific_limit_break_material_group")
	if err != nil {
		t.Fatal(err)
	}
	byGroup := map[int32][]masterdata.EntityMWeaponSpecificLimitBreakMaterialGroup{}
	for _, r := range rows {
		byGroup[r.WeaponSpecificLimitBreakMaterialGroupId] = append(byGroup[r.WeaponSpecificLimitBreakMaterialGroupId], r)
	}

	cat := holder.Get()
	top := cat.GameConfig.WeaponLimitBreakAvailableCount
	gold := cat.GameConfig.ConsumableItemIdForGold
	tens := 0
	for id, weapon := range cat.Weapon.Weapons {
		for _, r := range byGroup[weapon.WeaponSpecificLimitBreakMaterialGroupId] {
			if r.Count == 10 {
				tens++
			}
			users := newMemUsers()
			srv := NewWeaponServiceServer(users, users, holder)
			users.user.Weapons["w1"] = store.WeaponState{UserWeaponUuid: "w1", WeaponId: id, Level: 1}
			users.user.Materials[r.MaterialId] = r.Count*top + 1
			users.user.ConsumableItems[gold] = 100_000_000

			ascend := func(count int32) error {
				_, err := srv.LimitBreakByMaterial(context.Background(), &pb.LimitBreakByMaterialRequest{
					UserWeaponUuid: "w1", Materials: map[int32]int32{r.MaterialId: count},
				})
				return err
			}

			if r.Count > 1 && ascend(r.Count-1) == nil {
				t.Fatalf("weapon %d ascended with %d of %d materials", id, r.Count-1, r.Count)
			}
			if err := ascend(r.Count); err != nil {
				t.Fatalf("weapon %d with %d of material %d: %v", id, r.Count, r.MaterialId, err)
			}
			if got := users.user.Weapons["w1"].LimitBreakCount; got != 1 {
				t.Fatalf("weapon %d ascended %d times for one step", id, got)
			}
			if ascend(r.Count*top) == nil {
				t.Fatalf("weapon %d ascended past %d", id, top)
			}
			if err := ascend(r.Count * (top - 1)); err != nil {
				t.Fatalf("weapon %d, the remaining steps at once: %v", id, err)
			}
			if got := users.user.Weapons["w1"].LimitBreakCount; got != top {
				t.Fatalf("weapon %d ascended to %d, want %d", id, got, top)
			}
			if left := users.user.Materials[r.MaterialId]; left != 1 {
				t.Fatalf("weapon %d left %d of material %d, want 1", id, left, r.MaterialId)
			}
		}
	}
	if tens != 10 { // the five Blackhorn weapons, each before and after evolving
		t.Fatalf("%d weapons take ten materials a step, want 10", tens)
	}
}

// A request takes only the weapon's own materials (Lunar Tear 84618c1), and
// can pay for several steps, also with a different material for each.
func TestWeaponAscensionMaterials(t *testing.T) {
	holder := loadMaster(t)
	gold := holder.Get().GameConfig.ConsumableItemIdForGold
	const plain, evolved, own, blackhorn int32 = 100001, 100002, 210022, 500011
	for _, tt := range []struct {
		name      string
		weapon    int32
		materials map[int32]int32
		steps     int32 // 0: refused, and nothing is spent
	}{
		{"its rarity's material", plain, map[int32]int32{312001: 1}, 1},
		{"every step at once", plain, map[int32]int32{312001: 4}, 4},
		{"more than there are steps", plain, map[int32]int32{312001: 5}, 0},
		{"another rarity's material", plain, map[int32]int32{312003: 1}, 0},
		{"another weapon's material", plain, map[int32]int32{312201: 1}, 0},
		{"the material it took before evolving", evolved, map[int32]int32{312001: 1}, 1},
		{"a step with each of its two materials", own, map[int32]int32{312002: 1, 312011: 1}, 2},
		{"one of its own and one it doesn't take", own, map[int32]int32{312011: 1, 312003: 1}, 0},
		{"two steps of ten", blackhorn, map[int32]int32{312201: 20}, 2},
		{"a step and a half", blackhorn, map[int32]int32{312201: 15}, 0},
		{"none", plain, nil, 0},
		{"a count of zero", plain, map[int32]int32{312001: 0}, 0},
		{"a negative count", plain, map[int32]int32{312001: -1}, 0},
	} {
		t.Run(tt.name, func(t *testing.T) {
			users := newMemUsers()
			u := &users.user
			u.Weapons["w1"] = store.WeaponState{UserWeaponUuid: "w1", WeaponId: tt.weapon, Level: 1}
			u.ConsumableItems[gold] = 100_000_000
			for id := range tt.materials {
				u.Materials[id] = 100
			}
			_, err := NewWeaponServiceServer(users, users, holder).LimitBreakByMaterial(context.Background(),
				&pb.LimitBreakByMaterialRequest{UserWeaponUuid: "w1", Materials: tt.materials})
			if (err == nil) != (tt.steps > 0) || u.Weapons["w1"].LimitBreakCount != tt.steps {
				t.Fatalf("%d steps, %v, want %d", u.Weapons["w1"].LimitBreakCount, err, tt.steps)
			}
			if (u.ConsumableItems[gold] < 100_000_000) != (tt.steps > 0) {
				t.Errorf("%d gold left", u.ConsumableItems[gold])
			}
			for id, count := range tt.materials {
				if tt.steps == 0 {
					count = 0
				}
				if got := u.Materials[id]; got != 100-count {
					t.Errorf("%d of material %d left, want %d", got, id, 100-count)
				}
			}
		})
	}
}
