package gacha

import (
	"math/rand"
	"strings"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

// FeaturedShare is shared by the picker and Rates. The March 2022 JP
// Arena table shows 0.25% per character and 0.30% per standalone weapon
// in ordinary slots (bBwgrQHIBAw, 1:53–2:12). The six and five pickups
// also occur in the regular roll. Account for that second chance when
// targeting 75% of the character tier and 50% of the weapon tier.
// A player's explicit featured-rate adjustment still takes precedence.
func FeaturedShare(bp *masterdata.BannerPool, tier RateTier, picks int, configured float64) float64 {
	if !bp.ArenaPickups || tier.RarityType != model.RaritySSRare || configured != DefaultRates.FeaturedPercent {
		return configured
	}
	target, count := 50.0, len(bp.WeaponsByRarity[tier.RarityType])
	if tier.PossessionType == int32(model.PossessionTypeCostume) {
		target, count = 75, len(bp.CostumesByRarity[tier.RarityType])
	}
	if count <= picks {
		return configured
	}
	return max(0, (target*float64(count)-100*float64(picks))/float64(count-picks))
}

// ruleRate is a draw's ★4 rate multiplier: its rule's (none if the rule has
// no rate-up), or the step-up boost for summons without rules.
func ruleRate(rule masterdata.PhaseRule, ruled bool, fallback float64) float64 {
	if !ruled {
		return fallback
	}
	if rule.Rate > 0 {
		return rule.Rate
	}
	return 1
}

// applyGuarantee makes the guaranteed slots (the last fixedCount) meet the
// draw's rule: the featured character, one of a listed set, a ★4 character
// or a ★4 weapon. A slot that already meets it stays; otherwise it is drawn
// again from what the rule allows. Rarity-only rules (r3w, r4) are left to
// the slot's minimum rarity.
func applyGuarantee(items []DrawnItem, bp *masterdata.BannerPool, pool *masterdata.GachaCatalog, rule masterdata.PhaseRule, fixedCount int) {
	if rule.Feat4 || rule.Feat4W {
		featureEveryFourStar(items, bp, rule.Feat4W)
	}
	if strings.HasPrefix(rule.Guar, "r4:") {
		everyFourStarFromSet(items, pool, rule.Set)
	}
	allowed := guaranteeCandidates(bp, pool, rule)
	if len(allowed) == 0 || fixedCount <= 0 {
		return
	}
	in := make(map[int32]bool, len(allowed))
	for _, a := range allowed {
		in[a.PossessionId] = true
	}
	for i := max(len(items)-fixedCount, 0); i < len(items); i++ {
		// The limited inclusion is exclusive to slot ten. Draw uniformly
		// from its own pool, including when the regular roll was a costume.
		// So does the Abyssal slot: "Abyssal Boor will not have featured
		// rates on the 10th summon of Step 1" (notice 1243).
		if rule.Guar != "r4c:jumpstart" && rule.Guar != "set_unowned_equal" && rule.Guar != "set10:abyssal" && in[items[i].PossessionId] {
			continue
		}
		from := allowed
		if KeepsKind(rule) {
			if same := ofKind(allowed, items[i].PossessionType); len(same) > 0 {
				from = same
			}
		}
		pick := from[rand.Intn(len(from))]
		items[i] = DrawnItem{PossessionType: pick.PossessionType, PossessionId: pick.PossessionId, RarityType: pick.RarityType, CharacterId: pick.CharacterId}
	}
}

// KeepsKind reports an "r4any" guarantee: a ★4 weapon, alone or with its
// character. Japan's Rates pages split that slot 40/60, the same as every
// other ★4 (WkSXFrs3HQY 0:06, 1Ql2mY8PbDU 0:03). A replaced slot therefore
// keeps the kind it rolled. Plain "r4" needs no replacement.
func KeepsKind(rule masterdata.PhaseRule) bool {
	return strings.HasPrefix(rule.Guar, "r4any")
}

func ofKind(items []masterdata.GachaPoolItem, kind int32) []masterdata.GachaPoolItem {
	var out []masterdata.GachaPoolItem
	for _, it := range items {
		if it.PossessionType == kind {
			out = append(out, it)
		}
	}
	return out
}

func guaranteeCandidates(bp *masterdata.BannerPool, pool *masterdata.GachaCatalog, rule masterdata.PhaseRule) []masterdata.GachaPoolItem {
	g := rule.Guar
	if g == "r4c:jumpstart" {
		return masterdata.JumpstartLineup(bp, pool, rule)
	}
	if len(bp.FixedWeapons) > 0 && (strings.HasPrefix(g, "r4w") || strings.HasPrefix(g, "r4any")) {
		if _, name, ok := strings.Cut(g, ":"); ok {
			if elem, ok := masterdata.ElementByName(name); ok {
				return ofElement(bp.FixedWeapons, elem)
			}
		}
		return bp.FixedWeapons
	}
	ssrCostumes := bp.CostumesByRarity[model.RaritySSRare]
	var featured []masterdata.GachaPoolItem
	for _, f := range bp.Featured {
		if f.PossessionType == int32(model.PossessionTypeCostume) && f.RarityType >= model.RaritySSRare {
			featured = append(featured, f)
		}
	}
	var set []masterdata.GachaPoolItem
	for _, id := range rule.Set {
		if c, ok := pool.CostumeById[id]; ok {
			set = append(set, c)
		}
	}
	or := func(lists ...[]masterdata.GachaPoolItem) []masterdata.GachaPoolItem {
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
		if e, isElement := masterdata.ElementByName(strings.ToLower(elem)); isElement {
			var out []masterdata.GachaPoolItem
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
		return or(append(append([]masterdata.GachaPoolItem(nil), featured...), set...), ssrCostumes)
	case strings.HasPrefix(g, "set"), strings.HasPrefix(g, "r4c_unowned"):
		// "A ★★★★ Witch you have not yet obtained": one of the listed
		// character's costumes; applyOwnedRules then prefers an unowned one.
		return or(set, ssrCostumes)
	case strings.HasPrefix(g, "r4c"):
		return ssrCostumes
	}
	return nil
}

// featureEveryFourStar makes every ★4 drawn a featured one, as the paid-only
// summons promised ("all ★★★★ weapons that appear are guaranteed to be
// featured weapons"): a ★4 character becomes a featured character, a ★4
// weapon a featured weapon. A character's weapon only comes with the
// character, so where no weapon is featured on its own a ★4 weapon becomes
// a featured character (who brings their weapon). With nothing featured a
// draw stays as drawn.
// weaponsOnly leaves ★4 characters as drawn, as Japan's paid draws on the
// 形而上の少女 summons did ("有償ジェムで引くと★4武器出現時に必ずピックアップ
// 対象の武器が排出されます", Dengeki Online, 20 April 2021).
func featureEveryFourStar(items []DrawnItem, bp *masterdata.BannerPool, weaponsOnly bool) {
	byType := map[int32][]masterdata.GachaPoolItem{}
	in := map[int32]bool{}
	for _, f := range bp.Featured {
		if f.RarityType >= model.RaritySSRare {
			byType[f.PossessionType] = append(byType[f.PossessionType], f)
			in[f.PossessionId] = true
		}
	}
	for i, it := range items {
		if weaponsOnly && it.PossessionType != int32(model.PossessionTypeWeapon) {
			continue
		}
		pool := byType[it.PossessionType]
		if len(pool) == 0 && !weaponsOnly && it.PossessionType == int32(model.PossessionTypeWeapon) {
			pool = byType[int32(model.PossessionTypeCostume)]
		}
		if it.RarityType < model.RaritySSRare || in[it.PossessionId] || len(pool) == 0 {
			continue
		}
		pick := pool[rand.Intn(len(pool))]
		items[i] = DrawnItem{PossessionType: pick.PossessionType, PossessionId: pick.PossessionId, RarityType: pick.RarityType, CharacterId: pick.CharacterId}
	}
}

// everyFourStarFromSet makes every ★4 drawn one of the set ("every ★★★★ in
// Step 3 is Celebratory Assassin, Songstress or Ruler"). Lower rarities stay.
func everyFourStarFromSet(items []DrawnItem, pool *masterdata.GachaCatalog, ids []int32) {
	var set []masterdata.GachaPoolItem
	for _, id := range ids {
		if c, ok := pool.CostumeById[id]; ok {
			set = append(set, c)
		}
	}
	if len(set) == 0 {
		return
	}
	in := make(map[int32]bool, len(set))
	for _, c := range set {
		in[c.PossessionId] = true
	}
	for i, it := range items {
		if it.RarityType < model.RaritySSRare || in[it.PossessionId] {
			continue
		}
		pick := set[rand.Intn(len(set))]
		items[i] = DrawnItem{PossessionType: pick.PossessionType, PossessionId: pick.PossessionId, RarityType: pick.RarityType, CharacterId: pick.CharacterId}
	}
}

// GuaranteeCandidates is what a rule's guaranteed slot may give (nil: any
// item the rarity roll gives), for the Summons Details page.
func GuaranteeCandidates(bp *masterdata.BannerPool, pool *masterdata.GachaCatalog, rule masterdata.PhaseRule) []masterdata.GachaPoolItem {
	return guaranteeCandidates(bp, pool, rule)
}

func ofElement(items []masterdata.GachaPoolItem, element int32) []masterdata.GachaPoolItem {
	var out []masterdata.GachaPoolItem
	for _, it := range items {
		if masterdata.ElementOf(it) == element {
			out = append(out, it)
		}
	}
	return out
}
