package service

// The gold and materials of one upgrade, checked as a whole before any of it
// is spent (Lunar Tear aa3c654, "Validate upgrade requests").

import (
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

type upgradeCost struct {
	materials map[int32]int32
	gold      int32
}

func newUpgradeCost() *upgradeCost {
	return &upgradeCost{materials: map[int32]int32{}}
}

func (c *upgradeCost) addMaterial(materialId, count int32) {
	c.materials[materialId] += count
}

func (c *upgradeCost) affordable(user *store.UserState, goldId int32) bool {
	if !store.HasPossession(user, model.PossessionTypeConsumableItem, goldId, c.gold) {
		return false
	}

	for materialId, count := range c.materials {
		if !store.HasPossession(user, model.PossessionTypeMaterial, materialId, count) {
			return false
		}
	}

	return true
}

func (c *upgradeCost) pay(user *store.UserState, goldId int32) {
	for materialId, count := range c.materials {
		user.Materials[materialId] -= count
		if user.Materials[materialId] <= 0 {
			delete(user.Materials, materialId)
		}
	}
	user.ConsumableItems[goldId] -= c.gold
}
