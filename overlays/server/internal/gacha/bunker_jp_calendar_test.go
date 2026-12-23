package gacha

import (
	"math"
	"testing"

	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
)

func TestArenaFeaturedRatesIncludeOrdinaryPool(t *testing.T) {
	bp := &masterdata.BannerPool{
		ArenaPickups:     true,
		CostumesByRarity: map[int32][]masterdata.GachaPoolItem{model.RaritySSRare: make([]masterdata.GachaPoolItem, 34)},
		WeaponsByRarity:  map[int32][]masterdata.GachaPoolItem{model.RaritySSRare: make([]masterdata.GachaPoolItem, 60)},
	}
	for _, test := range []struct {
		kind         int32
		count, picks int
		target       float64
	}{
		{int32(model.PossessionTypeCostume), 34, 6, 75},
		{int32(model.PossessionTypeWeapon), 60, 5, 50},
	} {
		tier := RateTier{PossessionType: test.kind, RarityType: model.RaritySSRare}
		share := FeaturedShare(bp, tier, test.picks, DefaultRates.FeaturedPercent)
		got := share + (100-share)*float64(test.picks)/float64(test.count)
		if math.Abs(got-test.target) > 1e-9 || FeaturedShare(bp, tier, test.picks, 17) != 17 {
			t.Errorf("tier %v got %v, want %v or explicit override", test.kind, got, test.target)
		}
	}
	last := bp.ForPhase(masterdata.PhaseRule{CostumesOnlyFour: true})
	if !last.CostumesOnlyFour || bp.ForPhase(masterdata.PhaseRule{}).CostumesOnlyFour {
		t.Fatal("final step restrictions must stay local to that step")
	}
}
