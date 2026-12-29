package masterdata

import (
	"log"
	"sort"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// The general pool is what every summon draws besides its own featured items
// (and what the ★★★+ and ★★★★ tickets draw). The original kept it on its
// server, so the game data has no list. Lunar Tear took catalog term 1, the
// Library's launch day: that holds the launch crossover (2B, 9S and A2), the
// limited Mechanical costumes and event costumes, and nothing added later.
//
// Bunker builds it from what the game data does say:
//   - ★4 characters of the regular series: Abstract, Bloody, Bloodless,
//     Fractured, Lacrima and Shadowbound. The official notices say of these
//     that they "will also appear in future summons". The seasonal (Summer,
//     Celebratory, Holy Night, New Year's, Festive), limited (Abyssal,
//     Divine, Mechanical, Intoner, Fabled, Phantasmal, Oathbound) and
//     crossover (Divergent, Alternate, Simulacrum) series stay on their own
//     summons. A costume's series is its emblem (CostumeEmblemAssetId).
//     Abyssal and Divine are limited too, though fan guides list them as
//     regular: every notice from September 2022 on has them under
//     "Limited-Time Characters" and says they "will not appear when using
//     ★★★+ Premium Summon Tickets or ★★★★ Premium Summon Tickets". Earlier
//     Abyssal characters come back on each new Abyssal summon
//     (addReturningAbyssal).
//   - ★3 characters that no event exchange sold, except the NieR:Automata
//     crossover's: the Dissenting series. The others (Guardian and the like)
//     came from events.
//   - Weapons that are no character's: the launch set (term 1), the weapons
//     the regular series' summons offered in their medal exchanges, and the
//     weapons any summon's exchange sold without a character (the general
//     weapons it also listed, an Abyssal or Divine summon's too: its notice
//     calls them "not limited-time weapons"). Event exchange weapons stay
//     out.
//
// Each item joins on its catalog date, so the pool grows with the calendar,
// to the whole end-of-service pool when every date is open (AsOf).
var generalEmblems = map[int32]bool{
	1:  true, // Bloody
	2:  true, // Fractured
	3:  true, // Lacrima
	4:  true, // Bloodless
	5:  true, // Abstract
	16: true, // Shadowbound
}

// The Abyssal series, and its first character whose notice says "Past Abyssal
// weapons will be reappearing in this summons": Abyssal Assassin, September
// 2022. Every Abyssal notice after it says the same; the four before it and
// the Divine notices do not.
const (
	abyssalEmblem         = 14
	firstReturningAbyssal = 33017
)

// summonMedalItemType is the consumable type of summon medals and shards.
const summonMedalItemType = 120

// regularWeaponsFromGlobal are weapons only Global's data shows to be regular:
// the shard exchanges of its character debut summons (Shards 98001 to 98005,
// September 2021) sold them beside Abstract Captain, Fractured Prisoner and
// the others. Japan's debut summons had no exchange, so its data has nothing
// to tell them by.
var regularWeaponsFromGlobal = []int32{
	210101, // Shiny Knuckles
	220041, // Bloodroot Twinblade
	230111, // Three-Wing Staff
	310011, // Phoenix Dagger
	310071, // Type-3 Lance
	320091, // Machine Axe
}

// automataCharacters are 2B, 9S and A2: their costumes came from crossovers.
var automataCharacters = map[int32]bool{1001: true, 1002: true, 1003: true}

// buildGeneralPool sets the standard pools before regional offers select
// their featured weapons.
func (pool *GachaCatalog) buildGeneralPool(entries []store.GachaCatalogEntry) {
	if len(pool.TermById) == 0 {
		return // not from the game data (a test's pool): its standard pools stand
	}
	costumes, err := utils.ReadTable[EntityMCostume]("m_costume")
	if err != nil {
		log.Printf("[GachaPool] general pool off: %v", err)
		return
	}
	emblem := make(map[int32]int32, len(costumes))
	for _, c := range costumes {
		emblem[c.CostumeId] = c.CostumeEmblemAssetId
	}

	// The summons' medals and shards (consumable type 120); any other
	// currency an exchange takes (type 110) is an event's.
	medals := map[int32]bool{}
	if items, err := utils.ReadTable[EntityMConsumableItem]("m_consumable_item"); err == nil {
		for _, it := range items {
			if it.ConsumableItemType == summonMedalItemType {
				medals[it.ConsumableItemId] = true
			}
		}
	}
	for _, e := range entries {
		if e.MedalConsumableItemId != 0 {
			medals[e.MedalConsumableItemId] = true
		}
	}
	for item := range medalRows {
		medals[item] = true
	}
	medalSold, eventSold := map[int32]bool{}, map[int32]bool{} // costume ids, and weapon ids negated
	sold := func(e ShopFeaturedEntry, medal bool) {
		to := eventSold
		if medal {
			to = medalSold
		}
		if e.CostumeId != 0 {
			to[e.CostumeId] = true
		}
		if e.WeaponId != 0 {
			to[-e.WeaponId] = true
		}
	}
	for currency, es := range pool.ShopFeaturedByMedal {
		for _, e := range es {
			sold(e, medals[currency])
		}
	}
	eventOnly := func(key int32) bool { return eventSold[key] && !medalSold[key] }

	// An event costume has no series and only an event exchange sold it
	// (Celebratory Werebeast, the Guardian ★3s).
	pool.eventCostumes = map[int32]bool{}
	for id := range pool.CostumeById {
		if emblem[id] == 0 && eventOnly(id) {
			pool.eventCostumes[id] = true
		}
	}

	since := pool.catalogDates()

	pool.applyCountdownSeries(entries, emblem, since)

	general := map[int32]bool{}
	costumesBy := map[int32][]GachaPoolItem{}
	for id, c := range pool.CostumeById {
		start, dated := since[int64(id)]
		if !dated {
			continue
		}
		switch c.RarityType {
		case model.RaritySSRare:
			if !generalEmblems[emblem[id]] || pool.eventCostumes[id] {
				continue
			}
		case model.RaritySRare:
			if emblem[id] != 0 || eventSold[id] || automataCharacters[c.CharacterId] {
				continue
			}
		default:
			continue
		}
		general[id] = true
		c.Since = start
		costumesBy[c.RarityType] = append(costumesBy[c.RarityType], c)
	}

	paired := map[int32]bool{}
	for _, wid := range pool.CostumeWeaponMap {
		paired[wid] = true
	}
	drawable := map[int32]GachaPoolItem{} // not restricted (WeaponsByRarity)
	for _, items := range pool.WeaponsByRarity {
		for _, w := range items {
			drawable[w.PossessionId] = w
		}
	}
	weaponIds := map[int32]bool{}
	for id := range drawable {
		start, dated := since[-int64(id)]
		if dated && start == 0 && !paired[id] && !eventOnly(-id) {
			weaponIds[id] = true
		}
	}
	for _, id := range regularWeaponsFromGlobal {
		if _, ok := drawable[id]; ok && !paired[id] {
			weaponIds[id] = true
		}
	}
	for currency, es := range pool.ShopFeaturedByMedal {
		if !medals[currency] {
			continue
		}
		for _, e := range es {
			if _, ok := drawable[e.WeaponId]; ok && e.CostumeId == 0 && e.WeaponId != 0 && !paired[e.WeaponId] {
				weaponIds[e.WeaponId] = true // sold on its own: a general weapon
			}
		}
		regular, has := true, false
		for _, e := range es {
			if e.CostumeId != 0 {
				has = true
				regular = regular && general[e.CostumeId]
			}
		}
		if !has || !regular {
			continue
		}
		for _, e := range es {
			if _, ok := drawable[e.WeaponId]; ok && e.WeaponId != 0 && !paired[e.WeaponId] {
				weaponIds[e.WeaponId] = true
			}
		}
	}
	weaponsBy := map[int32][]GachaPoolItem{}
	for id := range weaponIds {
		w := drawable[id]
		w.Since = since[-int64(id)]
		weaponsBy[w.RarityType] = append(weaponsBy[w.RarityType], w)
	}
	for _, m := range []map[int32][]GachaPoolItem{costumesBy, weaponsBy} {
		for _, items := range m {
			sort.Slice(items, func(a, b int) bool { return items[a].PossessionId < items[b].PossessionId })
		}
	}
	pool.StandardCostumesByRarity = costumesBy
	pool.StandardWeaponsByRarity = weaponsBy
	log.Printf("[GachaPool] general pool: %d ★4 and %d ★3 characters, %d weapons",
		len(costumesBy[model.RaritySSRare]), len(costumesBy[model.RaritySRare]), len(weaponIds))
}

// catalogDates is when each item joined the catalog, costumes by id and
// weapons by id negated. Term 1 is launch day: always in.
func (pool *GachaCatalog) catalogDates() map[int64]int64 {
	since := map[int64]int64{}
	for _, t := range pool.TermById {
		start := t.StartDatetime
		if t.TermId == StandardPoolTermId {
			start = 0
		}
		for _, c := range t.Costumes {
			since[int64(c.PossessionId)] = start
		}
		for _, w := range t.Weapons {
			since[-int64(w.PossessionId)] = start
		}
	}
	return since
}

// addReturningAbyssal puts the earlier Abyssal characters into each new
// Abyssal summon, as its notice says: off the pickup, at the odds of the
// summon's other ★4 characters (the original gave them more; by how much is
// not known). A new Abyssal summon is one whose featured ★4 characters are
// all Abyssal and that has no fixed lineup; the reruns and guaranteed summons
// have one (onlyLineups). The paid multi-step summons are left alone: there
// the earlier characters came on step 1 only.
func (pool *GachaCatalog) addReturningAbyssal(entries []store.GachaCatalogEntry) {
	costumes, err := utils.ReadTable[EntityMCostume]("m_costume")
	if err != nil || len(pool.TermById) == 0 {
		return
	}
	since := pool.catalogDates()
	from, ok := since[firstReturningAbyssal]
	if !ok {
		return
	}
	var abyssal []GachaPoolItem
	isAbyssal := map[int32]bool{}
	for _, row := range costumes {
		c, known := pool.CostumeById[row.CostumeId]
		start, dated := since[int64(row.CostumeId)]
		if row.CostumeEmblemAssetId != abyssalEmblem || !known || !dated || c.RarityType != model.RaritySSRare ||
			pool.CostumeWeaponMap[row.CostumeId] == 0 || pool.eventCostumes[row.CostumeId] {
			continue
		}
		c.Since = start
		abyssal = append(abyssal, c)
		isAbyssal[row.CostumeId] = true
	}
	sort.Slice(abyssal, func(a, b int) bool { return abyssal[a].PossessionId < abyssal[b].PossessionId })
	for _, e := range entries {
		bp := pool.BannerPools[e.GachaId]
		if bp == nil || onlyLineups[e.GachaId] || (e.MaxStepNumber > 0 && !abyssalStepOne(e)) || e.JapaneseCampaign || e.JapanesePreview {
			continue
		}
		newest, all := int64(-1), true
		for _, c := range pool.FeaturedByGacha[e.GachaId].Costumes {
			if c.RarityType != model.RaritySSRare {
				continue
			}
			all = all && isAbyssal[c.PossessionId]
			newest = max(newest, since[int64(c.PossessionId)])
		}
		if !all || newest < from {
			continue
		}
		have := map[int32]bool{}
		for _, c := range bp.CostumesByRarity[model.RaritySSRare] {
			have[c.PossessionId] = true
		}
		tier := append([]GachaPoolItem(nil), bp.CostumesByRarity[model.RaritySSRare]...)
		for _, c := range abyssal {
			if c.Since < newest && !have[c.PossessionId] {
				tier = append(tier, c)
			}
		}
		bp.CostumesByRarity[model.RaritySSRare] = tier
	}
}

// abyssalStepOne is whether a multi-step summon guarantees an Abyssal
// character on a step: "Previously released Abyssal characters can only
// appear in Step 1" (notice 1243 and the later ones). The other steps make
// every ★4 a featured one, so the shared pool gives the earlier characters
// on that step alone.
func abyssalStepOne(e store.GachaCatalogEntry) bool {
	for _, p := range e.PricePhases {
		if phaseRules[p.PhaseId].Guar == "set10:abyssal" {
			return true
		}
	}
	return false
}

// Filter every featured lineup, including the regional overrides. The draw
// builder already skips paired weapons. Do the same before creating cards
// and the Content index, including weapons paired to a different costume.
func (pool *GachaCatalog) dropEventCostumes() {
	dropped := 0
	for id, fs := range pool.FeaturedByGacha {
		kept := fs.Costumes[:0:0]
		for _, c := range fs.Costumes {
			if pool.eventCostumes[c.PossessionId] {
				dropped++
				continue
			}
			kept = append(kept, c)
		}
		fs.Costumes = kept
		weapons := fs.Weapons[:0:0]
		for _, w := range fs.Weapons {
			if !pool.IsCharacterWeapon(w.PossessionId) {
				weapons = append(weapons, w)
			}
		}
		fs.Weapons = weapons
		pool.FeaturedByGacha[id] = fs
	}
	log.Printf("[GachaPool] %d event costumes left out of featured lineups", dropped)
}

// IsCharacterWeapon is whether a weapon is a character's: it comes with its
// costume and never on its own.
func (pool *GachaCatalog) IsCharacterWeapon(id int32) bool {
	if pool.characterWeapons == nil {
		pool.characterWeapons = map[int32]bool{}
		for _, wid := range pool.CostumeWeaponMap {
			pool.characterWeapons[wid] = true
		}
	}
	return pool.characterWeapons[id]
}

// GeneralPoolTime is the original date the calendar stands at now: what the
// general pool has grown to. Catalog dates do not move with the calendar.
func GeneralPoolTime() int64 {
	return gametime.NowMillis() - gametime.CalendarOffset()
}

// AsOf is the pool without the general pool's items that join after t.
func (bp *BannerPool) AsOf(t int64) *BannerPool {
	if bp == nil {
		return nil
	}
	later := func(m map[int32][]GachaPoolItem) bool {
		for _, items := range m {
			for _, it := range items {
				if it.Since > t {
					return true
				}
			}
		}
		return false
	}
	if !later(bp.CostumesByRarity) && !later(bp.WeaponsByRarity) {
		return bp
	}
	upTo := func(m map[int32][]GachaPoolItem) map[int32][]GachaPoolItem {
		out := make(map[int32][]GachaPoolItem, len(m))
		for r, items := range m {
			for _, it := range items {
				if it.Since <= t {
					out[r] = append(out[r], it)
				}
			}
		}
		return out
	}
	cp := *bp
	cp.CostumesByRarity = upTo(bp.CostumesByRarity)
	cp.WeaponsByRarity = upTo(bp.WeaponsByRarity)
	return &cp
}
