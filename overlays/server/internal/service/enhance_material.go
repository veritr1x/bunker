package service

// Enhancement stops at the level cap: only the materials (or fodder weapons)
// that the cap needs are used and charged for, and the rest go back to the
// player (Lunar Tear 06bedc8, "Return excess enhancement materials at the
// level cap", ported to Bunker). Bunker rolls its great success first, so the
// plan is made with the great success's EXP and a great success uses fewer.

import (
	"cmp"
	"slices"

	"lunar-tear/server/internal/gameutil"
	"lunar-tear/server/internal/masterdata"
)

// enhanceExpCeiling is far above any level's EXP, and small enough that a
// great success and the target's own EXP still fit an int32. It is the room
// left when the target has no EXP table.
const enhanceExpCeiling = 1 << 28

// enhanceExpPermil is how much of the materials' EXP lands: half again on a
// great success.
func enhanceExpPermil(great bool) int64 {
	if great {
		return greatSuccessExpPermil
	}
	return 1000
}

// rawExpNeeded is the least material EXP that, scaled by permil, reaches
// missing EXP; zero when nothing is missing.
func rawExpNeeded(missing int64, permil int64) int64 {
	if missing <= 0 {
		return 0
	}
	return (missing*1000 + permil - 1) / permil
}

// unitsUntil is how many of count units of unitExp it takes to reach needed.
func unitsUntil(needed, unitExp int64, count int32) int32 {
	if needed <= 0 || unitExp <= 0 {
		return 0
	}
	return int32(min(int64(count), (needed+unitExp-1)/unitExp))
}

// materialUnitExp is one material's EXP for a target of targetWeaponType.
func materialUnitExp(mat masterdata.EntityMMaterial, targetWeaponType, sameWeaponExpPermil int32) int64 {
	exp := int64(mat.EffectValue)
	if mat.WeaponType != 0 && mat.WeaponType == targetWeaponType {
		exp = exp * int64(sameWeaponExpPermil) / 1000
	}
	return exp
}

// enhanceMaterialPlan is the part of a material enhancement that is used.
type enhanceMaterialPlan struct {
	used    map[int32]int32 // material id -> count used
	surplus map[int32]int32 // material id -> count given back
	count   int32           // materials used, for the gold cost
	rawExp  int64           // their EXP before a great success
}

// planEnhanceMaterials uses the requested materials, in the client's list
// order (rarity, weapon type, attribute, id), until neededRaw EXP is reached.
// Every requested id must be in materials and every count non-negative.
func planEnhanceMaterials(requested map[int32]int32, materials map[int32]masterdata.EntityMMaterial, targetWeaponType, sameWeaponExpPermil int32, neededRaw int64) enhanceMaterialPlan {
	plan := enhanceMaterialPlan{used: map[int32]int32{}, surplus: map[int32]int32{}}

	ids := make([]int32, 0, len(requested))
	for id := range requested {
		ids = append(ids, id)
	}
	slices.SortFunc(ids, func(a, b int32) int {
		ma, mb := materials[a], materials[b]
		return cmp.Or(
			cmp.Compare(ma.RarityType, mb.RarityType),
			cmp.Compare(ma.WeaponType, mb.WeaponType),
			cmp.Compare(ma.AttributeType, mb.AttributeType),
			cmp.Compare(a, b),
		)
	})

	for _, id := range ids {
		count := requested[id]
		unitExp := materialUnitExp(materials[id], targetWeaponType, sameWeaponExpPermil)
		used := unitsUntil(neededRaw, unitExp, count)
		if used > 0 {
			plan.used[id] = used
			plan.count += used
			plan.rawExp += unitExp * int64(used)
			neededRaw -= unitExp * int64(used)
		}
		if count > used {
			plan.surplus[id] = count - used
		}
	}
	return plan
}

// gainedExp is the EXP the used materials give, a great success included.
func gainedExp(rawExp, permil int64) int32 {
	return int32(min(rawExp*permil/1000, enhanceExpCeiling*greatSuccessExpPermil/1000))
}

// missingExp is how much EXP is left to the max level's EXP.
func missingExp(thresholds []int32, hasThresholds bool, maxLevel, exp int32) int64 {
	if !hasThresholds {
		return enhanceExpCeiling
	}
	return int64(gameutil.MaxLevelExp(thresholds, maxLevel)) - int64(exp)
}
