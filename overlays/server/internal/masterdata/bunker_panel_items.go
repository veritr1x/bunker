package masterdata

import (
	"slices"
	"strconv"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

// A banner can be present in the original catalog as well as file.New.
// Keep the native offer and use the matching notice only for missing items.
// The remaining entries below are the quantities printed on the numbered
// appeal panels. Shards/medals already use their own award path.
func addMissingStepItems(entries []store.GachaCatalogEntry, file summonRulesFile) {
	notices := map[int32]newSummon{}
	for _, n := range file.New {
		notices[n.Id] = n
	}
	for _, e := range entries {
		if e.GachaModeType != model.GachaModeStepup {
			continue
		}
		n := notices[e.GachaId]
		for i := range e.PricePhases {
			p := &e.PricePhases[i]
			if p.StepNumber <= 0 {
				continue
			}
			if len(p.Bonuses) == 0 && n.Asset == e.BannerAssetName {
				for _, s := range n.Steps {
					if s.Step == p.StepNumber && p.DrawCount == s.Draws {
						for _, item := range s.Items {
							p.Bonuses = append(p.Bonuses, store.GachaBonusEntry{PossessionType: item.Type, PossessionId: item.Id, Count: item.Count})
						}
						break
					}
				}
			}
			// Some notices encode only part of a group (e.g. the skip
			// tickets but no weapon-skill materials). Preserve explicit counts.
			for _, bonus := range panelBonuses(e.BannerAssetName, e.GachaId, p.StepNumber) {
				if !slices.ContainsFunc(p.Bonuses, func(b store.GachaBonusEntry) bool {
					return b.PossessionType == bonus.PossessionType && b.PossessionId == bonus.PossessionId
				}) {
					p.Bonuses = append(p.Bonuses, bonus)
				}
			}
		}
	}
}

// The last four paid Abyssal multi-step summons are in the original catalog,
// which holds their prices and Step 4's ★4 slot but not what their notices
// add: an Abyssal character in Step 1's tenth slot and only featured ★4s on
// Steps 2-4. Take those from the matching notice, as the two recovered
// summons before them do.
func addMissingStepRules(entries []store.GachaCatalogEntry, file summonRulesFile) {
	for _, n := range file.New {
		if len(n.Steps) == 0 || n.Steps[0].Guar != "set10:abyssal" {
			continue
		}
		for _, e := range entries {
			if e.GachaId != n.Id || e.GachaModeType != model.GachaModeStepup || e.BannerAssetName != n.Asset {
				continue
			}
			for i := range e.PricePhases {
				p := &e.PricePhases[i]
				if _, ruled := phaseRules[p.PhaseId]; ruled {
					continue
				}
				for _, s := range n.Steps {
					if s.Step != p.StepNumber || s.Draws != p.DrawCount {
						continue
					}
					phaseRules[p.PhaseId] = PhaseRule{Guar: s.Guar, Set: s.Set, Rate: s.Rate, Feat4: s.Feat4, Feat4W: s.Feat4W}
					if min := guaranteeRarity(s.Guar); min > p.FixedRarityMin {
						p.FixedRarityMin, p.FixedCount = min, 1
					}
					break
				}
			}
		}
	}
}

type panelItem struct{ id, count int32 }

func panelBonuses(asset string, id, step int32) []store.GachaBonusEntry {
	var items []panelItem
	// The original Japanese Yuletide panel and Global rerun use the same
	// asset name but promise different bonuses.
	if asset == "step_up_503001" && id == 503001 {
		if step == 3 || step == 4 {
			items = []panelItem{{311003, step - 2}}
		}
	} else {
		items = panelItems[asset][step]
	}
	var out []store.GachaBonusEntry
	for _, item := range items {
		kind := int32(model.PossessionTypeMaterial)
		if item.id == 2003 {
			kind = int32(model.PossessionTypeConsumableItem)
		}
		out = append(out, store.GachaBonusEntry{PossessionType: kind, PossessionId: item.id, Count: item.count})
	}
	return out
}

var panelItems = func() map[string]map[int32][]panelItem {
	// Same weapon-skill assortment as the catalog's 580001 and 586001.
	var skill []panelItem
	for id := int32(300017); id <= 300022; id++ {
		skill = append(skill, panelItem{id, 20})
	}
	for id := int32(302002); id <= 302024; id += 2 {
		skill = append(skill, panelItem{id, 20})
	}
	handbooks := []panelItem{{300023, 2}, {311003, 40}}
	verse := append([]panelItem{{314001, 1}}, skill...)
	adamant := append([]panelItem{{314001, 1}, {325001, 10}}, skill...)
	tickets := []panelItem{{2003, 100}}
	pearl := []panelItem{{501002, 5}, {300024, 1}}
	final := []panelItem{{311003, 5}, {501001, 5}, {300023, 1}}
	tables := map[int]map[int32][]panelItem{
		503001: {1: {{100004, 3500}}, 2: {{200004, 1000}}, 3: {{2003, 50}}, 4: {{501002, 5}}, 5: {{401003, 10}}},
		505001: {1: skill, 5: {{501002, 5}, {501001, 5}, {300024, 1}}},
		507001: {1: tickets, 2: {{2003, 50}, {311003, 1}}, 3: {{311003, 2}}, 4: {{501001, 2}, {2003, 30}}, 5: {{501001, 3}, {2003, 30}}},
		509001: {1: skill, 5: final},
		510001: {5: pearl},
		511001: {},
		515001: {1: {{501001, 2}, {2003, 30}}, 2: {{501001, 2}, {2003, 50}}, 3: {{501001, 2}, {2003, 50}, {300024, 1}}, 4: {{501001, 2}, {2003, 50}, {300023, 1}}, 5: {{501001, 2}}},
		516001: {1: tickets, 2: {{311003, 1}, {2003, 50}}, 3: {{311003, 2}}, 4: {{311003, 2}, {2003, 30}}, 5: {{501001, 5}, {2003, 30}}},
		517001: {1: skill, 3: tickets, 5: final},
		524001: {2: {{311003, 2}, {2003, 100}}, 3: {{311003, 4}, {2003, 50}}, 4: {{311003, 4}, {2003, 30}}, 5: {{501001, 5}, {2003, 30}}},
		530001: {1: {{2003, 50}}, 2: {{2003, 50}}, 3: {{2003, 50}}, 4: {{311003, 10}, {2003, 50}}, 5: {{312003, 1}, {2003, 50}}},
		532001: {1: skill},
		535001: {1: skill, 3: tickets, 5: {{312003, 1}, {300023, 1}, {501001, 5}}},
		554001: {5: pearl},
		556001: {5: pearl},
		583001: {1: handbooks, 2: verse},
		589001: {1: handbooks, 2: adamant},
		608001: {1: handbooks, 3: adamant},
	}
	tables[540001] = tables[535001]
	for _, key := range []int{553001, 555001} {
		tables[key] = map[int32][]panelItem{1: skill}
	}
	for _, key := range []int{604001, 605001, 606001, 607001, 610001} {
		tables[key] = map[int32][]panelItem{2: skill}
	}
	tables[612001] = tables[608001]
	for step := int32(1); step <= 5; step++ {
		tables[511001][step] = []panelItem{{501001, 1}, {402002, 100}, {402001, 250}}
	}
	out := map[string]map[int32][]panelItem{}
	for key, steps := range tables {
		out["step_up_"+strconv.Itoa(key)] = steps
	}
	return out
}()
