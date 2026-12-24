package masterdata

import (
	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
)

// ExpForLevel is the exp a costume has on reaching level (0 if unknown).
func (c *CostumeCatalog) ExpForLevel(costumeId, level int32) int32 {
	cm, ok := c.Costumes[costumeId]
	if !ok {
		return 0
	}
	thresholds := c.ExpByRarity[cm.RarityType]
	if level < 0 || int(level) >= len(thresholds) {
		return 0
	}
	return thresholds[level]
}

// ApplyAwakenStep is Bunker's name for ApplyAwakenEffect (runtime/granter.go).
func (c *CostumeCatalog) ApplyAwakenStep(user *store.UserState, userCostumeUuid string, costumeId, step int32, nowMillis int64) {
	c.ApplyAwakenEffect(user, userCostumeUuid, costumeId, step, nowMillis)
}

var awakenPriceRows = bunkercache.Value(func() []EntityMCostumeAwakenPriceGroup {
	rows, err := utils.ReadTable[EntityMCostumeAwakenPriceGroup]("m_costume_awaken_price_group")
	if err != nil {
		return nil
	}
	return rows
})

// AwakenStepGold is what one awakening step of a costume costs, and false if
// the game data gives no price. Lunar Tear's AwakenGold has one price for all.
func (c *CostumeCatalog) AwakenStepGold(costumeId, step int32) (int32, bool) {
	row, ok := c.AwakenByCostumeId[costumeId]
	if !ok {
		return 0, false
	}
	return awakenStepPrice(awakenPriceRows(), row.CostumeAwakenPriceGroupId, step)
}

// awakenStepPrice takes the group's row with the highest limit not above step.
func awakenStepPrice(rows []EntityMCostumeAwakenPriceGroup, group, step int32) (gold int32, ok bool) {
	var from int32
	for _, r := range rows {
		if r.CostumeAwakenPriceGroupId == group && r.AwakenStepLowerLimit <= step && (!ok || r.AwakenStepLowerLimit > from) {
			gold, from, ok = r.Gold, r.AwakenStepLowerLimit, true
		}
	}
	return gold, ok && gold >= 0
}
