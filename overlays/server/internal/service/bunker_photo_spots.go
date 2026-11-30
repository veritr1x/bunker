package service

import (
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/store"
)

// Bunker: the game reports a photo taken at a photo spot with RecordAccess,
// and the Photo App lists the photo spots the player has an ornament row for.
// A photo spot has no reward, so its row marks nothing as received; ornaments
// with a reward get their row from ReceiveReward only.

// recordPhoto keeps the photo of a photo spot; other ornaments are left alone.
func recordPhoto(cat *masterdata.CageOrnamentCatalog, user *store.UserState, cageOrnamentId int32, nowMillis int64) {
	if !cat.IsPhotoSpot(cageOrnamentId) {
		return
	}
	if _, taken := user.CageOrnamentRewards[cageOrnamentId]; taken {
		return
	}
	user.CageOrnamentRewards[cageOrnamentId] = store.CageOrnamentRewardState{
		CageOrnamentId:      cageOrnamentId,
		AcquisitionDatetime: nowMillis,
		LatestVersion:       nowMillis,
	}
}
