package masterdata

import (
	"cmp"
	"log"
	"slices"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

const (
	ChoiceHappyHome = 970010
	ChoiceSunMoon   = 970011
)

func IsMamaChoice(id int32) bool {
	return id == ChoiceHappyHome || id == ChoiceSunMoon
}

// These are the five Boons from notice 650 on base four-star weapons in
// m_weapon_ability_group, matched by ability.name in the game text. The
// October ticket uses the same description. Its exact rates did not survive.
func choiceBoon(ability int32) bool {
	switch ability {
	case 2000603, 2000646, 2000733, 2000763, // Blaze
		2000573, 2000727, 2000754, // Liquid
		2000564, 2000582, 2000739, 2000751, // Tempest
		2000555, 2000721, 2000766, // Lucid
		2000591, 2000594, 2000730, 2000757: // Void
		return true
	}
	return false
}

// Each run starts from its own dated general pool. Keep the panel, guaranteed
// slot, displayed rates and duplicate replacements on that same selection.
func (pool *GachaCatalog) applyMamaChoice(e *store.GachaCatalogEntry, abilities map[int32][]int32) {
	bp := pool.BannerPools[e.GachaId]
	var weapons []GachaPoolItem
	if bp != nil {
		for _, w := range bp.WeaponsByRarity[model.RaritySSRare] {
			if slices.ContainsFunc(abilities[w.PossessionId], choiceBoon) {
				weapons = append(weapons, w)
			}
		}
	}
	if len(weapons) == 0 {
		// Never spend a ticket on the unrestricted fallback pool.
		log.Printf("Mama's Choice %d closed: no eligible weapons", e.GachaId)
		e.StartDatetime = e.EndDatetime
		return
	}
	slices.SortFunc(weapons, func(a, b GachaPoolItem) int {
		return cmp.Or(cmp.Compare(b.Since, a.Since), cmp.Compare(a.PossessionId, b.PossessionId))
	})
	bp.WeaponsByRarity[model.RaritySSRare] = weapons
	delete(bp.CostumesByRarity, model.RaritySSRare)
	bp.WeaponsOnlyFour = true
	e.PromotionItems = nil
	for _, w := range weapons[:min(len(weapons), panelCostumeCards+panelWeaponCards)] {
		e.PromotionItems = append(e.PromotionItems, toPromoItemWithBonus(w, pool))
	}
}
