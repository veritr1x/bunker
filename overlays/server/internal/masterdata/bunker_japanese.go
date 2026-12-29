package masterdata

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"slices"
	"strings"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// An offer is a validated mapping for the picker. It exists even when the
// destination is closed. A zero home denotes a new, server-only destination.
type japaneseOffer struct {
	Home     int32  `json:"home,omitempty"`
	Id       int32  `json:"id"`
	Asset    string `json:"asset"`
	Archive  bool   `json:"archive,omitempty"`
	homeOpen bool
}

type japaneseCampaign struct {
	newSummon
	// Calendar-only placements for panels without a usable home window.
	// Keep them separate from the archive dates used by the Content picker.
	JPCalendar *struct{ Start, End int64 } `json:"jp_calendar"`
	// Release cutoff on Japanese data for a panel no calendar places.
	JPPoolThrough      int64 `json:"jp_pool_through"`
	ArchiveHome        int32 `json:"archive_home"`
	PairedWeapon       int32 `json:"paired_weapon"`
	Home               int32
	Record, RecordShop int32
	Native             bool
	Title, Note        string
	Featured           *ruleFeatured
	Pickup, Guarantee  string
	Cycles             int32
	MedalBonus         int32
	GuaranteedTypes    []int32
	NoFourStarCostumes bool
	AllFourStarTypes   []int32
	Affinity           string
	AdditionalCostumes []int32
	AdditionalWeapons  []int32
	Selection          []int32
}

//go:embed japanese_campaigns.json
var japaneseRulesJSON []byte

var japaneseRules, japaneseById = func() ([]japaneseCampaign, map[int32]japaneseCampaign) {
	var rules []japaneseCampaign
	if err := json.Unmarshal(japaneseRulesJSON, &rules); err != nil {
		panic(err)
	}
	ids := map[int32]japaneseCampaign{}
	assets, homes := map[string]bool{}, map[int32]bool{}
	for _, r := range rules {
		if r.Id <= 0 || r.Id >= 100000000 || ids[r.Id].Id != 0 || r.Asset == "" || assets[r.Asset] ||
			r.Home != 0 && homes[r.Home] || r.Title == "" || r.Note == "" || r.Native != (len(r.Steps) == 0) ||
			(r.Record == 0) != (r.RecordShop == 0) || r.Start != 0 || r.End != 0 ||
			r.JPCalendar != nil && (r.Native || r.ArchiveHome != 0 || r.JPCalendar.Start <= 0 || r.JPCalendar.End <= r.JPCalendar.Start) ||
			r.JPPoolThrough != 0 && r.JPCalendar != nil {
			panic(fmt.Sprintf("invalid JP only summon %q", r.Asset))
		}
		ids[r.Id], assets[r.Asset], homes[r.Home] = r, true, true
	}
	return rules, ids
}()

func matchesHome(b EntityMMomBanner, o japaneseOffer) bool {
	return b.DestinationDomainType == model.MomBannerDomainGacha && b.MomBannerId == o.Home &&
		b.DestinationDomainId == o.Id && b.BannerAssetName == o.Asset
}

// Keep this index on the catalog snapshot. Reopening a shop or switching
// regions rebuilds it along with the shop rows and the active summons.
func (c *ShopCatalog) indexClosedRecord(shop EntityMShop, cells []ExchangeShopCell) {
	if shop.EndDatetime != patcherExpiry {
		return
	}
	for _, rule := range japaneseRules {
		if rule.RecordShop == 0 || rule.RecordShop != shop.ShopId {
			continue
		}
		if c.ClosedRecordItems == nil {
			c.ClosedRecordItems = make(map[int32]int32)
		}
		for _, cell := range cells {
			c.ClosedRecordItems[cell.ShopItemId] = rule.Id
		}
	}
}

// Use the same marker as android_patcher._regional_banners. Language settings
// can differ from the region. Do not infer identity from dates or art alone.
func globalOffers(rows []EntityMMomBanner, entries []store.GachaCatalogEntry, existing []newSummon) []japaneseOffer {
	homes := map[int32]EntityMMomBanner{}
	for _, b := range rows {
		homes[b.MomBannerId] = b
	}
	if !matchesHome(homes[32], japaneseOffer{Home: 32, Id: 34, Asset: "limited_34"}) {
		return nil
	}
	var offers []japaneseOffer
	for _, r := range japaneseRules {
		if r.ArchiveHome != 0 {
			continue // verified independently for both regions
		}
		o := japaneseOffer{Home: r.Home, Id: r.Id, Asset: r.Asset}
		if slices.ContainsFunc(rows, func(b EntityMMomBanner) bool {
			return b.DestinationDomainType == model.MomBannerDomainGacha && b.MomBannerId != o.Home &&
				(b.DestinationDomainId == o.Id || b.BannerAssetName == o.Asset)
		}) {
			continue
		}
		if o.Home != 0 {
			b := homes[o.Home]
			if !matchesHome(b, o) {
				continue
			}
			o.homeOpen = b.EndDatetime == alwaysOpenEnd && b.StartDatetime < parkedBannerStart
		}
		if slices.ContainsFunc(existing, func(n newSummon) bool { return n.Id == o.Id || n.Asset == o.Asset }) {
			continue
		}
		matches, collision := false, false
		for _, e := range entries {
			if e.GachaId == o.Id || e.BannerAssetName == o.Asset {
				if !matches && e.GachaId == o.Id && e.BannerAssetName == o.Asset && e.GachaLabelType == model.GachaLabelPremium {
					matches = true
				} else {
					collision = true
				}
			}
		}
		if !collision && r.Native == matches {
			offers = append(offers, o)
		}
	}
	return offers
}

func prepareJapanese(file *summonRulesFile, entries []store.GachaCatalogEntry, calendar bool) {
	if calendar || contentFolder() == "" {
		return
	}
	rows, err := utils.ReadTable[EntityMMomBanner]("m_mom_banner")
	if err != nil {
		return
	}
	file.Japanese = globalOffers(rows, entries, file.New)
	// A separate picker key avoids opening a native home or introducing an
	// estimated offer into either historical calendar. Require the original
	// ID and artwork key even when Global parks the window in 2099.
	homes := make(map[int32]EntityMMomBanner)
	for _, row := range rows {
		homes[row.MomBannerId] = row
	}
	if matchesHome(homes[27], japaneseOffer{Home: 27, Id: 34, Asset: "limited_34"}) ||
		matchesHome(homes[32], japaneseOffer{Home: 32, Id: 34, Asset: "limited_34"}) {
		for _, r := range japaneseRules {
			if r.ArchiveHome == 0 || r.JPStart <= 0 || r.JPEnd <= r.JPStart ||
				!matchesHome(homes[r.ArchiveHome], japaneseOffer{Home: r.ArchiveHome, Id: r.Id, Asset: r.Asset}) ||
				slices.ContainsFunc(entries, func(e store.GachaCatalogEntry) bool { return e.GachaId == r.Id || e.BannerAssetName == r.Asset }) ||
				slices.ContainsFunc(file.New, func(n newSummon) bool { return n.Id == r.Id || n.Asset == r.Asset }) {
				continue
			}
			file.Japanese = append(file.Japanese, japaneseOffer{Id: r.Id, Asset: r.Asset, Archive: true})
		}
	}
	for _, o := range file.Japanese {
		rule := japaneseById[o.Id]
		if rule.Native {
			continue
		}
		// Closed entries supply Content details too. No JP dates are introduced
		// into Global history. selectJapanese requires explicit consent to open.
		n := rule.newSummon
		n.Start, n.End = alwaysOpenStart, alwaysOpenEnd
		if o.Archive {
			n.Start, n.End, n.PoolAtStart = n.JPStart, n.JPEnd, true
			if rule.Cycles > 0 {
				term := file.Rules[o.Id]
				term.Loops = rule.Cycles
				file.Rules[o.Id] = term
			}
		}
		file.New = append(file.New, n)
	}
}

func listJapanese(list []summonListItem, homes []int32, offers []japaneseOffer) ([]summonListItem, []int32) {
	for _, o := range offers {
		// Never list a home again as an extra with a second picker key or
		// give a synthetic destination an invented historical date.
		list = slices.DeleteFunc(list, func(x summonListItem) bool { return x.Id == o.Id })
		if o.Home != 0 {
			if !slices.Contains(homes, o.Id) {
				homes = append(homes, o.Id)
			}
		} else {
			list = append(list, summonListItem{Id: o.Id, Asset: o.Asset})
		}
	}
	return list, homes
}

func selectJapanese(entries []store.GachaCatalogEntry, offers []japaneseOffer, c contentChoice, pristine bool) {
	for i := range entries {
		e := &entries[i]
		for _, o := range offers {
			if e.GachaId != o.Id || e.BannerAssetName != o.Asset {
				continue
			}
			if pristine && japaneseById[o.Id].Native {
				// Only the picker should see the optional terms on first run.
				e.JapanesePreview = true
				break
			}
			e.JapaneseCampaign = true
			// Check the patched master as well as both sides of content.json.
			if c.Summons.Mode != "choose" || !slices.Contains(c.Summons.Open, o.Id) ||
				!slices.Contains(c.Summons.Japanese, o.Id) || (o.Home != 0 && !o.homeOpen) {
				e.EndDatetime = patcherExpiry
			}
			applyRegionalGuarantee(*e, japaneseById[o.Id].Guarantee)
			break
		}
	}
}

// Fire-Guaranteed Ver. 1 constrains just the existing 4★ slot.
func applyRegionalGuarantee(e store.GachaCatalogEntry, guarantee string) {
	if guarantee == "" {
		return
	}
	for _, p := range e.PricePhases {
		if p.FixedCount == 1 && p.FixedRarityMin == model.RaritySSRare {
			rule := phaseRules[p.PhaseId]
			rule.Guar = guarantee
			phaseRules[p.PhaseId] = rule
		}
	}
}

// JapaneseMedalBonus keeps the advertised Grab Bag award on the banner
// until the original currency and exchange can be identified. Never expose
// an unrelated consumable or an Exchange button without a working shop.
func JapaneseMedalBonus(e store.GachaCatalogEntry) int32 {
	r, ok := japaneseById[e.GachaId]
	if !ok || !e.JapaneseCampaign || e.BannerAssetName != r.Asset || e.GachaMedalId != 0 || e.MedalConsumableItemId != 0 {
		return 0
	}
	return r.MedalBonus
}

// JapaneseTerms applies only to a validated JP campaign in either region.
func JapaneseTerms(e store.GachaCatalogEntry) (title, note string, cycles int32) {
	r := japaneseById[e.GachaId]
	if !e.JapaneseCampaign || e.BannerAssetName != r.Asset {
		return "", "", 0
	}
	return r.Title, r.Note, r.Cycles
}

// Both the first-run preview and live pickups use the same Global pool.
func (pool *GachaCatalog) japaneseWeapons(element string) []int32 {
	elem, ok := ElementByName(element)
	if !ok {
		return nil
	}
	var ids []int32
	for _, item := range pool.StandardWeaponsByRarity[model.RaritySSRare] {
		if ElementOf(item) == elem {
			ids = append(ids, item.PossessionId)
		}
	}
	slices.Sort(ids)
	return ids
}

// The native JP elemental offers use the same panel as their optional
// Global versions. Keep native scheduling and availability independent.
func (pool *GachaCatalog) regionalFeatured(entries []store.GachaCatalogEntry) {
	picks := map[int32]summonRule{}
	japan := isJapaneseMaster()
	for _, e := range entries {
		id := e.GachaId
		r := japaneseById[id]
		if !e.JapaneseCampaign {
			if !japan || !r.Native || r.Asset != e.BannerAssetName {
				continue
			}
			applyRegionalGuarantee(e, r.Guarantee)
		}
		delete(pool.FeaturedByGacha, id)
		if r.Featured != nil {
			picks[id] = summonRule{Featured: r.Featured}
		}
		if ids := pool.japaneseWeapons(r.Pickup); len(ids) > 0 {
			picks[id] = summonRule{Featured: &ruleFeatured{Weapons: ids}}
		}
	}
	if len(picks) > 0 {
		pool.applyRuleFeatured(picks)
	}
}

// Global's pool can already contain an advertised item. Feature it once,
// without a second copy in the base roll.
func uniqueRegional(items []GachaPoolItem) []GachaPoolItem {
	seen := map[int32]bool{}
	out := items[:0]
	for _, it := range items {
		if !seen[it.PossessionId] {
			out = append(out, it)
			seen[it.PossessionId] = true
		}
	}
	return out
}

// The basic carousel turns a single page onto itself and leaves it blank.
// Give image-only offers examples from their own pool, with no pickup flag.
// A plain offer has no image at all, so show the paired weapon as well.
func (pool *GachaCatalog) regionalPanels(entries []store.GachaCatalogEntry) {
	examples := make(map[int32][]int32)
	for i := range entries {
		e := &entries[i]
		if !e.JapaneseCampaign || e.GachaModeType != model.GachaModeBasic {
			continue
		}
		r := japaneseById[e.GachaId]
		if !r.Plain {
			if len(r.Cards) > 0 {
				examples[e.GachaId] = r.Cards
			}
			continue
		}
		if len(e.PromotionItems) == 1 {
			if w, ok := pool.WeaponById[e.PromotionItems[0].BonusPossessionId]; ok {
				card := toPromoItem(w)
				card.IsTarget = false
				e.PromotionItems = append(e.PromotionItems, card)
			}
		}
	}
	if len(examples) > 0 {
		applyArtCards(entries, examples, pool)
	}
}

func (pool *GachaCatalog) regionalPools(entries []store.GachaCatalogEntry) {
	var kinds map[int32]int32
	for i := range entries {
		e := &entries[i]
		if !e.JapaneseCampaign {
			continue
		}
		bp := pool.BannerPools[e.GachaId]
		r := japaneseById[e.GachaId]
		if bp == nil {
			e.EndDatetime = patcherExpiry
			continue
		}
		for rarity, items := range bp.WeaponsByRarity {
			bp.WeaponsByRarity[rarity] = uniqueRegional(items)
		}
		for rarity, items := range bp.CostumesByRarity {
			bp.CostumesByRarity[rarity] = uniqueRegional(items)
		}
		const four = model.RaritySSRare
		if len(r.Selection) > 0 {
			// A selected lineup is not a rate-up.
			var cs []GachaPoolItem
			for _, cid := range r.Selection {
				if c, ok := pool.CostumeById[cid]; ok && c.RarityType == four && pool.CostumeWeaponMap[cid] != 0 {
					cs = append(cs, c)
				}
			}
			if len(cs) != len(r.Selection) {
				e.EndDatetime = patcherExpiry
				continue
			}
			bp.CostumesByRarity[four] = cs
			if r.PairedWeapon != 0 {
				// The Global master dates some costumes later than their JP debut.
				// Preserve the two advertised 4★ outcomes across the historical cutoff.
				if len(cs) != 1 || pool.CostumeWeaponMap[cs[0].PossessionId] != r.PairedWeapon ||
					r.Featured == nil || len(r.Featured.Weapons) != 1 {
					e.EndDatetime = patcherExpiry
					continue
				}
				weapon, ok := pool.WeaponById[r.Featured.Weapons[0]]
				if !ok || weapon.RarityType != four || weapon.PossessionId == r.PairedWeapon {
					e.EndDatetime = patcherExpiry
					continue
				}
				cs[0].Since, weapon.Since = 0, 0
				bp.WeaponsByRarity[four] = []GachaPoolItem{weapon}
			}
		}
		if len(r.GuaranteedTypes)+len(r.AllFourStarTypes) == 0 {
			continue
		}
		if kinds == nil {
			kinds = map[int32]int32{}
			rows, _ := utils.ReadTable[EntityMWeapon]("m_weapon")
			for _, row := range rows {
				kinds[row.WeaponId] = row.WeaponType
			}
		}
		if r.NoFourStarCostumes {
			// The Water panels explicitly exclude weapons that unlock characters.
			bp.CostumesByRarity[four] = nil
			bp.WeaponsOnlyFour = true
			paired := map[int32]bool{}
			for _, id := range pool.CostumeWeaponMap {
				paired[id] = true
			}
			// Global's launch set has no unpaired 4-star Water 2H weapon.
			// #136 also needs the Machine Axe from the earlier Water offer.
			for _, id := range r.AdditionalWeapons {
				if w, ok := pool.WeaponById[id]; ok && w.RarityType == four && !paired[id] {
					bp.WeaponsByRarity[four] = append(bp.WeaponsByRarity[four], w)
				}
			}
			bp.WeaponsByRarity[four] = uniqueRegional(bp.WeaponsByRarity[four])
			bp.WeaponsByRarity[four] = slices.DeleteFunc(bp.WeaponsByRarity[four], func(it GachaPoolItem) bool { return paired[it.PossessionId] })
		}
		if len(r.GuaranteedTypes) > 0 {
			// Only the last guaranteed slot has this restriction.
			_, element, constrained := strings.Cut(r.Steps[0].Guar, ":")
			attr, known := ElementByName(element)
			for _, it := range bp.WeaponsByRarity[four] {
				if slices.Contains(r.GuaranteedTypes, kinds[it.PossessionId]) &&
					(!constrained || known && ElementOf(it) == attr) {
					bp.FixedWeapons = append(bp.FixedWeapons, it)
				}
			}
			if strings.HasPrefix(r.Steps[0].Guar, "r4any") {
				// The weapon may bring its character.
				for _, it := range bp.CostumesByRarity[four] {
					if slices.Contains(r.GuaranteedTypes, kinds[pool.CostumeWeaponMap[it.PossessionId]]) &&
						(!constrained || known && ElementOf(it) == attr) {
						bp.FixedWeapons = append(bp.FixedWeapons, it)
					}
				}
			}
			for _, kind := range r.GuaranteedTypes {
				if !slices.ContainsFunc(bp.FixedWeapons, func(it GachaPoolItem) bool { return kinds[it.PossessionId] == kind }) {
					e.EndDatetime = patcherExpiry
				}
			}
		}
		if len(r.AllFourStarTypes) > 0 {
			// The Light panels constrain every 4★, without promising one.
			attr, _ := ElementByName(r.Affinity)
			allowed := func(id int32) bool {
				return slices.Contains(r.AllFourStarTypes, kinds[id]) && weaponElement[id] == attr
			}
			ws, cs := bp.WeaponsByRarity[four], bp.CostumesByRarity[four]
			for _, cid := range r.AdditionalCostumes {
				if c, ok := pool.CostumeById[cid]; ok && c.RarityType == four && allowed(pool.CostumeWeaponMap[cid]) {
					cs = append(cs, c)
				}
			}
			bp.WeaponsByRarity[four] = slices.DeleteFunc(uniqueRegional(ws), func(it GachaPoolItem) bool { return !allowed(it.PossessionId) })
			bp.CostumesByRarity[four] = slices.DeleteFunc(uniqueRegional(cs), func(it GachaPoolItem) bool { return !allowed(pool.CostumeWeaponMap[it.PossessionId]) })
			if len(bp.WeaponsByRarity[four]) == 0 || len(bp.CostumesByRarity[four]) == 0 {
				e.EndDatetime = patcherExpiry
			}
		}
	}
}
