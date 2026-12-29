package masterdata

import (
	_ "embed"
	"encoding/json"
	"log"
	"slices"
	"sort"
	"strings"

	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Japan's first limited summons (March to June 2021: gacha 8, 11, 30, 31,
// 34, 36, 38 and 40) ran before summons had medals. Their home banners are in
// the final Japanese master data with their dates, but LoadGachaCatalog offers
// a banner without a medal only as a special summon, so they were left out.
// Each starts with a catalog term of its own (the featured units
// BuildFeaturedFromTerms gives it), which tells a real summon from a
// placeholder row (22 and 32 open and close at the same moment). They cost
// the default premium prices, which Japanese guides give for that time (300
// gems a draw, 3,000 for ten with a 3-star weapon last); no notice gives a
// summon's own. They had no ceiling: Japan's began with the swimsuit summons
// of 30 June 2021, so none is offered, and their paid twins (12 and 35 to 41,
// which take their pair's) have none either. The summons before 31 March 2021
// have no banner row in any master data file: japaneseLaunchPeriod lists
// them.
func addJapaneseLaunchSummons(entries []store.GachaCatalogEntry) []store.GachaCatalogEntry {
	if !isJapaneseMaster() {
		return entries
	}
	banners, err := utils.ReadTable[EntityMMomBanner]("m_mom_banner")
	if err != nil {
		return entries
	}
	terms, err := utils.ReadTable[EntityMCatalogTerm]("m_catalog_term")
	if err != nil {
		return entries
	}
	// The calendar moves the banners' dates, never the catalog terms'.
	entries = japaneseLaunchSummons(entries, banners, terms, gametime.CalendarOffset())
	if japaneseTimeline() {
		entries = japaneseLaunchPeriodSummons(entries, gametime.CalendarOffset())
	}
	return entries
}

// japaneseLaunchPeriod lists Japan's summons from launch to 31 March 2021,
// and Lars' and Golden Week's of April.
// No master data file has a row for them: until late April 2021 Japan's
// master data had no m_mom_banner or summon tables at all, so their gacha ids
// are unknown. Each has its art in the client (ui/gacha/ja/limited_01 to
// limited_04 and limited_14, the Japanese logos naming them) and its dates
// from guides and notices; the ids are the ones the Japanese campaigns give
// the same art (japanese_campaigns.json), or follow them. 03 and 04 start
// with their own catalog terms (1020 and 2030), which give their featured
// units; 01 and 02 start with launch's, so summon_rules.json names theirs.
// With the calendar off the Japanese campaigns offer this art instead.
//
//go:embed japanese_launch.json
var japaneseLaunchJSON []byte

type launchSummon struct {
	Id         int32
	Asset      string
	Start, End int64
	Sort       int32
	Free       bool
}

var japaneseLaunchPeriod = func() []launchSummon {
	var rows []launchSummon
	if err := json.Unmarshal(japaneseLaunchJSON, &rows); err != nil {
		panic(err)
	}
	return rows
}()

// japaneseBannerArt stands in for home banner art the client lacks: the
// client has no limited_11, and summon 11 (形而上の少女, Fio, 20 to 30 April
// 2021) showed limited_05's art, as a player's video of 29 April 2021 shows
// (YouTube qGiS62FtyKA). limited_05 has no appeal panels: Bunker adds
// the one its recordings show, with Fio's card.
var japaneseBannerArt = map[string]struct {
	asset string
	cards []int32
}{
	"limited_11": {"limited_05", []int32{32003}},
}

// japaneseLaunchPeriodSummons adds japaneseLaunchPeriod on Japan's timeline,
// its dates moved by offset to the calendar's loop.
func japaneseLaunchPeriodSummons(entries []store.GachaCatalogEntry, offset int64) []store.GachaCatalogEntry {
	have := make(map[int32]bool, len(entries))
	for _, e := range entries {
		have[e.GachaId] = true
	}
	for _, s := range japaneseLaunchPeriod {
		if have[s.Id] {
			continue
		}
		phases := buildPremiumBasicPricePhases(s.Id)
		if s.Free {
			phases = nil
		}
		entries = append(entries, store.GachaCatalogEntry{
			GachaId:             s.Id,
			GachaLabelType:      model.GachaLabelPremium,
			GachaModeType:       model.GachaModeBasic,
			GachaAutoResetType:  model.GachaAutoResetNone,
			IsUserGachaUnlock:   true,
			StartDatetime:       s.Start + offset,
			EndDatetime:         s.End + offset,
			GachaDecorationType: model.GachaDecorationFestival,
			SortOrder:           s.Sort,
			BannerAssetName:     s.Asset,
			GroupId:             s.Id,
			UnlockConditionType: model.GachaUnlockNone,
			PricePhases:         phases,
		})
	}
	return entries
}

func japaneseLaunchSummons(entries []store.GachaCatalogEntry, banners []EntityMMomBanner, terms []EntityMCatalogTerm, offset int64) []store.GachaCatalogEntry {
	termStarts := map[int64]bool{}
	for _, t := range terms {
		if t.CatalogTermId != StandardPoolTermId {
			termStarts[t.StartDatetime] = true
		}
	}
	have := make(map[int32]bool, len(entries))
	for _, e := range entries {
		have[e.GachaId] = true
	}
	banners = append([]EntityMMomBanner(nil), banners...)
	sort.SliceStable(banners, func(i, j int) bool { return banners[i].StartDatetime < banners[j].StartDatetime })
	// Keep a closed pre-medal home in the picker with its expired end.
	// Exclude placeholders and homes 3 and 18, already selectable through
	// regional summons 9100005 and 9100030 when the calendar is off.
	preMedal := map[int32]int32{6: 8, 20: 31, 27: 34, 35: 36, 38: 38, 62: 40}
	added := 0
	for _, b := range banners {
		id := b.DestinationDomainId
		closed := offset == 0 && b.EndDatetime == patcherExpiry && id > 0 && preMedal[b.MomBannerId] == id
		if b.DestinationDomainType != model.MomBannerDomainGacha || have[id] ||
			!strings.HasPrefix(b.BannerAssetName, model.BannerPrefixLimited) ||
			(!closed && b.EndDatetime <= b.StartDatetime) || b.StartDatetime >= parkedBannerStart || !termStarts[b.StartDatetime-offset] {
			continue
		}
		have[id] = true
		e := store.GachaCatalogEntry{
			GachaId:             id,
			GachaLabelType:      model.GachaLabelPremium,
			GachaModeType:       model.GachaModeBasic,
			GachaAutoResetType:  model.GachaAutoResetNone,
			IsUserGachaUnlock:   true,
			StartDatetime:       b.StartDatetime,
			EndDatetime:         b.EndDatetime,
			GachaDecorationType: model.GachaDecorationFestival,
			SortOrder:           b.SortOrderDesc,
			BannerAssetName:     b.BannerAssetName,
			GroupId:             id,
			UnlockConditionType: model.GachaUnlockNone,
			PricePhases:         buildPremiumBasicPricePhases(id),
		}
		if art, ok := japaneseBannerArt[b.BannerAssetName]; ok {
			e.BannerAssetName, e.GachaDecorationType = art.asset, panelDecoration(art.asset)
			plainSummons[id], bannerCards[id] = true, art.cards
		}
		entries = append(entries, e)
		added++
	}
	if added > 0 {
		log.Printf("summon rules: %d Japanese summons from before medals", added)
	}
	return entries
}

// prepareJapanSummons runs before both catalog pricing and pool assembly.
// A patched Japanese install has a different set of home IDs from Global.
// Leave the pristine catalog and legacy Global replays on their old rules.
func (file *summonRulesFile) prepareJapanSummons() {
	for i := range file.New {
		n := &file.New[i]
		if n.Id == 162 || n.Id == 499 || n.Id == 500 {
			n.Start, n.End, n.japanDaily, n.Notice = n.JPStart, n.JPEnd, true, 0
		}
	}
	file.ArtCards[162] = []int32{350241, 350251, 330271, 330241}
	_, patched := homeBanners()
	calendar := gametime.CurrentCalendar() != nil
	if !japaneseTimeline() && (calendar || !patched) {
		file.omitGlobalOnly()
		return
	}
	if !calendar {
		file.applyJPHomeRules(nil, 0)
	} else {
		file.prepareDatedJPSummons()
		// #86 already runs natively. Keep its JP ID and its curated Fire
		// weapon pool without adding the Global twin to the same window.
		file.Rules[86] = file.Rules[9000011]
		for i := range file.New {
			n := &file.New[i]
			if n.Id == 9000011 {
				n.JPStart, n.JPEnd = 0, 0
			}
			// These rows already exist in the JP master. The generic
			// launch and medal templates would otherwise win over their
			// actual paid steps, bonuses and guarantees.
			switch n.Id {
			case 186, 405:
				rule := file.Rules[n.Id]
				rule.Steps = n.Steps
				file.Rules[n.Id] = rule
			}
		}
	}
	for i := range file.New {
		n := &file.New[i]
		if n.Id == 12 && n.Pair == 11 {
			n.PoolThrough = 1618884000000 // original JP Fio release, even when paired
		}
		if n.JPPair != 0 {
			n.Pair = n.JPPair
			// Anchor paid variants to the original regular JP home rows, even
			// when the Content master has widened all opening dates.
			n.PoolThrough = map[int32]int64{
				55: 1628474400000, 67: 1631239200000, 76: 1631844000000, 78: 1632794400000,
				91: 1634868000000, 109: 1637373600000, 119: 1639101600000,
			}[n.Pair]
			n.Steps = append([]ruleStep(nil), n.Steps...)
			for j := range n.Steps {
				n.Steps[j].Total = true
			}
		}
		if n.JPStart == 0 {
			continue
		}
		n.Start, n.End, n.GlobalOnly = n.JPStart, n.JPEnd, false
		// Imported JP windows keep their original cutoff even when the
		// Content preset opens the campaign permanently.
		if n.JPSource != "" {
			n.PoolAtStart, n.jpTerms = true, true
			n.Steps = slices.Clone(n.Steps)
			if n.Id == 144 {
				// 218 + 2, available throughout the first anniversary.
				n.Steps = []ruleStep{{Cur: "free", Draws: 10, Guar: "r3w", Limit: 22}}
				file.Rules[n.Id] = summonRule{Featured: &ruleFeatured{None: true}}
			}
			if n.Id == 546 {
				// The JP panel names the All shard (YoRHa 皆), exchanged
				// alongside #551. The individual volumes use 8197.
				n.Medal = 8199
			}
			for j := range n.Steps {
				s := &n.Steps[j]
				if s.Daily {
					n.japanDaily = true
				} else if s.Limit > 0 && s.Step == 0 {
					s.Total = true
				}
			}
		}
		// No Global article or Global campaign dates on the JP timeline.
		n.Notice = 0
		switch n.Id {
		case 59:
			// The Japanese notice runs the gem and free offers together.
			n.PoolAtStart = true
			n.Steps = append([]ruleStep(nil), n.Steps...)
			for j := range n.Steps {
				n.Steps[j].Rate = 2
			}
			file.Rules[59] = summonRule{Featured: &ruleFeatured{None: true}}
		}
		if n.JPFeatured != nil {
			file.Rules[n.Id] = summonRule{Featured: n.JPFeatured}
			file.ArtCards[n.Id] = n.JPFeatured.Costumes
		}
	}
	file.omitGlobalOnly()
	file.addJapaneseCampaigns(calendar)
}

func (file *summonRulesFile) addJapaneseCampaigns(calendar bool) {
	// Prefer the archived JP windows over the calendar-only placements below.
	windows := map[int32][2]int64{
		80:      {1632189600000, 1632967199000},
		9100095: {1634176800000, 1634435999000},
		9100096: {1634176800000, 1634435999000},
		9100097: {1634436000000, 1634695199000},
		9100098: {1634436000000, 1634695199000},
		136:     {1642730400000, 1643594399000},
		9100137: {1642730400000, 1643594399000},
		146:     {1645495200000, 1646272799000},
		9100147: {1645495200000, 1646272799000},
		500001:  {1637226000000, 1638064799000},
		502001:  {1638842400000, 1639619999000},
		506001:  {1640656800000, 1640962799000},
		9100005: {1618884000000, 1619747999000},
		9100030: {1619748000000, 1621043999000},
	}
	// Use the original terms for both the dated entries and the picker.
	// Do not attach the Global optional flag to regular JP launch offers.
	for _, launch := range japaneseLaunchPeriod {
		rule := file.Rules[launch.Id]
		rule.PoolThrough = launch.Start
		if !launch.Free {
			rule.Steps = []ruleStep{{Cur: "gems", Price: 300, Draws: 1}, {Cur: "gems", Price: 3000, Draws: 10, Guar: "r3w"}}
		} else {
			rule.Steps = slices.Clone(rule.Steps)
			for j := range rule.Steps {
				rule.Steps[j].Total = true
			}
		}
		switch launch.Id {
		case 9100003: // JP catalog term 1020
			rule.Featured = &ruleFeatured{Costumes: []int32{24002, 34002}, Weapons: []int32{340211}}
		case 9100004: // JP catalog term 2030
			rule.Featured = &ruleFeatured{Costumes: []int32{25001, 35003}, Weapons: []int32{250141, 340031, 350041}}
		}
		file.Rules[launch.Id] = rule
		if !calendar {
			file.New = append(file.New, newSummon{Id: launch.Id, Asset: launch.Asset, Start: launch.Start, End: launch.End, Steps: rule.Steps, PoolAtStart: true})
		}
	}
	for _, r := range japaneseRules {
		if r.Native || r.ArchiveHome != 0 || slices.ContainsFunc(japaneseLaunchPeriod, func(s launchSummon) bool { return s.Id == r.Id }) {
			continue
		}
		w := windows[r.Id]
		// The paid 10M banner follows its free counterpart. The two
		// introductory offers end at the September 2022 Jumpstart changeover.
		if calendar && w[0] == 0 && r.JPCalendar != nil {
			w = [2]int64{r.JPCalendar.Start, r.JPCalendar.End}
		}
		if calendar && (w[0] == 0 || r.Id == 9100005 || r.Id == 9100030) {
			continue // the native timeline already supplies Fio and Rion
		}
		n := r.newSummon
		n.regional = true
		n.Start, n.End = w[0], w[1]
		n.JPStart, n.JPEnd = n.Start, n.End
		n.PoolAtStart = n.Start != 0
		if n.Start == 0 {
			n.Start, n.End = alwaysOpenStart, alwaysOpenEnd
			if r.JPCalendar != nil {
				n.PoolThrough = r.JPCalendar.Start
			} else if r.JPPoolThrough != 0 {
				n.PoolThrough = r.JPPoolThrough // the Grab Bags: art only, no dated sighting
			}
		}
		n.Steps = append([]ruleStep(nil), n.Steps...)
		for j := range n.Steps {
			if n.Steps[j].Limit > 0 && !n.Steps[j].Daily && n.Steps[j].Step == 0 {
				n.Steps[j].Total = true
			}
		}
		file.New = append(file.New, n)
		if r.Cycles > 0 {
			rule := file.Rules[r.Id]
			rule.Loops = r.Cycles
			file.Rules[r.Id] = rule
		}
	}
	if calendar {
		return
	}
	// The widened Content master parks #11 and exposes its identical Fio
	// offer as #9100005. Give the paid twin its own selectable window even
	// when the regular version is hidden.
	for i := range file.New {
		if n := &file.New[i]; n.Id == 12 && n.Pair == 11 {
			n.Pair, n.Start, n.End, n.PoolAtStart = 0, 1618884000000, 1619747999000, true
			// The JP #11 term includes Fio and these four weapons. Use the
			// same pickup set as the paired Calendar row when #11 is closed.
			file.Rules[12] = summonRule{Featured: &ruleFeatured{
				Costumes: []int32{32003}, Weapons: []int32{220041, 220071, 310131, 320121},
			}}
		}
	}
	// Same 7-day interval as the archived #8064 exchange minus its grace.
	file.addWeeklyD(1656295200000, 1657072799000-rerunEndBeforeConvert)
}
