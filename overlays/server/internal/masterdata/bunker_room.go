package masterdata

import "lunar-tear/server/internal/store"

// Both catalogs use this map-only ornament for Mama's Room. The scene
// collects the same pile via PortalCageService instead of a map tap.
const RoomDropID = 81001001

var RoomDropKey = store.GimmickOrnamentKey{
	GimmickSequenceScheduleId: 800101, GimmickSequenceId: 800101,
	GimmickId: RoomDropID, GimmickOrnamentIndex: 1,
}

// Older saves can have two different last-collection times. Honor the
// newer tap, including saves with only the map or only the scene record.
func RoomDropStart(u store.UserState) int64 {
	start := max(u.PortalCageStatus.DropItemStartDatetime, u.Gimmick.OrnamentProgress[RoomDropKey].BaseDatetime)
	if start == 0 {
		return u.RegisterDatetime
	}
	return start
}

func CollectRoomDrop(u *store.UserState, now int64) {
	u.PortalCageStatus.DropItemStartDatetime = now
	u.PortalCageStatus.CurrentDropItemCount = 0
	u.PortalCageStatus.LatestVersion = now
	if u.Gimmick.Progress == nil {
		u.Gimmick.Progress = make(map[store.GimmickKey]store.GimmickProgressState)
	}
	if u.Gimmick.OrnamentProgress == nil {
		u.Gimmick.OrnamentProgress = make(map[store.GimmickOrnamentKey]store.GimmickOrnamentProgressState)
	}
	k := store.GimmickKey{GimmickSequenceScheduleId: RoomDropKey.GimmickSequenceScheduleId,
		GimmickSequenceId: RoomDropKey.GimmickSequenceId, GimmickId: RoomDropID}
	u.Gimmick.Progress[k] = store.GimmickProgressState{Key: k, StartDatetime: now, LatestVersion: now}
	u.Gimmick.OrnamentProgress[RoomDropKey] = store.GimmickOrnamentProgressState{Key: RoomDropKey, BaseDatetime: now, LatestVersion: now}
}
