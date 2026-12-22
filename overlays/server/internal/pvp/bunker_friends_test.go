package pvp

import (
	"testing"

	"lunar-tear/server/internal/store"
)

func TestRestoreBotFriends(t *testing.T) {
	live, old, removed := BotFriendId(3999), BotFriendId(4000), BotFriendId(3998)
	f := store.FriendState{
		Friends:  []int64{old, live, BotFriendId(4999)},
		Sent:     []int64{removed, old},
		Received: []int64{live, old},
		Day:      100, TotalSent: 102,
	}
	RestoreBotFriends(&f)
	if f.Friends[1] != live || f.Sent[0] != removed || f.Received[0] != live || f.TotalSent != 102 || f.Day != 100 {
		t.Fatalf("changed active friends or daily history: %+v", f)
	}
	for j, id := range f.Friends {
		if _, ok := BotFriendPlace(id); !ok || id == removed {
			t.Fatalf("bad place %v", id)
		}
		sent, received := CheerStatus(&f, id, 100)
		if sent != (j == 0) || received != (j != 2) {
			t.Fatalf("wrong cheer flags for %d: %+v", id, f)
		}
	}
	after := f.Clone()
	RestoreBotFriends(&f)
	if !f.Equal(after) {
		t.Fatal("restoring twice changed friends")
	}
}
