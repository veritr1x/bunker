package masterdata

import (
	"strings"

	"lunar-tear/server/internal/model"
)

// GuaranteeCandidates is shared by draws, Rates and Content. A nil result
// leaves the slot to the regular rarity roll. Pass the pool for this step.
func (pool *GachaCatalog) GuaranteeCandidates(bp *BannerPool, rule PhaseRule) []GachaPoolItem {
	g := rule.Guar
	if g == "r4c:jumpstart" {
		return JumpstartLineup(bp, pool, rule)
	}
	if len(bp.FixedWeapons) > 0 && (strings.HasPrefix(g, "r4w") || strings.HasPrefix(g, "r4any")) {
		if _, name, ok := strings.Cut(g, ":"); ok {
			if elem, ok := ElementByName(name); ok {
				return ofElement(bp.FixedWeapons, elem)
			}
		}
		return bp.FixedWeapons
	}
	ssrCostumes := bp.CostumesByRarity[model.RaritySSRare]
	var featured []GachaPoolItem
	for _, f := range bp.Featured {
		if f.PossessionType == int32(model.PossessionTypeCostume) && f.RarityType >= model.RaritySSRare {
			featured = append(featured, f)
		}
	}
	var set []GachaPoolItem
	for _, id := range rule.Set {
		if c, ok := pool.CostumeById[id]; ok {
			set = append(set, c)
		}
	}
	or := func(lists ...[]GachaPoolItem) []GachaPoolItem {
		for _, l := range lists {
			if len(l) > 0 {
				return l
			}
		}
		return nil
	}
	if kind, _, ok := strings.Cut(g, ":"); ok && len(set) > 0 && (kind == "r4" || kind == "r4c") {
		// A named group ("r4c:season1", "r4:celebratory-1.5"): its listed costumes.
		return set
	}
	if kind, elem, ok := strings.Cut(g, ":"); ok {
		if e, isElement := ElementByName(strings.ToLower(elem)); isElement {
			var out []GachaPoolItem
			if kind == "r4" || kind == "r4any" || kind == "r4c" {
				out = append(out, ofElement(ssrCostumes, e)...)
			}
			if kind == "r4" || kind == "r4any" || kind == "r4w" {
				out = append(out, ofElement(bp.WeaponsByRarity[model.RaritySSRare], e)...)
			}
			return out // none of that element: the rarity roll decides
		}
	}
	switch {
	case g == "" || g == "none" || strings.HasPrefix(g, "r3") || g == "r4" || strings.HasPrefix(g, "r4:") || strings.HasPrefix(g, "r4any"):
		return nil
	case strings.HasPrefix(g, "r4w"):
		return bp.WeaponsByRarity[model.RaritySSRare]
	case g == "r4c_feat" || g == "set10:feat":
		return or(featured, ssrCostumes)
	case strings.HasPrefix(g, "set10:feat+"):
		return or(append(append([]GachaPoolItem(nil), featured...), set...), ssrCostumes)
	case strings.HasPrefix(g, "set"), strings.HasPrefix(g, "r4c_unowned"):
		// "A ★★★★ Witch you have not yet obtained": one of the listed
		// character's costumes; applyOwnedRules then prefers an unowned one.
		return or(set, ssrCostumes)
	case strings.HasPrefix(g, "r4c"):
		return ssrCostumes
	}
	return nil
}

func ofElement(items []GachaPoolItem, element int32) []GachaPoolItem {
	var out []GachaPoolItem
	for _, it := range items {
		if ElementOf(it) == element {
			out = append(out, it)
		}
	}
	return out
}
