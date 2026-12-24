package masterdata

import (
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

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

// RoomDropsOut says whether the pile is out in Mama's Room. The game shows it
// there only while the story has no next scene to play, whatever the server
// sends; until then it builds up unseen.
func (f *PortalCageFruit) RoomDropsOut(q store.MainQuestState, now int64) bool {
	return f.Story == nil || !f.Story.HasNext(q.CurrentQuestSceneId, q.HeadQuestSceneId, now)
}

// firstRoomDropDue says whether the game waits for the first pickup, with the
// pile out. It made that one for a single light, whatever the pile holds: its
// map counts one, and the room takes one away and leaves any others behind.
func (f *PortalCageFruit) firstRoomDropDue(u store.UserState, now int64) bool {
	const collected = 10 // the tutorial's phase after the first pickup
	return f.Story != nil && f.RoomDropsOut(u.MainQuest, now) &&
		u.Tutorials[int32(model.TutorialTypePortalCageDropItem)].ProgressPhase < collected
}

// roomStock is how many items a pickup gives: all that have piled up, and at
// least one the first time, however new the save is.
func (f *PortalCageFruit) roomStock(u store.UserState, now int64) int32 {
	pile := FruitStock(now, RoomDropStart(u), f.IntervalMinutes, f.MaxStock)
	never := u.PortalCageStatus.DropItemStartDatetime == 0 && u.Gimmick.OrnamentProgress[RoomDropKey].BaseDatetime == 0
	if pile == 0 && never && f.firstRoomDropDue(u, now) {
		return 1
	}
	return pile
}

// RoomStatus is the pile as the game is told of it: when it began, how many
// lights lie in the room, and the version of that row. The game's map counts
// the pile from its start alone and never asks whether the room shows it, so
// while the story goes on the start is 0, which the game takes as not begun.
// Otherwise the map reports lost items the room doesn't have.
func (f *PortalCageFruit) RoomStatus(u store.UserState, now int64) (start int64, count int32, version int64) {
	start, count = RoomDropStart(u), f.Stock(u, now)
	version = max(u.PortalCageStatus.LatestVersion, min(now, start+int64(count)*int64(f.IntervalMinutes)*60000))
	if !f.RoomDropsOut(u.MainQuest, now) {
		start = 0
	}
	if f.firstRoomDropDue(u, now) {
		count = min(count, 1) // one light, which gives the whole pile
	}
	return start, count, version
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
