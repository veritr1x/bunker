package masterdata

import (
	"maps"
	"slices"
	"sort"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Match the JP home row to the price rule before assigning a calendar
// window. Some IDs are also used by Global on different dates.
var datedJPSummons = map[int32]string{
	194: "limited_194", 415: "limited_415", 456: "limited_456", 457: "limited_457",
	486: "limited_486", 494: "limited_494", 506: "limited_506",
	534: "limited_534", 554: "limited_554", 576: "limited_576",
	586: "limited_586", 587: "limited_587", 595: "limited_595", 596: "limited_596",
	600: "limited_600", 601: "limited_601", 602: "limited_602",
	603: "limited_603", 604: "limited_604", 605: "limited_605",
	609: "limited_609", 610: "limited_610",
	514001: "step_up_514001", 519001: "step_up_519001", 522001: "step_up_522001",
	525001: "step_up_525001", 527001: "step_up_527001", 533001: "step_up_533001",
	534001: "step_up_534001", 539001: "step_up_539001", 576001: "step_up_576001",
}

func matchesDatedJPSummon(id int32, asset string) bool {
	return asset != "" && datedJPSummons[id] == asset
}

func jpSupport(id int32, asset string) bool {
	switch id {
	case 506, 9505061, 9505062:
		return asset == "limited_506"
	case 507, 9505071, 9505072:
		return asset == "limited_507"
	}
	return false
}

func IsDatedJPSummon(e store.GachaCatalogEntry) bool {
	return (e.JapanTerms || gametime.JapaneseCalendar()) && e.PoolThrough > 0 &&
		(matchesDatedJPSummon(e.GachaId, e.BannerAssetName) || jpSupport(e.GachaId, e.BannerAssetName) ||
			(e.GachaId == 501001 && e.BannerAssetName == "step_up_501001") || (e.GachaId == 511001 && e.BannerAssetName == "step_up_511001"))
}

func (file *summonRulesFile) prepareDatedJPSummons() {
	rows, err := utils.ReadTable[EntityMMomBanner]("m_mom_banner")
	if err != nil {
		return
	}
	offset := gametime.CalendarOffset()
	file.matchDatedJPSummons(rows, offset)
	if medals, err := utils.ReadTable[EntityMGachaMedal]("m_gacha_medal"); err == nil {
		file.restoreJPWeeks(medals, shopOpensByPrice(), offset)
	}
}

func (file *summonRulesFile) matchDatedJPSummons(rows []EntityMMomBanner, offset int64) {
	homes := map[int32]EntityMMomBanner{}
	for _, b := range rows {
		if b.DestinationDomainType == model.MomBannerDomainGacha &&
			b.BannerAssetName != "" &&
			(datedJPSummons[b.DestinationDomainId] == "" || matchesDatedJPSummon(b.DestinationDomainId, b.BannerAssetName)) &&
			b.StartDatetime-offset >= gametime.JapanLaunch && b.EndDatetime-offset < afterService && b.StartDatetime < b.EndDatetime {
			homes[b.DestinationDomainId] = b
		}
	}
	file.restoreJPHomes(homes, offset)
	file.applyJPHomeRules(homes, offset)
}

// The preset replaces all dates in its master. Use the JP first appearance
// for the pool there, and only accept a matched live row in Calendar.
func (file *summonRulesFile) applyJPHomeRules(homes map[int32]EntityMMomBanner, offset int64) {
	for i := range file.New {
		n := &file.New[i]
		if !matchesDatedJPSummon(n.Id, n.Asset) || len(n.Steps) == 0 {
			continue
		}
		if homes == nil {
			if n.JPHomeStart < gametime.JapanLaunch || n.JPHomeStart >= afterService {
				continue
			}
			n.PoolThrough, n.jpTerms, n.Notice = n.JPHomeStart, true, 0
		} else {
			b, ok := homes[n.Id]
			if !ok || n.Asset != b.BannerAssetName {
				continue
			}
			// The installed rows are already shifted. Pricing adds the offset once.
			// The JP home only advertises the first three days of #506.
			// Its medal inventory supplies the handover to the next pool.
			if n.Id != 506 || n.JPStart != b.StartDatetime-offset || n.JPEnd <= n.JPStart {
				n.JPStart, n.JPEnd = b.StartDatetime-offset, b.EndDatetime-offset
			}
			n.PoolAtStart = true
		}
		n.Steps = slices.Clone(n.Steps)
		for j := range n.Steps {
			p := &n.Steps[j]
			if p.Daily {
				n.japanDaily = true
			} else if p.Limit > 0 && p.Step == 0 {
				p.Total = true
			}
			if p.Guar == "set_unowned" {
				p.Guar = "set_unowned_equal"
			}
		}
		r := file.Rules[n.Id]
		switch n.Id {
		case 194:
			// JP notice HzWiFAc9cJs at 0:05–0:18. The seven visible
			// pickups include Fractured Traveler. Bloody Traveler is
			// pictured on the panel but has no confirmed rate boost.
			n.PoolThrough = 1655737199999 // June 20, 2022, end of day JST
			r.Featured = &ruleFeatured{Src: "notice HzWiFAc9cJs", Costumes: []int32{
				31008, 31010, 31014, 31015, 32008, 32012, 32014,
			}}
		case 534:
			// The August 1–3 home placement ended before the draw itself
			// (JP draw screen, O4JT6IVkhnw at 4:09).
			if n.JPStart == 1690815600000 {
				n.JPEnd = 1694397599000 // September 11, 2023 at 10:59:59 JST
			}
			r.Featured = &ruleFeatured{None: true}
		case 554:
			// The free DQX ten shares the date, all three banner characters
			// and shard exchange 8205 with the regular DQX draw.
			n.Lineup = 566
		case 514001:
			// JP notice SHcItU0XBwA at 0:16–0:32. Step 4 can be completed
			// four times. The notice names six characters and five weapons.
			r.Loops = 4
			r.Featured = &ruleFeatured{Costumes: []int32{31009, 35009, 31010, 34016, 33009, 33003},
				Weapons: []int32{330181, 310271, 310011, 340311, 320261}}
			for j := range n.Steps {
				step := &n.Steps[j]
				step.costumesOnlyFour = step.Step == 4
			}
		case 519001:
			// The JP notice (nRRuQEtHLsw, 0:04) specifies Rush or Leap.
			// These regular costumes match those abilities in the May 13
			// master (20220513151003). No pickup bonus applies.
			selection := []int32{
				31008, 31009, 31010, 31014, 31015, 32008, 32012, 32014,
				33009, 33010, 33011, 33012, 33014, 34015, 34016, 34022,
				34023, 35009, 35011, 35013, 35014,
			}
			r.Loops = 1
			r.Featured = &ruleFeatured{Only: true, Costumes: selection}
			for j := range n.Steps {
				step := &n.Steps[j]
				switch step.Step {
				case 1:
					step.Guar = "r4" // standalone or with a character
				case 3:
					step.Set = selection
					step.costumesOnlyFour = true
				}
			}
		case 522001, 527001, 533001:
			// One pass through the three paid steps. The first guarantee
			// gives a four-star weapon, including ones with a costume.
			r.Loops = 1
			if n.Id == 527001 {
				// Same window and rewards as notice 702. Use its release
				// cutoff of July 20, 2022 PST even when the loop shifts.
				n.PoolThrough = 1658390399999
			}
			if n.Id != 533001 {
				r.Featured = &ruleFeatured{None: true}
			}
			for j := range n.Steps {
				step := &n.Steps[j]
				switch step.Step {
				case 1:
					step.Guar = "r4"
				case 3:
					// The June panel guarantees only the final slot.
					// September and Dusk exclude standalone four-stars
					// throughout step 3 (notice 702 and the JP Dusk panel).
					step.costumesOnlyFour = n.Id != 522001
				}
			}
		case 525001:
			r.Loops = 1
			r.Featured = &ruleFeatured{None: true}
		case 539001:
			// Corrected notice: regular releases through October 21, 2022 JST.
			n.PoolThrough = 1666364399999
			r.Featured = &ruleFeatured{None: true}
			r.Loops = 1
		case 576001:
			// A simultaneous release is not a pickup on these five steps.
			r.Featured = &ruleFeatured{None: true}
			r.Loops = 1
		case 534001:
			r.Loops = 0
		}
		file.Rules[n.Id] = r
	}
}

// ForPhase applies a step-only restriction to a copy. Other steps, the
// rates page and concurrent draws share the original banner pool.
func (bp *BannerPool) ForPhase(rule PhaseRule) *BannerPool {
	if bp == nil || (!rule.CostumesOnlyFour && len(rule.fourStarCostumes) == 0) {
		return bp
	}
	step := *bp
	step.CostumesOnlyFour = step.CostumesOnlyFour || rule.CostumesOnlyFour
	if len(rule.fourStarCostumes) > 0 {
		// Start with the dated pool so a later Rush costume cannot enter an earlier offer.
		step.CostumesByRarity = maps.Clone(bp.CostumesByRarity)
		var eligible []GachaPoolItem
		for _, it := range bp.CostumesByRarity[model.RaritySSRare] {
			if slices.Contains(rule.fourStarCostumes, it.PossessionId) {
				eligible = append(eligible, it)
			}
		}
		step.CostumesByRarity[model.RaritySSRare] = eligible
	}
	return &step
}

// CostumeEmblemAssetId, independent of the player's language. The first
// two offers also have explicit lineups in summon_rules.json.
var countdownSeries = map[int32]int32{
	456: 1, 457: 2, // Bloody, Fractured
	600: 6, 601: 7, 602: 14, 603: 21, // Summer, Celebratory, Abyssal, Festive
	604: 19, 605: 11, 609: 12, // Divine, Yuletide, New Year's
}

// Notice 1592 covers the same eight volumes on Global. The two earlier New
// Year offers have their own explicit Global rules (notice 903).
func usesCountdownSeries(e store.GachaCatalogEntry) bool {
	if e.GachaId == 456 || e.GachaId == 457 {
		return IsDatedJPSummon(e)
	}
	return (countdownSeries[e.GachaId] != 0 || e.GachaId == 610) &&
		e.PoolThrough > 0 && matchesDatedJPSummon(e.GachaId, e.BannerAssetName)
}

// Seasonal series are absent from the regular pool. Use the dated costume
// catalog, excluding exchange costumes and outfits without a paired weapon.
func (pool *GachaCatalog) applyCountdownSeries(entries []store.GachaCatalogEntry, emblem map[int32]int32, since map[int64]int64) {
	var combined []GachaPoolItem
	var finale bool
	for _, e := range entries {
		series := countdownSeries[e.GachaId]
		if !usesCountdownSeries(e) {
			continue
		}
		if e.GachaId == 610 {
			finale = true
			continue
		}
		var lineup []GachaPoolItem
		for id, c := range pool.CostumeById {
			start, dated := since[int64(id)]
			if dated && start <= e.PoolThrough && c.RarityType == model.RaritySSRare &&
				pool.CostumeWeaponMap[id] != 0 && !pool.eventCostumes[id] && emblem[id] == series {
				c.Since = start
				lineup = append(lineup, c)
			}
		}
		sort.Slice(lineup, func(i, j int) bool { return lineup[i].PossessionId < lineup[j].PossessionId })
		pool.FeaturedByGacha[e.GachaId] = FeaturedSet{Costumes: lineup}
		if e.GachaId >= 600 {
			combined = append(combined, lineup...)
		}
	}
	if finale {
		// The prior seven weeks only. Three Festive outfits debuted after
		// their week and would leak into a new query at the finale date.
		sort.Slice(combined, func(i, j int) bool { return combined[i].PossessionId < combined[j].PossessionId })
		pool.FeaturedByGacha[610] = FeaturedSet{Costumes: combined}
	}
}

func (pool *GachaCatalog) restrictDatedJPSummons(entries []store.GachaCatalogEntry) {
	for _, e := range entries {
		bp := pool.BannerPools[e.GachaId]
		if bp == nil {
			continue
		}
		if usesCountdownSeries(e) {
			// No pickup boost. Only the four-star character band changes.
			bp.CostumesByRarity[model.RaritySSRare] = pool.FeaturedByGacha[e.GachaId].Costumes
			bp.Featured = nil
			continue
		}
		// Notices 1142, 1300 and 1620 name each Healer & Support
		// selection. Notices 659 and 723 likewise restrict all four-star
		// results on the Dusk and Monthly multi-steps in both regions.
		support := jpSupport(e.GachaId, e.BannerAssetName)
		restricted := support || e.GachaId == 533001 || e.GachaId == 534001
		if !IsDatedJPSummon(e) && !restricted {
			continue
		}
		switch e.GachaId {
		case 514001:
			bp.ArenaPickups = true
		case 519001:
			bp.Featured = nil // eligibility alone does not grant a pickup boost
		}
		if restricted {
			// The same restriction applies to ordinary and guaranteed slots.
			var costumes, weapons []GachaPoolItem
			for _, it := range bp.Featured {
				if it.RarityType != model.RaritySSRare {
					continue
				}
				if it.PossessionType == int32(model.PossessionTypeCostume) {
					costumes = append(costumes, it)
				} else if it.PossessionType == int32(model.PossessionTypeWeapon) {
					weapons = append(weapons, it)
				}
			}
			bp.CostumesByRarity[model.RaritySSRare] = costumes
			bp.WeaponsByRarity[model.RaritySSRare] = weapons
			if support || e.GachaId == 533001 {
				// Notice 659 names five paired and twelve standalone
				// Barrier weapons. The JP panel specifies no pickup bonus.
				bp.Featured = nil
			}
			// Dreamless Dark and Si’F-06scar are both paired. Roll their
			// costumes so that each weapon and owner arrive together.
			bp.CostumesOnlyFour = len(weapons) == 0 && len(costumes) != 0
		}
	}
}

// jpDreamStock is the gem stock on the JP Mama's Dream screens, largest prize
// first (3_1fc5L1xtE, 2 September 2023; _pAGpmygXLg, 29 December 2023;
// 9ABKv3frPl4, 18 February 2024). It is about five times Global's.
var jpDreamStock = map[int32][]int32{
	200001: {3, 30, 500, 3000, 5000},
	200002: {3, 30, 500, 3000, 30000},
	200003: {3, 30, 300, 3000, 30000}, // third prize is 300 here
}

// jpDreamPrizes puts the JP stock in a Mama's Dream box. A gem prize is drawn
// by how many are left, so the unlimited prizes weigh five times as much too:
// the screens show the stock, not the odds, and the odds stay as they were.
func jpDreamPrizes(id int32, prizes []Prize) []Prize {
	stock := jpDreamStock[id]
	if stock == nil {
		return prizes
	}
	prizes = slices.Clone(prizes)
	k := 0
	for i := range prizes {
		if p := &prizes[i]; p.Stock == 0 {
			p.Weight *= 5
		} else if k < len(stock) {
			p.Stock = stock[k]
			k++
		}
	}
	return prizes
}

// Keep a single draw destination per home. Global gave these campaigns
// different IDs. Copy the price and pickup rules, never the Global window.
var jpHomeIDs = map[int32]int32{9002: 84, 9000016: 501001, 9000086: 511001}

func (file *summonRulesFile) restoreJPHomes(homes map[int32]EntityMMomBanner, offset int64) {
	for i := range file.New {
		n := &file.New[i]
		id := n.Id
		switch id {
		case 186, 405, 200001, 200002, 200003:
		default:
			id = jpHomeIDs[id]
			if id == 0 {
				continue
			}
		}
		b, ok := homes[id]
		if !ok || n.Asset != b.BannerAssetName || len(n.Steps) == 0 {
			continue
		}
		if n.Id != id {
			file.Rules[id] = file.Rules[n.Id]
			if cards, ok := file.ArtCards[n.Id]; ok {
				file.ArtCards[id] = cards
			}
			n.Id = id
		}
		n.JPStart, n.JPEnd = b.StartDatetime-offset, b.EndDatetime-offset
		n.PoolAtStart = len(n.Prizes) == 0
		n.Prizes = jpDreamPrizes(id, n.Prizes)
		switch id {
		case 501001:
			// JP Black Friday panels 1–5 specify paid prices and Rush (躍進).
			// Only the fourth step restricts every four-star character roll.
			// Rush outfits in the regular JP pool at the November 2021 cutoff.
			rush := []int32{31008, 31009, 31010, 32008, 33009, 33010, 34015, 34016, 35009}
			file.Rules[id] = summonRule{Featured: &ruleFeatured{None: true}}
			n.Steps = []ruleStep{
				{Step: 1, Cur: "paid", Price: 1500, Draws: 10},
				{Step: 2, Cur: "paid", Price: 3000, Draws: 10, Rate: 2},
				{Step: 3, Cur: "paid", Price: 3000, Draws: 10, Guar: "r4"},
				{Step: 4, Cur: "paid", Price: 3000, Draws: 10, Rate: 2, fourStarCostumes: rush},
				{Step: 5, Cur: "paid", Price: 3000, Draws: 10, Guar: "set10", Set: rush},
			}
		case 511001:
			// The five JP anniversary panels name the elements in this order.
			file.Rules[id] = summonRule{Loops: 1, Featured: &ruleFeatured{None: true}}
			elements := []string{"fire", "wind", "dark", "water", "light"}
			n.Steps = slices.Clone(n.Steps)
			for k := range n.Steps {
				s := &n.Steps[k]
				if s.Step >= 1 && int(s.Step) <= len(elements) {
					s.Guar = "r4any:" + elements[s.Step-1]
					s.Rate = 2
				}
			}
		case 84:
			file.Rules[id] = summonRule{Featured: &ruleFeatured{None: true}}
			n.Steps = slices.Clone(n.Steps)
			// Ten uses of the bonus, not ten more after each daily reset.
			for j := range n.Steps {
				if n.Steps[j].Limit > 0 {
					n.Steps[j].Total = true
				}
			}
		}
	}
	// Content Select still requires an explicit selection outside Calendar.
	for _, c := range japaneseRules {
		if c.ArchiveHome == 0 {
			continue
		}
		b := homes[c.Id]
		if !matchesHome(b, japaneseOffer{Home: c.ArchiveHome, Id: c.Id, Asset: c.Asset}) {
			continue
		}
		n := c.newSummon
		n.JPStart, n.JPEnd = b.StartDatetime-offset, b.EndDatetime-offset
		n.PoolAtStart, n.regional = true, true
		n.Steps = slices.Clone(c.Steps)
		for _, s := range n.Steps {
			n.japanDaily = n.japanDaily || s.Daily
		}
		if c.Cycles > 0 {
			rule := file.Rules[n.Id]
			rule.Loops = c.Cycles
			file.Rules[n.Id] = rule
		}
		file.New = append(file.New, n)
	}
}

// The regular Content master widens the shop, so use the original JP
// dates there as the pool cutoff. Calendar derives them from the exchange.
func (file *summonRulesFile) addWeeklyD(start, end int64) {
	const id = 10016
	// Weekly D guarantees Fio or Levania on a four-star costume,
	// without a pickup bonus. Shop 8064 names the six costumes.
	file.Rules[id] = summonRule{Featured: &ruleFeatured{Only: true, Costumes: []int32{35014, 32003, 34001, 35013, 31008, 35006}}}
	file.New = append(file.New, newSummon{Id: id, Asset: "limited_10016", Medal: 8063,
		Start: start, End: end, JPStart: start, JPEnd: end, PoolAtStart: true,
		Steps: []ruleStep{{Cur: "gems", Draws: 1, Price: 300}, {Cur: "gems", Draws: 10, Price: 3000, Guar: "r3w"}}})
}

// The JP shops date these three weekly draws independently of the home ads.
// Use the reruns' own shards and the same two-day grace period as the other
// weekly summons. A parked or missing exchange cannot create a draw.
func (file *summonRulesFile) restoreJPWeeks(medals []EntityMGachaMedal, opens map[int32]int64, offset int64) {
	for _, medal := range medals {
		id := medal.ShopTransitionGachaId
		if id != 10016 && id != 10107 && id != 10108 {
			continue
		}
		start := opens[medal.ConsumableItemId] - offset
		end := medal.AutoConvertDatetime - rerunEndBeforeConvert - offset
		if start < gametime.JapanLaunch || end <= start || end >= afterService {
			continue
		}
		if id == 10016 && medal.ConsumableItemId == 8063 {
			file.addWeeklyD(start, end)
			continue
		}
		for i := range file.New {
			n := &file.New[i]
			if n.Id == id && n.Medal == medal.ConsumableItemId && n.Lineup == id-13 {
				n.JPStart, n.JPEnd, n.PoolAtStart = start, end, true
			}
		}
	}
}
