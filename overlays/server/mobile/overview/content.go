package overview

import (
	"cmp"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"

	"lunar-tear/server/internal/masterdata"
)

// The four lists the Content editor counts. Configuration entries are explicit
// IDs or inclusive ranges. Omit the counter for an unknown configuration.
func contentSets(tools string) ([]map[int]int, bool) {
	f, err := os.Open(filepath.Join(tools, "patcher", "config.json"))
	if err != nil {
		return nil, false
	}
	defer f.Close()
	var config map[string]json.RawMessage
	if json.NewDecoder(io.LimitReader(f, 1<<20)).Decode(&config) != nil {
		return nil, false
	}
	var groups []map[int]int
	for _, family := range []struct {
		name string
		sets int
	}{
		{"GACHA_PREM", 5}, {"EVENTS_REC", 5}, {"EVENTS_VAR", 4}, {"EVENTS_BONUS", 4},
	} {
		group := map[int]int{}
		for i := 1; i <= family.sets; i++ {
			var ids string
			if json.Unmarshal(config[family.name+"_"+strconv.Itoa(i)], &ids) != nil {
				return nil, false
			}
			if ids == "" {
				continue
			}
			for _, item := range strings.Split(ids, ",") {
				start, end, interval := strings.Cut(item, "-")
				first, err := strconv.Atoi(strings.TrimSpace(start))
				if err != nil || first < 1 || first >= 100000000 {
					return nil, false
				}
				last := first
				if interval {
					last, err = strconv.Atoi(strings.TrimSpace(end))
					if err != nil || last < first || last-first > 10000 || last >= 100000000 {
						return nil, false
					}
				}
				for id := first; id <= last; id++ {
					if len(group) > 100000 || group[id] != 0 {
						return nil, false
					}
					group[id] = i
				}
			}
		}
		groups = append(groups, group)
	}
	return groups, true
}

// Use the same supplementary summon IDs and rerun exclusions as
// android_content.home_summons and extra_summons. Do not count an event
// banner twice or treat every home banner as a selectable summon.
func (c *catalog) supplement(data string, home map[int]int) map[int]string {
	return c.supplementSelection(data, home, choice{})
}

func (c *catalog) supplementSelection(data string, home map[int]int, selection choice) map[int]string {
	const extraKey = 100000000
	var listed struct {
		Japanese []struct {
			ID, Home int
			Archive  bool
		}
		Homes   []int
		Summons []struct {
			ID, Follows int
			Asset       string
		}
	}
	f, err := os.Open(filepath.Join(data, "summon-list.json"))
	if err != nil {
		return nil
	}
	defer f.Close()
	if json.NewDecoder(io.LimitReader(f, 8<<20)).Decode(&listed) != nil || listed.Summons == nil {
		return nil
	}
	// Global's JP-only campaigns are opt-in. Keep their picker keys when
	// explicitly chosen, including offers that have no home banner.
	optional := map[int]bool{}
	optionalHome := map[int]bool{}
	// The editions reuse home IDs. Match the same Global marker as the picker
	// before treating a cached Japanese offer as optional.
	global := c.globalContent()
	for _, offer := range listed.Japanese {
		if global || offer.Archive {
			if offer.Home != 0 {
				optionalHome[offer.Home] = true
			}
			if selection.Mode != "choose" {
				optional[offer.ID] = true
				delete(home, offer.Home)
			}
		}
	}
	available, offered, base, arts := map[int]bool{}, map[int]bool{}, map[int]bool{}, map[string]bool{}
	for _, id := range listed.Homes {
		if optional[id] {
			continue
		}
		available[id] = true
		offered[id] = true
	}
	for _, s := range listed.Summons {
		available[s.ID] = true
	}
	for _, b := range c.banners {
		id, link := int(b.MomBannerId), int(b.DestinationDomainId)
		if home[id] == 0 {
			continue
		}
		if listed.Homes != nil && !available[link] {
			delete(home, id)
			continue
		}
		base[link] = true
		if b.BannerAssetName != "" {
			arts[masterdata.SummonRunKey(b.DestinationDomainId, b.BannerAssetName)] = true
		}
	}
	// A live home may be absent from all five legacy presets. Keep one
	// per playable run, preferring a configured slot, then the earliest home.
	var candidates []int
	for i, b := range c.banners {
		if b.DestinationDomainType == 1 && offered[int(b.DestinationDomainId)] &&
			b.MomBannerId > 0 && b.MomBannerId < extraKey && b.BannerAssetName != "" && (b.StartDatetime < 4000000000000 || optionalHome[int(b.MomBannerId)]) {
			candidates = append(candidates, i)
		}
	}
	slices.SortFunc(candidates, func(i, j int) int {
		a, b := c.banners[i], c.banners[j]
		if a.StartDatetime == b.StartDatetime {
			return cmp.Compare(a.MomBannerId, b.MomBannerId)
		}
		return cmp.Compare(a.StartDatetime, b.StartDatetime)
	})
	for _, i := range candidates {
		b := c.banners[i]
		link := int(b.DestinationDomainId)
		key := masterdata.SummonRunKey(b.DestinationDomainId, b.BannerAssetName)
		if !base[link] && !arts[key] {
			home[int(b.MomBannerId)] = -1
			base[link], arts[key] = true, true
		}
	}
	extra := map[int]string{}
	for _, s := range listed.Summons {
		if optional[s.ID] || s.ID < 1 || s.ID >= extraKey || base[s.ID] || arts[masterdata.SummonRunKey(int32(s.ID), s.Asset)] || s.Follows != 0 && !base[s.Follows] {
			continue
		}
		key := extraKey + s.ID
		home[key] = -1
		extra[key] = s.Asset
	}
	return extra
}

func (p patch) selection() []choice {
	if p.Label == "custom" && p.Choices != nil {
		c := p.Choices
		return []choice{c.Summons, c.Record, c.Variation, c.Bonus}
	}
	if p.mode() == "all" {
		return make([]choice, 4)
	}
	// Legacy presets always opened the home summons unless a specific split
	// was selected. Each event preset opens only its own family.
	selected := []choice{{}, {Mode: "none"}, {Mode: "none"}, {Mode: "none"}}
	prefix, part, _ := strings.Cut(strings.ReplaceAll(p.Label, " ", "_"), "_")
	family, ok := map[string]int{"Rec": 1, "Record": 1, "Gacha": 0, "Var": 2, "Variation": 2, "Bonus": 3}[prefix]
	if ok {
		selected[family] = choice{}
		if set, err := strconv.Atoi(part); err == nil {
			selected[family] = choice{Mode: "split", IDs: []int{set}}
		}
	}
	return selected
}

func (c *catalog) globalContent() bool {
	for _, b := range c.banners {
		if b.MomBannerId == 32 && b.DestinationDomainType == 1 && b.DestinationDomainId == 34 && b.BannerAssetName == "limited_34" {
			return true
		}
	}
	return false
}

func (c *catalog) contentCount(data, tools string, p patch) (count, map[int]bool, string) {
	groups, ok := contentSets(tools)
	if !ok {
		return count{}, nil, ""
	}
	selections := p.selection()
	// Global keeps the original Japanese Cage in the picker only for opt-in.
	if selections[1].Mode != "choose" && c.globalContent() {
		delete(groups[1], 500)
	}
	extra := c.supplementSelection(data, groups[0], selections[0])
	// The default omits earlier runs, including supplementary summons.
	// Keep every ID available for explicit selections and legacy splits.
	earlier := masterdata.EarlierContent(!c.globalContent())
	if selections[0].Mode == "" || selections[0].Mode == "all" {
		for _, b := range c.banners {
			if b.DestinationDomainType == 1 && earlier.EarlierSummon(b.DestinationDomainId) {
				delete(groups[0], int(b.MomBannerId))
			}
		}
		for _, id := range earlier.Summons {
			delete(groups[0], 100000000+int(id))
		}
	}
	for family, ids := range map[int][]int32{1: earlier.Record, 3: earlier.Bonus} {
		if selections[family].Mode == "" || selections[family].Mode == "all" {
			for _, id := range ids {
				delete(groups[family], int(id))
			}
		}
	}
	var result count
	homes := map[int]bool{}
	first := ""
	var firstID int
	for i, selected := range selections {
		chosen := map[int]bool{}
		for _, id := range selected.IDs {
			chosen[id] = true
			// Earlier editions are opt-in. Content keeps the base ID for
			// the last run and offsets earlier choices by one million per run.
			if (i == 1 || i == 2) && selected.Mode == "choose" && id >= 1_000_000 {
				if set, ok := groups[i][id%1_000_000]; ok {
					groups[i][id] = set
				}
			}
		}
		for id, set := range groups[i] {
			result.Total++
			if selected.Mode == "none" || selected.Mode == "choose" && !chosen[id] || selected.Mode == "split" && !chosen[set] {
				continue
			}
			result.Done++
			if i == 0 {
				homes[id] = true
				if asset := extra[id]; bundleName.MatchString(asset) && (firstID == 0 || id < firstID) {
					firstID, first = id, asset
				}
			}
		}
	}
	return result, homes, first
}
