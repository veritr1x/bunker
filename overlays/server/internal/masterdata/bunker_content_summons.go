package masterdata

import (
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"log"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// Pod Programs › Content › Summons (android_content.py) chooses which summons
// are open. The patcher closes the summons of the game's home banners it is
// not given (their m_mom_banner rows end on 2020-01-01), but the server offers
// many summons no home banner opens: the weekly summons, multi-steps and
// others the game data has only by their medal (bannerlessSummons), and the
// summons recovered from notices and banner art (summon_rules.json "new"),
// which are open from 1999 to 2099 with the calendar off. Those followed no
// choice: with Summons on None the Summons screen still listed about 250.
//
// So the server and Pod Programs share files beside the save:
//
//   - summon-list.json, written here as the catalog is built with the calendar
//     off: the summons beyond the home banners, grouped by playable run,
//     for Content to list beside the home banners,
//     which home banners' summons the server can show ("homes") and which
//     summons take paid gems only ("paid").
//   - summon-details.json, the read-only draw options and lineups after
//     building the pools. Kept out of the frequently read picker list.
//   - content.json, written by Content as its choices make the game data:
//     {"summons": {"mode": "all" | "none" | "choose", "open": [summon ids]}}.
//     With None or Choose, a summon beyond the home banners is open only when
//     it is listed in "open" or aliases that run. Home banner
//     summons keep what the patcher gave them, and so do the event summons
//     (their own tab, which follows the events); the ticket summons always
//     stay open (beyondHomeBanners).
//
// content.json counts only while the game data carries the patcher's closed
// home banners: game data made another way since (the Original calendar, a
// restored or imported copy) is not Content's, and its summons stay as they
// are. The choice is applied after the calendar's notice windows, so nothing
// Content closed opens again.

// patcherExpiry is when the patcher ends what it closes (EXPIRED_END_MS, 2020-01-01).
const patcherExpiry int64 = 1577836800000

// Files beside the save.
const (
	contentFileName       = "content.json"
	summonListFileName    = "summon-list.json"
	summonDetailsFileName = "summon-details.json"
)

var contentDir struct {
	sync.Mutex
	path string
}

// SetContentDir names the save folder, where content.json and summon-list.json
// are; "" leaves the summons as the game data and rules have them.
func SetContentDir(dir string) {
	contentDir.Lock()
	contentDir.path = dir
	contentDir.Unlock()
}

func contentFolder() string {
	contentDir.Lock()
	defer contentDir.Unlock()
	return contentDir.path
}

type contentChoice struct {
	Summons struct {
		Mode     string  `json:"mode"`
		Open     []int32 `json:"open"`
		Japanese []int32 `json:"japanese"`
	} `json:"summons"`
}

// limits is whether the choice closes summons (None or Choose).
func (c contentChoice) limits() bool {
	return c.Summons.Mode == "none" || c.Summons.Mode == "choose"
}

// summonListItem is one summon beyond the home banners: its id, banner art,
// medal (its shard, for the exchange it fills), when it first ran (Start,
// which Content shows to tell apart summons of the same name) and, for a
// paid-only twin of a home banner's summon, that summon (Follows): the twin
// runs on its dates.
type summonListItem struct {
	Id      int32  `json:"id"`
	Asset   string `json:"asset"`
	Medal   int32  `json:"medal,omitempty"`
	Start   int64  `json:"start,omitempty"`
	Follows int32  `json:"follows,omitempty"`
}

// beyondHomeBanners is which premium summons Content's file governs: those the
// server added (not in dataIds, the game data's catalog) and the game data's
// summons with no home banner row (bannered: summons some m_mom_banner row opens).
// The ticket summons (every draw takes a ticket: the guaranteed-summon
// tickets) are not: they always stay open, so the tickets a player holds can be
// used, and so the Summons screen always has a premium summon. The game opens
// it on its Premium tab (GachaTopScreenPresenter.SetSelected falls back to
// label 1) and, with none there, never draws its tabs or list.
func beyondHomeBanners(entries []store.GachaCatalogEntry, dataIds, bannered map[int32]bool) map[int32]bool {
	out := map[int32]bool{}
	for _, e := range entries {
		if e.GachaLabelType != model.GachaLabelPremium || ticketOnly(e) {
			continue
		}
		if !dataIds[e.GachaId] || !bannered[e.GachaId] {
			out[e.GachaId] = true
		}
	}
	return out
}

// paidOnly lists banners whose gem draws require paid gems. A zero-cost
// bonus step or an alternative ticket cannot be bought with free gems.
func paidOnly(entries []store.GachaCatalogEntry) []int32 {
	out := []int32{}
	for _, e := range entries {
		if e.GachaLabelType != model.GachaLabelPremium {
			continue
		}
		paid, regular := false, false
		for _, p := range e.PricePhases {
			paid = paid || p.PriceType == model.PriceTypePaidGem && p.Price > 0
			regular = regular || p.PriceType == model.PriceTypeGem && p.Price > 0
		}
		if paid && !regular {
			out = append(out, e.GachaId)
		}
	}
	return out
}

// ticketOnly is whether every draw of a summon takes a ticket (an item).
func ticketOnly(e store.GachaCatalogEntry) bool {
	for _, p := range e.PricePhases {
		if p.PriceType != model.PriceTypeConsumableItem {
			return false
		}
	}
	return len(e.PricePhases) > 0
}

// twinsOfHomeBanners is each added twin whose regular summon is a home
// banner's: it is open on that summon's dates.
func twinsOfHomeBanners(file summonRulesFile, dataIds, bannered map[int32]bool) map[int32]int32 {
	out := map[int32]int32{}
	for _, n := range file.New {
		if n.Pair != 0 && !dataIds[n.Id] && dataIds[n.Pair] && bannered[n.Pair] {
			out[n.Id] = n.Pair
		}
	}
	return out
}

// offeredHomes is the home banners' summons the server can show with the
// calendar off. The patcher leaves the parked start on a closed rerun.
func offeredHomes(entries []store.GachaCatalogEntry, dataIds, bannered map[int32]bool, now int64) []int32 {
	out := []int32{}
	for _, e := range entries {
		_, rerun := parkedReruns[e.GachaId]
		if e.GachaLabelType == model.GachaLabelPremium && dataIds[e.GachaId] && bannered[e.GachaId] && (e.StartDatetime <= now || (rerun && e.EndDatetime == patcherExpiry)) {
			out = append(out, e.GachaId)
		}
	}
	return out
}

// firstRuns is when each summon first ran, for the list: an added summon's
// own window (with the calendar off it is open from 1999), the others' start
// in the game data. Unknown (always open) is left out.
func firstRuns(entries []store.GachaCatalogEntry, file summonRulesFile) map[int32]int64 {
	added := map[int32]int64{}
	for _, n := range file.New {
		added[n.Id] = n.Start
	}
	out := map[int32]int64{}
	for _, e := range entries {
		start, ok := added[e.GachaId]
		if !ok || start == 0 {
			start = e.StartDatetime
		}
		if alwaysOpenStart < start && start < alwaysOpenEnd {
			out[e.GachaId] = start
		}
	}
	return out
}

// SummonRunKey groups aliases while keeping different pools selectable.
// Only the list key changes. Clients still load the original banner asset,
// and draws, notices and counters continue to use the actual summon ID.
func SummonRunKey(id int32, asset string) string {
	switch id {
	// The 324 rerun uses the 317 art, but spends different tickets and
	// has independent levels. Both are open together outside Calendar.
	case 324001, 324011, 324021, 433, 9505061, 9505062, 9505071, 9505072, ChoiceHappyHome, ChoiceSunMoon:
		return asset + "#" + strconv.Itoa(int(id))
	}
	return asset
}

// summonList is the governed summons in catalog order, one per playable run.
func summonList(entries []store.GachaCatalogEntry, governed map[int32]bool, follows map[int32]int32, starts map[int32]int64) []summonListItem {
	seen := map[string]bool{}
	out := []summonListItem{}
	for _, e := range entries {
		if !governed[e.GachaId] {
			continue
		}
		if key := SummonRunKey(e.GachaId, e.BannerAssetName); key != "" {
			if seen[key] {
				continue
			}
			seen[key] = true
		}
		out = append(out, summonListItem{Id: e.GachaId, Asset: e.BannerAssetName, Medal: e.MedalConsumableItemId, Start: starts[e.GachaId], Follows: follows[e.GachaId]})
	}
	return out
}

// applyContentSummons closes the governed summons the choice leaves out (an
// end on patcherExpiry, as the patcher closes a home banner). A chosen twin
// whose regular summon the patcher closed is open as long as the calendar-off
// summons are.
func applyContentSummons(entries []store.GachaCatalogEntry, governed map[int32]bool, choice contentChoice, calendarOn bool, now int64) []store.GachaCatalogEntry {
	if !choice.limits() {
		return entries
	}
	open := map[int32]bool{}
	for _, id := range choice.Summons.Open {
		open[id] = true
	}
	arts := map[string]bool{}
	for _, e := range entries {
		if governed[e.GachaId] && open[e.GachaId] && e.BannerAssetName != "" {
			arts[SummonRunKey(e.GachaId, e.BannerAssetName)] = true
		}
	}
	closed := 0
	for i := range entries {
		e := &entries[i]
		if !governed[e.GachaId] {
			continue
		}
		if !open[e.GachaId] && !arts[SummonRunKey(e.GachaId, e.BannerAssetName)] {
			e.EndDatetime = patcherExpiry
			closed++
			continue
		}
		if !calendarOn && e.EndDatetime != 0 && e.EndDatetime <= now {
			e.StartDatetime, e.EndDatetime = alwaysOpenStart, alwaysOpenEnd
		}
	}
	log.Printf("content: %d summons beyond the home banners closed, %d chosen", closed, len(open))
	return entries
}

// bannerState is the summons some home banner row opens (m_mom_banner,
// summon rows) and whether the patcher closed any of them (Content made the
// game data).
var homeBanners = bannerState

func bannerState() (bannered map[int32]bool, patched bool) {
	bannered = map[int32]bool{}
	rows, err := utils.ReadTable[EntityMMomBanner]("m_mom_banner")
	if err != nil {
		return bannered, false
	}
	for _, b := range rows {
		if b.DestinationDomainType != model.MomBannerDomainGacha {
			continue
		}
		bannered[b.DestinationDomainId] = true
		if b.EndDatetime == patcherExpiry {
			patched = true
		}
	}
	return bannered, patched
}

func readContentChoice(path string) (contentChoice, bool) {
	var c contentChoice
	raw, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) {
		return c, false
	}
	if err == nil {
		err = json.Unmarshal(raw, &c)
	}
	if err != nil {
		log.Printf("content: %s: %v", path, err)
		return c, false
	}
	return c, true
}

func writeSummonList(path string, items []summonListItem, homes, paid []int32, offers []japaneseOffer) error {
	data := map[string]any{"summons": items, "homes": homes, "paid": paid}
	if len(offers) != 0 {
		data["japanese"] = offers
	}
	return writeContentJSON(path, data)
}

func writeContentJSON(path string, value any) error {
	raw, err := json.Marshal(value)
	if err != nil {
		return err
	}
	pending := path + ".tmp"
	if err := os.WriteFile(pending, raw, 0o600); err != nil {
		return err
	}
	return os.Rename(pending, path)
}

type summonDetail struct {
	Japan      bool            `json:"japan,omitempty"`
	Asset      string          `json:"asset"`
	Medal      int32           `json:"medal,omitempty"`
	Costumes   []int32         `json:"costumes,omitempty"`
	Weapons    []int32         `json:"weapons,omitempty"`
	Only       bool            `json:"only,omitempty"`
	Pool       []int32         `json:"pool,omitempty"`
	WeaponPool bool            `json:"weaponPool,omitempty"`
	Draws      []summonDraw    `json:"draws,omitempty"`
	Pairs      map[int32]int32 `json:"pairs,omitempty"`
}

type summonDraw struct {
	Step      int32                   `json:"step,omitempty"`
	Draws     int32                   `json:"n"`
	Price     int32                   `json:"price"`
	Currency  int32                   `json:"currency"`
	Limit     int32                   `json:"limit,omitempty"`
	Daily     bool                    `json:"daily,omitempty"`
	Item      int32                   `json:"item,omitempty"`
	Stars     int32                   `json:"stars,omitempty"`
	Fixed     int32                   `json:"fixed,omitempty"`
	Guarantee string                  `json:"guarantee,omitempty"`
	Selection []int32                 `json:"selection,omitempty"`
	Weapons   []int32                 `json:"weapons,omitempty"`
	Bonuses   []store.GachaBonusEntry `json:"bonuses,omitempty"`
}

// Use the same candidates as the draw, including the element and the
// featured part of a combined guarantee. Plain rarity minimums and general
// character guarantees don't need a second copy of the entire lineup.
func (s *summonDraw) selection(pool *GachaCatalog, bp *BannerPool, rule PhaseRule) {
	_, affinity, _ := strings.Cut(rule.Guar, ":")
	_, elemental := ElementByName(affinity)
	if bp == nil || !elemental && len(rule.Set) == 0 && len(bp.FixedWeapons) == 0 {
		return
	}
	for _, it := range pool.GuaranteeCandidates(bp.ForPhase(rule), rule) {
		switch it.PossessionType {
		case int32(model.PossessionTypeCostume):
			s.Selection = append(s.Selection, it.PossessionId)
		case int32(model.PossessionTypeWeapon):
			s.Weapons = append(s.Weapons, it.PossessionId)
		}
	}
}

// Use each summon's own lineup, never its promotion illustrations or its
// exchange shop. Two paid banners can share a shop but have different pools.
func summonDetails(entries []store.GachaCatalogEntry, pool *GachaCatalog) map[int32]summonDetail {
	out := map[int32]summonDetail{}
	japan := isJapaneseMaster()
	for _, e := range entries {
		if e.GachaLabelType != model.GachaLabelPremium || ticketOnly(e) {
			continue
		}
		d := summonDetail{Asset: e.BannerAssetName, Medal: e.MedalConsumableItemId, Japan: japan}
		fs := pool.FeaturedByGacha[e.GachaId]
		freeFestival := e.BannerAssetName == "limited_65" && e.PoolThrough > 0
		bp := pool.BannerPools[e.GachaId]
		countdown := e.SharedDrawId != 0 || usesCountdownSeries(e)
		if bp != nil && (freeFestival || countdown || jpSupport(e.GachaId, e.BannerAssetName) ||
			e.GachaId == 533001 || weaponLineups[e.GachaId].Ability != 0) {
			d.Only = true
			fs.Costumes = bp.CostumesByRarity[model.RaritySSRare]
		}
		if bp != nil && e.JumpstartHours > 0 && len(e.PricePhases) == 1 {
			rule, _ := PhaseRuleFor(e.PricePhases[0].PhaseId)
			d.Only = true
			fs.Costumes = JumpstartLineup(bp, pool, rule)
		}
		if r := japaneseById[e.GachaId]; e.JapaneseCampaign && bp != nil && (len(r.Selection) != 0 || len(r.AllFourStarTypes) != 0) {
			d.Only = true
			fs.Costumes = bp.CostumesByRarity[model.RaritySSRare]
			if len(r.AllFourStarTypes) != 0 {
				fs.Weapons = bp.WeaponsByRarity[model.RaritySSRare]
			}
		}
		if bp != nil && onlyLineups[e.GachaId] {
			// applyOnlyLineups leaves the standard pool alone if no
			// featured costume reaches four stars.
			for _, it := range fs.Costumes {
				if it.RarityType >= model.RaritySSRare {
					d.Only = true
					fs.Costumes = bp.CostumesByRarity[model.RaritySSRare]
					break
				}
			}
		}
		for _, it := range fs.Costumes {
			d.Costumes = append(d.Costumes, it.PossessionId)
		}
		// Include the actual draw pairings for notice artwork. A featured
		// weapon on the same banner need not belong to its featured costume.
		// Without a medal exchange, the Archive also needs these pairings
		// to show every featured weapon beside its character.
		if (e.JapaneseCampaign || e.JumpstartHours > 0 || freeFestival || countdown || d.Medal == 0 && len(fs.Weapons) > 0) && len(d.Costumes) != 0 {
			d.Pairs = make(map[int32]int32, len(d.Costumes))
			for _, id := range d.Costumes {
				if weapon := pool.CostumeWeaponMap[id]; weapon != 0 {
					d.Pairs[id] = weapon
				}
			}
		}
		for _, it := range fs.Weapons {
			d.Weapons = append(d.Weapons, it.PossessionId)
		}
		if e.BannerAssetName == "limited_162" && bp != nil {
			// Show the actual unpaired weapons, including the three-star tier.
			for _, rarity := range []int32{model.RaritySSRare, model.RaritySRare} {
				for _, w := range bp.WeaponsByRarity[rarity] {
					d.Weapons = append(d.Weapons, w.PossessionId)
				}
			}
		}
		hasSelection := false
		for _, p := range e.PricePhases {
			s := summonDraw{Step: p.StepNumber, Draws: p.DrawCount, Price: p.Price, Currency: p.PriceType,
				Stars: p.FixedRarityMin / 10, Fixed: p.FixedCount, Bonuses: p.Bonuses}
			if p.PriceType == model.PriceTypeConsumableItem {
				s.Item = p.PriceId
			}
			if p.LimitExecCount > 0 && e.GachaModeType != model.GachaModeStepup {
				s.Limit = p.LimitExecCount
				s.Daily = e.GachaAutoResetType == model.GachaAutoResetDaily
			}
			if rule, ok := PhaseRuleFor(p.PhaseId); ok && p.FixedCount > 0 {
				s.Guarantee = rule.Guar
				// A guarantee is local to this step. It can add costumes
				// which are absent from the other nine slots.
				if e.JumpstartHours == 0 && !e.JapanesePreview {
					s.selection(pool, bp, rule)
					hasSelection = hasSelection || len(s.Weapons) > 0
					if len(s.Selection) > 0 {
						hasSelection = true
						if len(e.PricePhases) == 1 && p.FixedCount == p.DrawCount {
							d.Only, d.Costumes, s.Selection = true, s.Selection, nil
						} else if !d.Only && len(bp.Featured) == 0 {
							// The shard shop also lists this step's characters.
							// They have no pickup rate in the regular slots.
							d.Costumes = nil
						}
					}
				}
			}
			d.Draws = append(d.Draws, s)
		}
		if bp != nil && !e.JapanesePreview {
			if weaponLineups[e.GachaId].Ability != 0 {
				for _, w := range bp.WeaponsByRarity[model.RaritySSRare] {
					d.Weapons = append(d.Weapons, w.PossessionId)
				}
			}
			d.WeaponPool = len(d.Weapons) != 0 && len(bp.Featured) == 0
			// A regular pool is useful in the inspector but must never
			// turn into promoted characters in search or the Archive.
			if !hasSelection && len(d.Costumes) == 0 && len(d.Weapons) == 0 && !bp.WeaponsOnlyFour {
				for _, c := range bp.CostumesByRarity[model.RaritySSRare] {
					d.Pool = append(d.Pool, c.PossessionId)
				}
			}
		}
		if e.JapanesePreview {
			// Project the optional lineup into Content only. Do not change
			// native dates, the draw pool or phase rules on an original master.
			r := japaneseById[e.GachaId]
			d.Costumes, d.Weapons = nil, pool.japaneseWeapons(r.Pickup)
			for i, draw := range d.Draws {
				if r.Guarantee != "" && draw.Fixed == 1 && draw.Stars == 4 {
					d.Draws[i].Guarantee = r.Guarantee
					d.Draws[i].selection(pool, bp, PhaseRule{Guar: r.Guarantee})
				}
			}
		}
		out[e.GachaId] = d
	}
	return out
}

func writeSummonDetails(entries []store.GachaCatalogEntry, pool *GachaCatalog) {
	if dir := contentFolder(); dir != "" {
		if err := writeContentJSON(filepath.Join(dir, summonDetailsFileName), summonDetails(entries, pool)); err != nil {
			log.Printf("content: summon details: %v", err)
		}
	}
}

// applyContent lists the summons beyond the home banners for Content and
// applies its choice (see the top of this file). dataIds is the game data's
// catalog, before the added summons.
func applyContent(entries []store.GachaCatalogEntry, file summonRulesFile, dataIds map[int32]bool, calendarOn bool, now int64) []store.GachaCatalogEntry {
	dir := contentFolder()
	if dir == "" {
		return entries
	}
	bannered, patched := homeBanners()
	governed := beyondHomeBanners(entries, dataIds, bannered)
	writeFilterDates(dir, entries, file)
	if !calendarOn {
		// Content is chosen with the calendar off; its list is what that shows.
		list := summonList(entries, governed, twinsOfHomeBanners(file, dataIds, bannered), firstRuns(entries, file))
		homes := offeredHomes(entries, dataIds, bannered, now)
		list, homes = listJapanese(list, homes, file.Japanese)
		if err := writeSummonList(filepath.Join(dir, summonListFileName), list, homes, paidOnly(entries), file.Japanese); err != nil {
			log.Printf("content: summon list: %v", err)
		}
	}
	choice, ok := readContentChoice(filepath.Join(dir, contentFileName))
	if !patched {
		// Publish previews for a first-time user, but never honor a stale
		// selection on a pristine master. Existing rows retain their dates.
		selectJapanese(entries, file.Japanese, contentChoice{}, true)
		if ok && choice.limits() {
			log.Printf("content: %s left alone: the game data is not Content's", contentFileName)
		}
		return entries
	}
	if !ok {
		choice = contentChoice{}
	}
	if choice.limits() {
		entries = applyContentSummons(entries, governed, choice, calendarOn, now)
	} else if !calendarOn && choice.Summons.Mode == "all" {
		// Publish every choice above, then close the older runs. A home
		// banner can share its art with a separately playable rerun.
		earlier := EarlierContent(isJapaneseMaster())
		closed := map[string]bool{}
		for _, e := range entries {
			if e.GachaLabelType == model.GachaLabelPremium && earlier.EarlierSummon(e.GachaId) && e.BannerAssetName != "" {
				closed[SummonRunKey(e.GachaId, e.BannerAssetName)] = true
			}
		}
		for i := range entries {
			e := &entries[i]
			// A later alias can otherwise take the place of a hidden weekly banner.
			if e.GachaLabelType == model.GachaLabelPremium && (earlier.EarlierSummon(e.GachaId) || closed[SummonRunKey(e.GachaId, e.BannerAssetName)]) {
				e.EndDatetime = patcherExpiry
			}
		}
	}
	if !calendarOn {
		selectJapanese(entries, file.Japanese, choice, false)
		checkRerunExchanges(entries, now)
	}
	return entries
}

// JumpstartLineup contains the dated regular four-stars, plus the limited
// costumes supported by the tenth-slot panel. Never change the other nine.
func JumpstartLineup(bp *BannerPool, pool *GachaCatalog, rule PhaseRule) []GachaPoolItem {
	list := append([]GachaPoolItem(nil), bp.CostumesByRarity[model.RaritySSRare]...)
	for _, id := range rule.Set {
		if it, ok := pool.CostumeById[id]; ok && it.RarityType == model.RaritySSRare {
			list = append(list, it)
		}
	}
	return list
}

// Keep the in-game filter in sync with the active master, including reruns
// which share artwork. Promotion cards may just be examples from the general
// pool. Only explicit featured costumes belong here. All in One is handled
// in the client because its complete pool is built after panel promotions.
func writeFilterCostumes(entries []store.GachaCatalogEntry, pool *GachaCatalog) {
	dir := contentFolder()
	if dir == "" {
		return
	}
	index := make(map[string][]int32, len(entries))
	for _, e := range entries {
		ids := make([]int32, 0)
		for _, c := range pool.FeaturedByGacha[e.GachaId].Costumes {
			ids = append(ids, c.PossessionId)
		}
		if bp := pool.BannerPools[e.GachaId]; bp != nil {
			for _, c := range bp.Featured {
				if c.PossessionType == int32(model.PossessionTypeCostume) && !slices.Contains(ids, c.PossessionId) {
					ids = append(ids, c.PossessionId)
				}
			}
		}
		slices.Sort(ids)
		index[fmt.Sprintf("%d:%s", e.GachaId, e.BannerAssetName)] = ids
	}
	if err := writeContentJSON(filepath.Join(dir, "summon-filter.json"), index); err != nil {
		log.Printf("content: summon filter: %v", err)
	}
}
