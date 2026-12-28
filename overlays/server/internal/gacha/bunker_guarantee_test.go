package gacha

import (
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

var (
	ssrCostumeA = masterdata.GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: 1001, RarityType: model.RaritySSRare, CharacterId: 1}
	ssrCostumeB = masterdata.GachaPoolItem{PossessionType: int32(model.PossessionTypeCostume), PossessionId: 1002, RarityType: model.RaritySSRare, CharacterId: 2}
	ssrWeapon   = masterdata.GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 2001, RarityType: model.RaritySSRare}
	srWeapon    = masterdata.GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 2101, RarityType: model.RaritySRare}
)

func guaranteePool() (*masterdata.BannerPool, *masterdata.GachaCatalog) {
	bp := &masterdata.BannerPool{
		CostumesByRarity: map[int32][]masterdata.GachaPoolItem{model.RaritySSRare: {ssrCostumeA, ssrCostumeB}},
		WeaponsByRarity:  map[int32][]masterdata.GachaPoolItem{model.RaritySSRare: {ssrWeapon}, model.RaritySRare: {srWeapon}},
		Featured:         []masterdata.GachaPoolItem{ssrCostumeB},
	}
	pool := &masterdata.GachaCatalog{CostumeById: map[int32]masterdata.GachaPoolItem{1001: ssrCostumeA, 1002: ssrCostumeB}}
	return bp, pool
}

func drawn(i masterdata.GachaPoolItem) DrawnItem {
	return DrawnItem{PossessionType: i.PossessionType, PossessionId: i.PossessionId, RarityType: i.RarityType, CharacterId: i.CharacterId}
}

func lastAfter(t *testing.T, rule masterdata.PhaseRule, last masterdata.GachaPoolItem) DrawnItem {
	t.Helper()
	bp, pool := guaranteePool()
	items := []DrawnItem{drawn(srWeapon), drawn(last)}
	applyGuarantee(items, bp, pool, rule, 1)
	if items[0] != drawn(srWeapon) {
		t.Fatalf("a slot before the guaranteed one changed: %+v", items[0])
	}
	return items[1]
}

func TestGuaranteedFeaturedCharacter(t *testing.T) {
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "set10:feat"}, srWeapon); got != drawn(ssrCostumeB) {
		t.Fatalf("featured guarantee gave %+v", got)
	}
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "r4c_feat"}, ssrCostumeA); got != drawn(ssrCostumeB) {
		t.Fatalf("a ★4 that isn't featured was kept: %+v", got)
	}
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "set10:feat"}, ssrCostumeB); got != drawn(ssrCostumeB) {
		t.Fatalf("a featured draw was replaced: %+v", got)
	}
}

func TestGuaranteedListedSet(t *testing.T) {
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "set10", Set: []int32{1001}}, ssrCostumeB); got != drawn(ssrCostumeA) {
		t.Fatalf("listed set gave %+v", got)
	}
}

// The Abyssal slot has no featured rate: a featured roll is drawn again
// from the whole set, at equal odds.
func TestAbyssalSlotIgnoresTheFeaturedRoll(t *testing.T) {
	rule := masterdata.PhaseRule{Guar: "set10:abyssal", Set: []int32{1001, 1002}}
	seen := map[int32]bool{}
	for range 200 {
		got := lastAfter(t, rule, ssrCostumeB)
		if got != drawn(ssrCostumeA) && got != drawn(ssrCostumeB) {
			t.Fatalf("outside the set: %+v", got)
		}
		seen[got.PossessionId] = true
	}
	if len(seen) != 2 {
		t.Fatalf("the featured roll was kept every time: %v", seen)
	}
}

func TestGuaranteedWeaponAndCharacter(t *testing.T) {
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "r4w"}, ssrCostumeA); got != drawn(ssrWeapon) {
		t.Fatalf("★4 weapon guarantee gave %+v", got)
	}
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "r4c"}, ssrWeapon); got.PossessionType != int32(model.PossessionTypeCostume) || got.RarityType != model.RaritySSRare {
		t.Fatalf("★4 character guarantee gave %+v", got)
	}
	// A set the archive doesn't list (resonant characters) gives a ★4 character.
	if got := lastAfter(t, masterdata.PhaseRule{Guar: "set10:resonant"}, srWeapon); got.PossessionType != int32(model.PossessionTypeCostume) || got.RarityType != model.RaritySSRare {
		t.Fatalf("unlisted set gave %+v", got)
	}
}

func TestPlainGuaranteesAreLeftToTheRarityRoll(t *testing.T) {
	// r3w/r4 are handled by the slot's minimum rarity; the slot isn't replaced.
	for _, g := range []string{"r3w", "r4", ""} {
		if got := lastAfter(t, masterdata.PhaseRule{Guar: g}, srWeapon); got != drawn(srWeapon) {
			t.Fatalf("%q replaced the slot: %+v", g, got)
		}
	}
}

func TestRuleRateReplacesTheStepBoost(t *testing.T) {
	if got := ruleRate(masterdata.PhaseRule{Rate: 2}, true, 1.5); got != 2 {
		t.Fatalf("rule rate: %v", got)
	}
	// A step the notice gives no rate-up for draws at the normal rate.
	if got := ruleRate(masterdata.PhaseRule{}, true, 1.5); got != 1 {
		t.Fatalf("no rate-up: %v", got)
	}
	if got := ruleRate(masterdata.PhaseRule{}, false, 1.5); got != 1.5 {
		t.Fatalf("summon without rules: %v", got)
	}
}

// Paid-only twins: every ★4 that appears is a featured one ("all ★★★★
// weapons that appear are guaranteed to be featured weapons").
func TestEveryFourStarIsFeatured(t *testing.T) {
	bp, _ := guaranteePool()
	featuredWeapon := masterdata.GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 2002, RarityType: model.RaritySSRare}
	bp.Featured = append(bp.Featured, featuredWeapon)
	items := []DrawnItem{drawn(ssrCostumeA), drawn(srWeapon), drawn(ssrWeapon), drawn(ssrCostumeB)}
	featureEveryFourStar(items, bp, false)
	want := []DrawnItem{drawn(ssrCostumeB), drawn(srWeapon), drawn(featuredWeapon), drawn(ssrCostumeB)}
	for i := range want {
		if items[i] != want[i] {
			t.Fatalf("slot %d: %+v, want %+v", i, items[i], want[i])
		}
	}
}

// Japan's paid draws on summon 11 featured ★4 weapons only: a ★4 character
// stays as drawn, through applyGuarantee's Feat4W.
func TestPaidDrawFeaturesFourStarWeaponsOnly(t *testing.T) {
	bp, pool := guaranteePool()
	featuredWeapon := masterdata.GachaPoolItem{PossessionType: int32(model.PossessionTypeWeapon), PossessionId: 2002, RarityType: model.RaritySSRare}
	bp.Featured = append(bp.Featured, featuredWeapon)
	items := []DrawnItem{drawn(ssrCostumeA), drawn(srWeapon), drawn(ssrWeapon)}
	applyGuarantee(items, bp, pool, masterdata.PhaseRule{Guar: "r3w", Feat4W: true}, 1)
	want := []DrawnItem{drawn(ssrCostumeA), drawn(srWeapon), drawn(featuredWeapon)}
	for i := range want {
		if items[i] != want[i] {
			t.Fatalf("slot %d: %+v, want %+v", i, items[i], want[i])
		}
	}
}

// Characters are their weapons: with only characters featured, a ★4 weapon
// drawn on a paid-only summon becomes a featured character (who brings
// their weapon). Japan's weapons-only rule leaves it a weapon.
func TestEveryFourStarWithoutFeaturedWeaponsGivesAFeaturedCharacter(t *testing.T) {
	bp, _ := guaranteePool() // featured: one costume, no weapons
	items := []DrawnItem{drawn(ssrWeapon)}
	featureEveryFourStar(items, bp, false)
	if items[0].PossessionType != int32(model.PossessionTypeCostume) || items[0].RarityType < model.RaritySSRare {
		t.Fatalf("a ★4 weapon stayed %+v, want the featured character", items[0])
	}
	kept := []DrawnItem{drawn(ssrWeapon)}
	featureEveryFourStar(kept, bp, true)
	if kept[0] != drawn(ssrWeapon) {
		t.Fatalf("weapons only: a ★4 weapon became %+v", kept[0])
	}
}

// "A Season 1 ★★★★ character" (notice 1126): the slot gives one of the set.
func TestNamedCharacterGuaranteeDrawsItsSet(t *testing.T) {
	bp, pool := guaranteePool()
	items := []DrawnItem{drawn(ssrCostumeA)}
	applyGuarantee(items, bp, pool, masterdata.PhaseRule{Guar: "r4c:season1", Set: []int32{1002}}, 1)
	if items[0] != drawn(ssrCostumeB) {
		t.Fatalf("r4c:season1 gave %+v", items[0])
	}
}

// "Every ★★★★ in Step 3 is Celebratory Assassin, Songstress or Ruler" (notice
// 959): each ★4 drawn is one of the set; lower rarities stay.
func TestEveryFourStarFromTheSet(t *testing.T) {
	bp, pool := guaranteePool()
	items := []DrawnItem{drawn(ssrWeapon), drawn(srWeapon), drawn(ssrCostumeA)}
	applyGuarantee(items, bp, pool, masterdata.PhaseRule{Guar: "r4:celebratory-1.5", Set: []int32{1002}}, 1)
	if items[0] != drawn(ssrCostumeB) || items[1] != drawn(srWeapon) || items[2] != drawn(ssrCostumeB) {
		t.Fatalf("r4 with a set gave %+v", items)
	}
}

// "r4any" keeps what the slot rolled, a weapon alone or with its character,
// so an element's guaranteed ★4 splits 40/60 like any other.
func TestGuaranteedWeaponWithOrWithoutCharacter(t *testing.T) {
	item := func(kind model.PossessionType, id int32) masterdata.GachaPoolItem {
		return masterdata.GachaPoolItem{PossessionType: int32(kind), PossessionId: id, RarityType: model.RaritySSRare}
	}
	costume, weapon := item(model.PossessionTypeCostume, 1001), item(model.PossessionTypeWeapon, 2002)
	bp, pool := guaranteePool()
	bp.FixedWeapons = []masterdata.GachaPoolItem{costume, weapon}
	rule := masterdata.PhaseRule{Guar: "r4any"}
	if len(GuaranteeCandidates(bp, pool, rule)) != 2 || !KeepsKind(rule) || KeepsKind(masterdata.PhaseRule{Guar: "r4:fire"}) {
		t.Fatal("wrong candidates")
	}
	for _, c := range []struct{ from, want masterdata.GachaPoolItem }{{ssrCostumeB, costume}, {ssrWeapon, weapon}, {costume, costume}, {weapon, weapon}} {
		for range 20 {
			items := []DrawnItem{drawn(c.from)}
			applyGuarantee(items, bp, pool, rule, 1)
			if items[0].PossessionId != c.want.PossessionId || items[0].PossessionType != c.want.PossessionType {
				t.Fatalf("%d became %+v", c.from.PossessionId, items[0])
			}
		}
	}
}
