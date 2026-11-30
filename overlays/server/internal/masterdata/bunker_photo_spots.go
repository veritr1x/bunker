package masterdata

// Bunker: a photo spot is a cage ornament without a reward
// (CageOrnamentRewardId 0). The game lists the photos taken in the Photo App
// from the player's ornament rows, picking those whose ornament has no reward.

// IsPhotoSpot reports whether cageOrnamentId is a photo spot.
func (c *CageOrnamentCatalog) IsPhotoSpot(cageOrnamentId int32) bool {
	if c == nil {
		return false
	}
	rewardId, ok := c.ornamentToRewardId[cageOrnamentId]
	return ok && rewardId == 0
}

// CageOrnamentCatalogForTest is a catalog of ornaments by their reward id.
func CageOrnamentCatalogForTest(ornamentToRewardId map[int32]int32) *CageOrnamentCatalog {
	return &CageOrnamentCatalog{ornamentToRewardId: ornamentToRewardId, rewards: map[int32]CageOrnamentReward{}}
}
