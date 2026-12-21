package pvp

// Bunker: bots as friends. A player alone on Bunker still has friends: the
// Arena's bots accept a friend request at once and send support every day, as
// an active friend would; story friends (bunker_story.go) are friends while
// that mod is on. A bot friend is saved by its place on the ladder
// (BotFriendId), as Bunker's computer players were before upstream's Arena,
// so friends stay friends across seasons and ladder rebuilds: each season the
// bot at that place is the friend. The game's limits (m_config
// USER_FRIEND_*) count bot and player friends together.

import (
	"slices"

	"lunar-tear/server/internal/store"
)

// BotFriendIdBase: ladder place i (0 = top) is friend BotFriendIdBase+i+1.
const BotFriendIdBase int64 = 9_000_000_000

// BotFriendId is the saved friend id of ladder place i.
func BotFriendId(place int) int64 { return BotFriendIdBase + int64(place) + 1 }

// BotFriendPlace is a saved friend id's ladder place.
func BotFriendPlace(id int64) (int, bool) {
	if id <= BotFriendIdBase || id > BotFriendIdBase+LadderSize {
		return 0, false
	}
	return int(id - BotFriendIdBase - 1), true
}

// BotFriends are the player's bot friends: the saved ones, then the story
// friends while the mod is on, while room allows.
func BotFriends(f *store.FriendState, room int) []int64 {
	out := slices.Clone(f.Friends)
	if !StoryOn() {
		return out
	}
	for i := range StoryCharacters {
		if len(out) >= room {
			break
		}
		if id := BotFriendId(i); !slices.Contains(out, id) {
			out = append(out, id)
		}
	}
	return out
}

func newCheerDay(f *store.FriendState, day int64) {
	if f.Day != day {
		f.Day, f.Sent, f.Received = day, nil, nil
	}
}

// CheerStatus is what the friend list shows for one bot friend today.
func CheerStatus(f *store.FriendState, id, day int64) (sent, received bool) {
	if f.Day != day {
		return false, false
	}
	return slices.Contains(f.Sent, id), slices.Contains(f.Received, id)
}

// SentToday and ReceivedToday are the day's cheer counts with bots.
func SentToday(f *store.FriendState, day int64) int {
	if f.Day != day {
		return 0
	}
	return len(f.Sent)
}

func ReceivedToday(f *store.FriendState, day int64) int {
	if f.Day != day {
		return 0
	}
	return len(f.Received)
}

// AddBotFriend makes ladder place id a friend if there is room.
func AddBotFriend(f *store.FriendState, id int64, room int) bool {
	if _, ok := BotFriendPlace(id); !ok || slices.Contains(BotFriends(f, room+len(f.Friends)), id) || room <= 0 {
		return false
	}
	f.Friends = append(f.Friends, id)
	return true
}

// RemoveBotFriend drops a bot friend. Today's cheers stay counted.
func RemoveBotFriend(f *store.FriendState, id int64) {
	f.Friends = slices.DeleteFunc(f.Friends, func(v int64) bool { return v == id })
}

// CheerBot sends support to a bot friend: once a day each, while room (the
// day's sends left) allows.
func CheerBot(f *store.FriendState, id, day int64, friends []int64, room int) bool {
	newCheerDay(f, day)
	if !slices.Contains(friends, id) || slices.Contains(f.Sent, id) || room <= 0 {
		return false
	}
	f.Sent = append(f.Sent, id)
	return true
}

// ReceiveBotCheer takes a bot friend's support (every bot friend sends one a
// day) while room (the day's receipts left) allows.
func ReceiveBotCheer(f *store.FriendState, id, day int64, friends []int64, room int) bool {
	newCheerDay(f, day)
	if !slices.Contains(friends, id) || slices.Contains(f.Received, id) || room <= 0 {
		return false
	}
	f.Received = append(f.Received, id)
	return true
}
