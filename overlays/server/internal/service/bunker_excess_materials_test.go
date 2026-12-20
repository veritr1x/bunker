package service

// Enhancing past the level cap uses only the materials the cap needs and
// gives the rest back (Lunar Tear 06bedc8, ported to Bunker).

import (
	"context"
	"slices"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/store"
)

// fixGreatSuccess makes every roll a great success (or none) until the test ends.
func fixGreatSuccess(t *testing.T, great bool) {
	t.Helper()
	roll := 999
	if great {
		roll = 0
	}
	saved := greatSuccessRand
	greatSuccessRand = func(int) int { return roll }
	t.Cleanup(func() { greatSuccessRand = saved })
}

type costumeFixture struct {
	costumeId, materialId int32
	unitExp               int64
	maxLevel, maxExp      int32
	gold                  masterdata.NumericalFunc
}

// costumeEnhanceFixture is the lowest costume id with an EXP table, a level
// cap and a gold cost, and the lowest-id plain (no weapon type) material that
// needs more than a few units, and fewer on a great success, to reach the cap.
func costumeEnhanceFixture(t *testing.T, holder *runtime.Holder) costumeFixture {
	t.Helper()
	cat := holder.Get().Costume
	ids := make([]int32, 0, len(cat.Costumes))
	for id := range cat.Costumes {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	matIds := make([]int32, 0, len(cat.Materials))
	for id := range cat.Materials {
		matIds = append(matIds, id)
	}
	slices.Sort(matIds)
	for _, id := range ids {
		cm := cat.Costumes[id]
		thresholds, ok := cat.ExpByRarity[cm.RarityType]
		maxFunc, hasMax := cat.MaxLevelByRarity[cm.RarityType]
		gold, hasGold := cat.EnhanceCostByRarity[cm.RarityType]
		if !ok || !hasMax || !hasGold {
			continue
		}
		maxLevel := maxFunc.Evaluate(0)
		if maxLevel <= 1 || int(maxLevel) >= len(thresholds) {
			continue
		}
		maxExp := thresholds[maxLevel]
		for _, mid := range matIds {
			mat := cat.Materials[mid]
			if mat.WeaponType != 0 || mat.EffectValue <= 0 {
				continue
			}
			unit := int64(mat.EffectValue)
			normal := unitsUntil(int64(maxExp), unit, 1<<30)
			great := unitsUntil(rawExpNeeded(int64(maxExp), greatSuccessExpPermil), unit, 1<<30)
			if normal >= 3 && great < normal && gold.Evaluate(normal+5) > gold.Evaluate(normal) {
				return costumeFixture{id, mid, unit, maxLevel, maxExp, gold}
			}
		}
	}
	t.Fatal("no costume and material to enhance in the master data")
	return costumeFixture{}
}

func enhanceCostume(t *testing.T, holder *runtime.Holder, users *memUsers, materials map[int32]int32) (*pb.EnhanceResponse, error) {
	t.Helper()
	return NewCostumeServiceServer(users, users, holder).Enhance(context.Background(), &pb.EnhanceRequest{
		UserCostumeUuid: "c1", Materials: materials,
	})
}

func TestCostumeEnhanceReturnsMaterialsPastTheCap(t *testing.T) {
	holder, users := harness(t)
	f := costumeEnhanceFixture(t, holder)
	fixGreatSuccess(t, false)
	goldId := holder.Get().GameConfig.ConsumableItemIdForGold

	needed := unitsUntil(int64(f.maxExp), f.unitExp, 1<<30)
	users.user.Costumes["c1"] = store.CostumeState{UserCostumeUuid: "c1", CostumeId: f.costumeId, Level: 1}
	users.user.Materials[f.materialId] = needed + 5
	// Enough gold for the materials used, not for all of them.
	users.user.ConsumableItems[goldId] = f.gold.Evaluate(needed)

	resp, err := enhanceCostume(t, holder, users, map[int32]int32{f.materialId: needed + 5})
	if err != nil {
		t.Fatal(err)
	}
	if got := resp.SurplusEnhanceMaterial[f.materialId]; got != 5 {
		t.Errorf("surplus %v, want 5 of material %d", resp.SurplusEnhanceMaterial, f.materialId)
	}
	if got := users.user.Materials[f.materialId]; got != 5 {
		t.Errorf("%d materials left, want 5", got)
	}
	if got := users.user.ConsumableItems[goldId]; got != 0 {
		t.Errorf("%d gold left, want 0 (charged for %d materials)", got, needed)
	}
	c := users.user.Costumes["c1"]
	if c.Level != f.maxLevel || c.Exp != f.maxExp {
		t.Errorf("level %d exp %d, want %d %d", c.Level, c.Exp, f.maxLevel, f.maxExp)
	}
}

func TestCostumeEnhanceAtTheCapUsesNothing(t *testing.T) {
	holder, users := harness(t)
	f := costumeEnhanceFixture(t, holder)
	fixGreatSuccess(t, true)
	goldId := holder.Get().GameConfig.ConsumableItemIdForGold

	// EXP past the cap, as the old clamp let it grow.
	users.user.Costumes["c1"] = store.CostumeState{UserCostumeUuid: "c1", CostumeId: f.costumeId, Level: f.maxLevel, Exp: f.maxExp + 1000}
	users.user.Materials[f.materialId] = 3
	users.user.ConsumableItems[goldId] = 0

	resp, err := enhanceCostume(t, holder, users, map[int32]int32{f.materialId: 3})
	if err != nil {
		t.Fatal(err)
	}
	if resp.IsGreatSuccess {
		t.Error("great success with nothing to gain")
	}
	if resp.SurplusEnhanceMaterial[f.materialId] != 3 || users.user.Materials[f.materialId] != 3 {
		t.Errorf("surplus %v, %d left; want all 3 back", resp.SurplusEnhanceMaterial, users.user.Materials[f.materialId])
	}
	if c := users.user.Costumes["c1"]; c.Level != f.maxLevel || c.Exp != f.maxExp {
		t.Errorf("level %d exp %d, want %d %d", c.Level, c.Exp, f.maxLevel, f.maxExp)
	}
}

func TestCostumeGreatSuccessUsesFewerMaterials(t *testing.T) {
	holder, users := harness(t)
	f := costumeEnhanceFixture(t, holder)
	fixGreatSuccess(t, true)
	goldId := holder.Get().GameConfig.ConsumableItemIdForGold

	normal := unitsUntil(int64(f.maxExp), f.unitExp, 1<<30)
	great := unitsUntil(rawExpNeeded(int64(f.maxExp), greatSuccessExpPermil), f.unitExp, 1<<30)
	users.user.Costumes["c1"] = store.CostumeState{UserCostumeUuid: "c1", CostumeId: f.costumeId, Level: 1}
	users.user.Materials[f.materialId] = normal
	users.user.ConsumableItems[goldId] = f.gold.Evaluate(normal)

	resp, err := enhanceCostume(t, holder, users, map[int32]int32{f.materialId: normal})
	if err != nil {
		t.Fatal(err)
	}
	if !resp.IsGreatSuccess {
		t.Fatal("no great success")
	}
	if got := resp.SurplusEnhanceMaterial[f.materialId]; got != normal-great {
		t.Errorf("surplus %d, want %d (used %d of %d)", got, normal-great, great, normal)
	}
	if got := users.user.Materials[f.materialId]; got != normal-great {
		t.Errorf("%d materials left, want %d", got, normal-great)
	}
	if got := users.user.ConsumableItems[goldId]; got != f.gold.Evaluate(normal)-f.gold.Evaluate(great) {
		t.Errorf("%d gold left, want the cost of %d materials charged", got, great)
	}
	if c := users.user.Costumes["c1"]; c.Level != f.maxLevel || c.Exp != f.maxExp {
		t.Errorf("level %d exp %d, want %d %d", c.Level, c.Exp, f.maxLevel, f.maxExp)
	}
}

func TestPlanEnhanceMaterialsOrder(t *testing.T) {
	materials := map[int32]masterdata.EntityMMaterial{
		1: {MaterialId: 1, RarityType: 30, EffectValue: 1000},
		2: {MaterialId: 2, RarityType: 10, EffectValue: 100},
		3: {MaterialId: 3, RarityType: 20, EffectValue: 300},
	}
	// Lowest rarity first: 2 x100, then 3 x300 covers the remaining 300.
	plan := planEnhanceMaterials(map[int32]int32{1: 2, 2: 2, 3: 4}, materials, 0, 1000, 500)
	if plan.used[2] != 2 || plan.used[3] != 1 || plan.used[1] != 0 || plan.count != 3 || plan.rawExp != 500 {
		t.Errorf("used %v count %d exp %d", plan.used, plan.count, plan.rawExp)
	}
	if plan.surplus[1] != 2 || plan.surplus[3] != 3 || plan.surplus[2] != 0 {
		t.Errorf("surplus %v", plan.surplus)
	}
	if got := rawExpNeeded(500, greatSuccessExpPermil); got != 334 {
		t.Errorf("raw EXP for 500 on a great success = %d, want 334", got)
	}
}

func TestWeaponEnhanceByWeaponReturnsSpareFodder(t *testing.T) {
	holder, users := harness(t)
	fixGreatSuccess(t, false)
	cat := holder.Get().Weapon
	goldId := holder.Get().GameConfig.ConsumableItemIdForGold

	ids := make([]int32, 0, len(cat.Weapons))
	for id := range cat.Weapons {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	var targetId, fodderId, maxLevel, maxExp int32
	for _, id := range ids {
		wm := cat.Weapons[id]
		thresholds, ok := cat.ExpByEnhanceId[cat.LevelingEnhanceIdByWeaponId[id]]
		maxFunc, hasMax := cat.MaxLevelByEnhanceId[wm.WeaponSpecificEnhanceId]
		if !ok || !hasMax {
			continue
		}
		if ml := maxFunc.Evaluate(0); ml > 1 && int(ml) < len(thresholds) {
			targetId, maxLevel, maxExp = id, ml, thresholds[ml]
			break
		}
	}
	for _, id := range ids {
		if cat.BaseExpByEnhanceId[cat.LevelingEnhanceIdByWeaponId[id]] > 0 {
			fodderId = id
			break
		}
	}
	if targetId == 0 || fodderId == 0 {
		t.Fatal("no weapons to enhance in the master data")
	}

	// One EXP short of the cap: the first fodder is enough.
	users.user.Weapons["w1"] = store.WeaponState{UserWeaponUuid: "w1", WeaponId: targetId, Level: maxLevel - 1, Exp: maxExp - 1}
	for _, uuid := range []string{"f1", "f2", "f3"} {
		users.user.Weapons[uuid] = store.WeaponState{UserWeaponUuid: uuid, WeaponId: fodderId, Level: 1}
	}
	var gold int32
	if costFunc, ok := cat.EnhanceCostByWeaponByEnhanceId[cat.Weapons[targetId].WeaponSpecificEnhanceId]; ok {
		gold = costFunc.Evaluate(1)
	}
	users.user.ConsumableItems[goldId] = gold

	resp, err := NewWeaponServiceServer(users, users, holder).EnhanceByWeapon(context.Background(), &pb.EnhanceByWeaponRequest{
		UserWeaponUuid: "w1", MaterialUserWeaponUuids: []string{"f1", "f2", "f3"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(resp.SurplusEnhanceWeapon, []string{"f2", "f3"}) {
		t.Errorf("surplus %v, want [f2 f3]", resp.SurplusEnhanceWeapon)
	}
	if _, ok := users.user.Weapons["f1"]; ok {
		t.Error("the fodder used is still there")
	}
	for _, uuid := range []string{"f2", "f3"} {
		if w, ok := users.user.Weapons[uuid]; !ok || w.WeaponId != fodderId {
			t.Errorf("spare fodder %s was not returned untouched", uuid)
		}
	}
	if got := users.user.ConsumableItems[goldId]; got != 0 {
		t.Errorf("%d gold left, want 0 (charged for one weapon)", got)
	}
	if w := users.user.Weapons["w1"]; w.Level != maxLevel || w.Exp != maxExp {
		t.Errorf("level %d exp %d, want %d %d", w.Level, w.Exp, maxLevel, maxExp)
	}
}

func TestWeaponEnhanceByMaterialReturnsMaterialsPastTheCap(t *testing.T) {
	holder, users := harness(t)
	fixGreatSuccess(t, false)
	cat := holder.Get().Weapon
	goldId := holder.Get().GameConfig.ConsumableItemIdForGold

	ids := make([]int32, 0, len(cat.Weapons))
	for id := range cat.Weapons {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	var targetId, maxLevel, maxExp int32
	for _, id := range ids {
		wm := cat.Weapons[id]
		thresholds, ok := cat.ExpByEnhanceId[cat.LevelingEnhanceIdByWeaponId[id]]
		maxFunc, hasMax := cat.MaxLevelByEnhanceId[wm.WeaponSpecificEnhanceId]
		if !ok || !hasMax {
			continue
		}
		if ml := maxFunc.Evaluate(0); ml > 1 && int(ml) < len(thresholds) {
			targetId, maxLevel, maxExp = id, ml, thresholds[ml]
			break
		}
	}
	var materialId int32
	for id, mat := range cat.Materials {
		if mat.WeaponType == 0 && mat.EffectValue > 0 && (materialId == 0 || id < materialId) {
			materialId = id
		}
	}
	if targetId == 0 || materialId == 0 {
		t.Fatal("no weapon and material to enhance in the master data")
	}

	users.user.Weapons["w1"] = store.WeaponState{UserWeaponUuid: "w1", WeaponId: targetId, Level: maxLevel - 1, Exp: maxExp - 1}
	users.user.Materials[materialId] = 4
	var gold int32
	if costFunc, ok := cat.GoldCostByEnhanceId[cat.Weapons[targetId].WeaponSpecificEnhanceId]; ok {
		gold = costFunc.Evaluate(1)
	}
	users.user.ConsumableItems[goldId] = gold

	resp, err := NewWeaponServiceServer(users, users, holder).EnhanceByMaterial(context.Background(), &pb.EnhanceByMaterialRequest{
		UserWeaponUuid: "w1", Materials: map[int32]int32{materialId: 4},
	})
	if err != nil {
		t.Fatal(err)
	}
	if resp.SurplusEnhanceMaterial[materialId] != 3 || users.user.Materials[materialId] != 3 {
		t.Errorf("surplus %v, %d left; want 3 back", resp.SurplusEnhanceMaterial, users.user.Materials[materialId])
	}
	if got := users.user.ConsumableItems[goldId]; got != 0 {
		t.Errorf("%d gold left, want 0 (charged for one material)", got)
	}
	if w := users.user.Weapons["w1"]; w.Level != maxLevel || w.Exp != maxExp {
		t.Errorf("level %d exp %d, want %d %d", w.Level, w.Exp, maxLevel, maxExp)
	}
}
