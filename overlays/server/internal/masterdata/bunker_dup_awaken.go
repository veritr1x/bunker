package masterdata

import (
	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// A summoned costume the player owns pays its texts and one of its awakening
// stones: m_costume_duplication_exchange_possession_group has both for most
// costumes. The Dissenting costumes have no row, or only the texts
// (EnrichDupExchange derives the texts), so a repeat gave no stone.
// AddDupAwakenStones adds the stone the same rows give the others: the
// costume's own material in its first awakening step (the lowest sort order;
// the shared Silver Awakening Stone sorts after it). Returns how many it added.
func AddDupAwakenStones(dupMap map[int32][]model.DupExchangeEntry) int {
	stones := costumeAwakenStones()
	types := materialTypeCache()
	added := 0
	for costumeId, entries := range dupMap {
		stone, ok := stones[costumeId]
		if !ok {
			continue
		}
		has := false
		for _, e := range entries {
			if model.PossessionType(e.PossessionType) == model.PossessionTypeMaterial && types[e.PossessionId] == int32(model.MaterialTypeCostumeAwaken) {
				has = true
				break
			}
		}
		if has {
			continue
		}
		dupMap[costumeId] = append(entries, model.DupExchangeEntry{
			PossessionType: int32(model.PossessionTypeMaterial),
			PossessionId:   stone,
			Count:          1,
		})
		added++
	}
	return added
}

// IsCostumeLimitBreakMaterial says whether a material is a costume's texts
// (MaterialType costume limit break): what a repeat's bonus grade multiplies.
func IsCostumeLimitBreakMaterial(id int32) bool {
	return materialTypeCache()[id] == int32(model.MaterialTypeCostumeLimitBreak)
}

var materialTypeCache = bunkercache.Value(func() map[int32]int32 {
	out := map[int32]int32{}
	rows, err := utils.ReadTable[EntityMMaterial]("m_material")
	if err != nil {
		return out
	}
	for _, r := range rows {
		out[r.MaterialId] = r.MaterialType
	}
	return out
})

// costumeAwakenStones is each costume's own awakening stone (see AddDupAwakenStones).
func costumeAwakenStones() map[int32]int32 {
	out := map[int32]int32{}
	awaken, err := utils.ReadTable[EntityMCostumeAwaken]("m_costume_awaken")
	if err != nil {
		return out
	}
	steps, err := utils.ReadTable[EntityMCostumeAwakenStepMaterialGroup]("m_costume_awaken_step_material_group")
	if err != nil {
		return out
	}
	groups, err := utils.ReadTable[EntityMCostumeAwakenMaterialGroup]("m_costume_awaken_material_group")
	if err != nil {
		return out
	}
	firstStep := map[int32]EntityMCostumeAwakenStepMaterialGroup{}
	for _, s := range steps {
		if cur, ok := firstStep[s.CostumeAwakenStepMaterialGroupId]; !ok || s.AwakenStepLowerLimit < cur.AwakenStepLowerLimit {
			firstStep[s.CostumeAwakenStepMaterialGroupId] = s
		}
	}
	own := map[int32]EntityMCostumeAwakenMaterialGroup{}
	for _, g := range groups {
		if cur, ok := own[g.CostumeAwakenMaterialGroupId]; !ok || g.SortOrder < cur.SortOrder {
			own[g.CostumeAwakenMaterialGroupId] = g
		}
	}
	for _, a := range awaken {
		step, ok := firstStep[a.CostumeAwakenStepMaterialGroupId]
		if !ok {
			continue
		}
		if g, ok := own[step.CostumeAwakenMaterialGroupId]; ok && g.MaterialId != 0 {
			out[a.CostumeId] = g.MaterialId
		}
	}
	return out
}

// RepeatExchange is what a repeat costume pays from any source: the game
// pays it from the same duplicate exchange as a summon's ("Earned from
// obtaining a duplicate costume.", MGiftText 6), here with the texts derived
// for summon costumes without a row and the awakening stone, but without the
// grade a summon rolls. The general grant path read the bare rows, so a
// Dissenting costume from a gift, exchange or box paid nothing.
func RepeatExchange(dup map[int32][]model.DupExchangeEntry) map[int32][]store.DuplicateExchange {
	out := make(map[int32][]store.DuplicateExchange, len(dup))
	for costumeId, entries := range dup {
		for _, e := range entries {
			out[costumeId] = append(out[costumeId], store.DuplicateExchange{
				PossessionType: model.PossessionType(e.PossessionType), PossessionId: e.PossessionId, Count: e.Count,
			})
		}
	}
	return out
}

// LoadRepeatExchange builds RepeatExchange's map the way the server does
// (runtime.buildCatalogs), for tools that run without it.
func LoadRepeatExchange() (map[int32][]store.DuplicateExchange, error) {
	pool, err := LoadGachaPool()
	if err != nil {
		return nil, err
	}
	pool.PruneUnpairedCostumes()
	dup, err := LoadDupExchange()
	if err != nil {
		return nil, err
	}
	if _, err := EnrichDupExchange(dup, pool); err != nil {
		return nil, err
	}
	AddDupAwakenStones(dup)
	return RepeatExchange(dup), nil
}
