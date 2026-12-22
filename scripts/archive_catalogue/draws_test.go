// Run by catalogue.py as a temporary overlay on the pinned server. Nothing
// here is linked into the player. Use the game's own draw and rate helpers
// so that a promotion card or a shard exchange never becomes a drop.
package service

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"lunar-tear/server/internal/gacha"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

type archiveBanner struct {
	Asset                        string
	Featured, Selection, General []int32
	Ticket                       int32
	Optional                     bool
	Steps                        map[int32][]int32
	Unowned                      []int32
}

func TestArchiveDraws(t *testing.T) {
	dest := os.Getenv("ARCHIVE_DRAW_DIR")
	if dest == "" {
		t.Skip("run catalogue.py")
	}
	if err := memorydb.Init(os.Getenv("BUNKER_TEST_MASTER")); err != nil {
		t.Fatal(err)
	}
	masterdata.SetContentDir(dest)
	entries, _, err := masterdata.LoadGachaCatalog()
	if err != nil {
		t.Fatal(err)
	}
	entries = masterdata.ApplySummonRules(entries)
	pool, err := masterdata.LoadGachaPool()
	if err != nil {
		t.Fatal(err)
	}
	shop, err := masterdata.LoadShopCatalog()
	if err != nil {
		t.Fatal(err)
	}
	pool.BuildShopFeatured(shop)
	pool.PruneUnpairedCostumes()
	pool.BuildFeaturedFromTerms(entries)
	pool.ApplyRuleFeatured()
	pool.BuildBannerPools(entries)
	masterdata.EnrichCatalogPromotions(entries, pool)
	masterdata.ApplyPanelPromotions(entries, pool)

	out := struct {
		Pairs   map[int32]int32
		Since   map[int32]int64
		Banners map[int32]archiveBanner
	}{masterdata.CostumeWeaponPairings(), map[int32]int64{}, map[int32]archiveBanner{}}
	for _, items := range pool.StandardCostumesByRarity {
		for _, item := range items {
			out.Since[item.PossessionId] = item.Since
		}
	}
	for _, e := range entries {
		if _, box := masterdata.PrizeBoxFor(e.GachaId); box {
			continue
		}
		if _, _, event := masterdata.EventSummonFor(e.GachaId); event {
			continue
		}
		if e.GachaLabelType != model.GachaLabelPremium || len(e.PricePhases) == 0 {
			continue
		}
		bp := pool.BannerPools[e.GachaId]
		if bp == nil {
			t.Fatalf("missing pool for %d", e.GachaId)
		}
		b := archiveBanner{Asset: e.BannerAssetName, Optional: e.JapaneseCampaign || e.JapanesePreview, Steps: map[int32][]int32{}}
		b.Ticket = e.PricePhases[0].PriceId
		for _, p := range e.PricePhases {
			if p.PriceType != model.PriceTypeConsumableItem {
				b.Ticket = 0
			}
			b.phase(p, pool, bp)
		}
		for _, group := range []*[]int32{&b.Featured, &b.Selection, &b.General, &b.Unowned} {
			slices.Sort(*group)
			*group = slices.Compact(*group)
		}
		for step, ids := range b.Steps {
			slices.Sort(ids)
			b.Steps[step] = slices.Compact(ids)
		}
		out.Banners[e.GachaId] = b
	}
	data, err := json.Marshal(out)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dest, "draws.json"), data, 0600); err != nil {
		t.Fatal(err)
	}
}

// The rate table covers the normal and minimum-rarity rolls. Mirror the two
// extra replacements in applyGuarantee that affect *every* four-star roll,
// including normal slots. A forced slot with its own candidates takes priority.
func (b *archiveBanner) phase(p store.GachaPricePhaseEntry, pool *masterdata.GachaCatalog, bp *masterdata.BannerPool) {
	if p.DrawCount <= 0 {
		return
	}
	rule, _ := masterdata.PhaseRuleFor(p.PhaseId)
	featured := map[int32]bool{}
	const costume = int32(model.PossessionTypeCostume)
	forceFeatured := false
	for _, item := range bp.Featured {
		if item.PossessionType == costume {
			featured[item.PossessionId] = true
			if item.RarityType >= model.RaritySSRare && rule.Feat4 && !rule.Feat4W {
				forceFeatured = true
			}
		}
	}
	var set []int32
	if strings.HasPrefix(rule.Guar, "r4:") {
		for _, id := range rule.Set {
			if _, ok := pool.CostumeById[id]; ok {
				set = append(set, id)
			}
		}
	}
	selected := func(ids ...int32) {
		b.Selection = append(b.Selection, ids...)
		if p.StepNumber > 0 {
			b.Steps[p.StepNumber] = append(b.Steps[p.StepNumber], ids...)
		}
		if rule.Guar == "set_unowned" || strings.HasPrefix(rule.Guar, "r4c_unowned") {
			b.Unowned = append(b.Unowned, ids...)
		}
	}
	collect := func(fixed bool) {
		forced := fixed && len(gacha.GuaranteeCandidates(bp, pool, rule)) > 0
		for _, r := range japaneseRates(p, bp, pool, fixed) {
			if r.percent <= 0 {
				continue
			}
			item := r.item
			if !forced && item.RarityType >= model.RaritySSRare && len(set) > 0 {
				selected(set...)
				continue
			}
			if item.PossessionType != costume {
				continue
			}
			id := item.PossessionId
			switch {
			case featured[id]:
				b.Featured = append(b.Featured, id)
			case !forced && forceFeatured && item.RarityType >= model.RaritySSRare:
				continue
			case forced && len(rule.Set) > 0:
				selected(id)
			default:
				b.General = append(b.General, id)
			}
		}
	}
	if p.DrawCount > p.FixedCount {
		collect(false)
	}
	if p.FixedCount > 0 {
		collect(true)
	}
}
