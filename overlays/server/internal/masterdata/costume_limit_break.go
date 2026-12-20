package masterdata

import (
	"fmt"

	"lunar-tear/server/internal/utils"
)

// CostumeLimitBreakMaterials are what an ascension takes: the costume's own
// pieces or its rarity's generic ones (Lunar Tear aa3c654).
type CostumeLimitBreakMaterials struct {
	byGroup       map[int32][]EntityMCostumeLimitBreakMaterialGroup
	byRarityGroup map[int32][]EntityMCostumeLimitBreakMaterialRarityGroup
	rarityGroup   map[int32]int32
}

func loadCostumeLimitBreakMaterials(rarities []EntityMCostumeRarity) (CostumeLimitBreakMaterials, error) {
	m := CostumeLimitBreakMaterials{
		byGroup:       map[int32][]EntityMCostumeLimitBreakMaterialGroup{},
		byRarityGroup: map[int32][]EntityMCostumeLimitBreakMaterialRarityGroup{},
		rarityGroup:   map[int32]int32{},
	}
	own, err := utils.ReadTable[EntityMCostumeLimitBreakMaterialGroup]("m_costume_limit_break_material_group")
	if err != nil {
		return m, fmt.Errorf("load costume limit break material group table: %w", err)
	}
	generic, err := utils.ReadTable[EntityMCostumeLimitBreakMaterialRarityGroup]("m_costume_limit_break_material_rarity_group")
	if err != nil {
		return m, fmt.Errorf("load costume limit break material rarity group table: %w", err)
	}
	for _, r := range rarities {
		if _, ok := m.rarityGroup[r.RarityType]; !ok {
			m.rarityGroup[r.RarityType] = r.CostumeLimitBreakMaterialRarityGroupId
		}
	}
	for _, row := range own {
		m.byGroup[row.CostumeLimitBreakMaterialGroupId] = append(m.byGroup[row.CostumeLimitBreakMaterialGroupId], row)
	}
	for _, row := range generic {
		m.byRarityGroup[row.CostumeLimitBreakMaterialRarityGroupId] = append(m.byRarityGroup[row.CostumeLimitBreakMaterialRarityGroupId], row)
	}
	return m, nil
}

// LimitBreakMaterials are the materials an ascension of costume accepts, in
// any mix, and how many it takes in all.
func (c *CostumeCatalog) LimitBreakMaterials(costume EntityMCostume) (accepted map[int32]bool, count int32) {
	accepted = map[int32]bool{}
	m := c.LimitBreakMats
	for _, row := range m.byRarityGroup[m.rarityGroup[costume.RarityType]] {
		accepted[row.MaterialId] = true
		count = row.Count
	}
	for _, row := range m.byGroup[costume.CostumeLimitBreakMaterialGroupId] {
		accepted[row.MaterialId] = true
		count = row.Count
	}
	return accepted, count
}
