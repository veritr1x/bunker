package masterdata

import (
	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/utils"
)

var weaponAscensionRows = bunkercache.Value(func() map[int32][]EntityMWeaponSpecificLimitBreakMaterialGroup {
	out := map[int32][]EntityMWeaponSpecificLimitBreakMaterialGroup{}
	rows, err := utils.ReadTable[EntityMWeaponSpecificLimitBreakMaterialGroup]("m_weapon_specific_limit_break_material_group")
	if err != nil {
		return out
	}
	for _, r := range rows {
		out[r.WeaponSpecificLimitBreakMaterialGroupId] = append(out[r.WeaponSpecificLimitBreakMaterialGroupId], r)
	}
	return out
})

// WeaponAscensionSteps says how many times the materials ascend a weapon that
// stands at limitBreak. Most weapons take one material a step, but the five
// Blackhorn weapons from the Subjugation missions take ten of their own. It is
// false for a negative count or one that leaves a step part paid.
func WeaponAscensionSteps(weapon EntityMWeapon, limitBreak int32, materials map[int32]int32) (int64, bool) {
	perStep := map[int32]int32{}
	from := map[int32]int32{}
	for _, r := range weaponAscensionRows()[weapon.WeaponSpecificLimitBreakMaterialGroupId] {
		if r.LimitBreakCountLowerLimit <= limitBreak && r.LimitBreakCountLowerLimit >= from[r.MaterialId] {
			perStep[r.MaterialId], from[r.MaterialId] = r.Count, r.LimitBreakCountLowerLimit
		}
	}

	steps := int64(0)
	for materialId, count := range materials {
		per := max(perStep[materialId], 1)
		if count < 0 || count%per != 0 {
			return 0, false
		}
		steps += int64(count / per)
	}
	return steps, true
}
