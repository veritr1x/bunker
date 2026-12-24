package masterdata

import (
	"fmt"
	"lunar-tear/server/internal/masterdata/memorydb"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"os"
	"testing"
)

func TestRoomDropSharedClock(t *testing.T) {
	const hour int64 = 3600000
	const now int64 = 1800000000000
	fruit := PortalCageFruit{MaxStock: 3, IntervalMinutes: 480}
	u := store.UserState{RegisterDatetime: now - hour}
	if fruit.Stock(u, now) != 0 || RoomDropStart(u) != u.RegisterDatetime {
		t.Fatal("new player starts with a full map pile")
	}
	CollectRoomDrop(&u, now-9*hour)
	u.PortalCageStatus.DropItemStartDatetime = now - 48*hour
	if fruit.Stock(u, now) != 1 {
		t.Fatal("ignored recent ornament collection")
	}
	u.PortalCageStatus.DropItemStartDatetime = now - hour
	if fruit.Stock(u, now) != 0 {
		t.Fatal("ignored recent room collection")
	}
	CollectRoomDrop(&u, now)
	if u.Gimmick.OrnamentProgress[RoomDropKey].BaseDatetime != now || fruit.Stock(u, now+8*hour-1) != 0 || fruit.Stock(u, now+8*hour) != 1 || fruit.Stock(u, now+24*hour) != 3 {
		t.Fatal("room refill mismatch")
	}
}

// The game's map counts the pile from its start and says lost items are piling
// up; the room shows them only once the story has no next scene. The start is
// held back until then, so the two agree.
func TestRoomPileWaitsForTheStorysEnd(t *testing.T) {
	const hour int64 = 3600000
	const now int64 = 1800000000000
	fruit := PortalCageFruit{MaxStock: 3, IntervalMinutes: 480, Story: testStoryPath()}
	registered := now - 48*hour
	at := func(scene int32) store.UserState {
		u := store.UserState{RegisterDatetime: registered, Tutorials: pastTheFirstPickup}
		u.MainQuest.CurrentQuestSceneId, u.MainQuest.HeadQuestSceneId = scene, scene
		return u
	}
	check := func(name string, u store.UserState, now, wantStart int64, wantCount int32) {
		t.Helper()
		if start, count, version := fruit.RoomStatus(u, now); start != wantStart || count != wantCount || version > now {
			t.Errorf("%s: start %d, %d items, version %d; want start %d, %d items", name, start, count, version, wantStart, wantCount)
		}
	}
	// Until the end the pile fills up unseen, and is there at once at the end.
	check("mid-story", at(300), now, 0, 3)
	check("a chapter's end", at(201), now, 0, 3)
	check("the end", at(801), now, registered, 3)
	done := at(801)
	CollectRoomDrop(&done, now)
	check("collected", done, now, now, 0)
	check("collected, a day later", done, now+24*hour, now, 3)
	// A chapter that opens later puts the pile away again.
	fruit.Story.Chapters[1][1].StartDatetime = now + hour
	check("caught up with the story", at(201), now, registered, 3)
	check("the next chapter opened", at(201), now+hour, 0, 3)
}

var pastTheFirstPickup = map[int32]store.TutorialProgressState{int32(model.TutorialTypePortalCageDropItem): {ProgressPhase: 10}}

// The game made the first pickup for one light: its map counts one, and the
// room takes one away and leaves any others behind. So there is one, however new
// the save is (Story Jump), and it gives all that has piled up.
func TestFirstRoomPickupIsOneLight(t *testing.T) {
	const hour int64 = 3600000
	const now int64 = 1800000000000
	fruit := PortalCageFruit{MaxStock: 3, IntervalMinutes: 480, Story: testStoryPath()}
	at := func(scene int32, age int64) store.UserState {
		u := store.UserState{RegisterDatetime: now - age*hour}
		u.MainQuest.CurrentQuestSceneId, u.MainQuest.HeadQuestSceneId = scene, scene
		return u
	}
	check := func(name string, u store.UserState, now int64, items, lights int32) {
		t.Helper()
		_, shown, _ := fruit.RoomStatus(u, now)
		if got := fruit.Stock(u, now); got != items || shown != lights {
			t.Errorf("%s: %d items in %d lights, want %d in %d", name, got, shown, items, lights)
		}
	}
	for age, items := range map[int64]int32{0: 1, 1: 1, 8: 1, 15: 1, 16: 2, 23: 2, 24: 3, 1000: 3} {
		u := at(801, age)
		name := fmt.Sprintf("%d hours old", age)
		check(name, u, now, items, 1)
		CollectRoomDrop(&u, now)
		check(name+", picked up", u, now, 0, 0)
		// The game records its introduction only after the pickup, and may be closed before that.
		check(name+", picked up without the introduction", u, now+16*hour, 2, 1)
		u.Tutorials = pastTheFirstPickup
		check(name+", 16 hours after the first pickup", u, now+16*hour, 2, 2)
	}
	check("mid-story after an hour", at(300, 1), now, 0, 0)
	past := at(801, 1)
	past.Tutorials = pastTheFirstPickup
	check("an hour old, past the first pickup", past, now, 0, 0)
}

// The save code tells lost items from other spots by their id alone
// (model.IsLostItems). In both game versions those are the piles that fill up
// over time, and no others.
func TestLostItemsById(t *testing.T) {
	ran := false
	for _, env := range []string{"BUNKER_TEST_MASTER", "BUNKER_TEST_MASTER_JP"} {
		master := os.Getenv(env)
		if master == "" {
			continue
		}
		ran = true
		if err := memorydb.Init(master); err != nil {
			t.Fatal(err)
		}
		intervals, ok := readGimmickTable[EntityMGimmickInterval]("m_gimmick_interval", "lost items")
		if !ok {
			t.Fatal("no m_gimmick_interval")
		}
		fills := map[int32]bool{}
		for _, r := range intervals {
			fills[r.GimmickId] = true
		}
		types := loadGimmickTypes().byGimmick
		if len(fills) == 0 || len(types) <= len(fills) || !fills[RoomDropID] {
			t.Fatalf("%s: %d spots, %d fill up", env, len(types), len(fills))
		}
		for id, kind := range types {
			if model.IsLostItems(id) != fills[id] {
				t.Errorf("%s: spot %d (type %d) taken for lost items: %v", env, id, kind, !fills[id])
			}
		}
	}
	if !ran {
		t.Skip("BUNKER_TEST_MASTER and BUNKER_TEST_MASTER_JP not set")
	}
}
