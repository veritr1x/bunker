package masterdata

// AscensionSteps says how many ascensions the materials pay for a weapon that
// stands at limitBreak. Each step takes one of the weapon's materials in full
// (LimitBreakMaterials): one for most weapons, ten for the five Blackhorn
// weapons from the Subjugation missions. Lunar Tear takes one step a request;
// Bunker also takes several, and two materials may pay for different steps.
//
// It is false for no material, one the weapon doesn't take, or a step part
// paid. No weapon in the game data has a cost that changes as it ascends.
func (c *WeaponCatalog) AscensionSteps(weapon EntityMWeapon, limitBreak int32, materials map[int32]int32) (int64, bool) {
	accepted := c.LimitBreakMaterials(weapon, limitBreak)
	steps := int64(0)
	for materialId, count := range materials {
		perStep := accepted[materialId]
		if perStep < 1 || count < 1 || count%perStep != 0 {
			return 0, false
		}
		steps += int64(count / perStep)
	}
	return steps, steps > 0
}
