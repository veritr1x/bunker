package service

import (
	"context"
	"log"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"

	"google.golang.org/protobuf/types/known/timestamppb"
)

// Bunker: the Arena's bots as friends (pvp/bunker_friends.go), next to
// upstream's friends between players. Bots show as recommended players,
// accept a friend request at once and send support every day. Cheering them
// counts for the "Send a friend support" missions (Ext.Friends.TotalSent).

// botFriendWorld is this season's ladder, read for bot friends.
type botFriendWorld struct {
	arena    store.PvpRepository
	places   store.PvpBotAtPlace
	position store.PvpLadderPositions
	seasonId int32
	userId   int64
}

func (s *FriendServiceServer) botWorld(userId int64) (botFriendWorld, bool) {
	arena, ok := s.friends.(store.PvpRepository)
	if !ok {
		return botFriendWorld{}, false
	}
	places, ok1 := s.friends.(store.PvpBotAtPlace)
	position, ok2 := s.friends.(store.PvpLadderPositions)
	if !ok1 || !ok2 {
		return botFriendWorld{}, false
	}
	season, active := pvp.SeasonAt(s.holder.Get().Pvp.Seasons, gametime.NowMillis())
	if !active {
		return botFriendWorld{}, false
	}
	return botFriendWorld{arena: withStoryFriends(arena, s.holder), places: places, position: position, seasonId: season.PvpSeasonId, userId: userId}, true
}

// botId is the bot now at saved friend id's ladder place.
func (w botFriendWorld) botId(friendId int64) (int64, bool) {
	place, ok := pvp.BotFriendPlace(friendId)
	if !ok {
		return 0, false
	}
	id, ok, err := w.places.PvpBotAtPlace(w.seasonId, place)
	return id, err == nil && ok
}

// friendId is the saved friend id of a bot the client names.
func (w botFriendWorld) friendId(botId int64) (int64, bool) {
	place, ok, err := w.position.PvpBotPosition(botId)
	if err != nil || !ok {
		return 0, false
	}
	return pvp.BotFriendId(place), true
}

func (w botFriendWorld) user(botId int64) (*pb.User, bool) {
	bot, ok, err := w.arena.PvpBot(botId)
	if err != nil || !ok {
		return nil, false
	}
	// Seen within the last few hours, a different time for each.
	lastLogin := time.UnixMilli(gametime.NowMillis() - (botId%240)*60*1000)
	return &pb.User{PlayerId: botId, UserName: bot.Name, LastLoginDatetime: timestamppb.New(lastLogin),
		MaxDeckPower: bot.DeckPower, FavoriteCostumeId: bot.MostPowerfulCostumeId, Level: bot.Level}, true
}

// botFriendState is the player's bot friends, with room left under the friend limit.
func (s *FriendServiceServer) botFriendState(userId int64) (store.FriendState, []int64, int, error) {
	user, err := s.users.LoadUser(userId)
	if err != nil {
		return store.FriendState{}, nil, 0, err
	}
	list, err := s.friends.FriendList(userId, gametime.StartOfDayMillis())
	if err != nil {
		return store.FriendState{}, nil, 0, err
	}
	room := s.limits().MaxFriends - len(list.Friends)
	f := user.Ext.Friends
	return f, pvp.BotFriends(&f, room), room - len(f.Friends), nil
}

// appendBotFriends adds the bot friends to a friend list.
func (s *FriendServiceServer) appendBotFriends(resp *pb.GetFriendListResponse, userId int64) {
	w, ok := s.botWorld(userId)
	if !ok {
		return
	}
	f, friends, _, err := s.botFriendState(userId)
	if err != nil {
		return
	}
	day := gametime.StartOfDayMillis()
	for _, id := range friends {
		botId, ok := w.botId(id)
		if !ok {
			continue
		}
		u, ok := w.user(botId)
		if !ok {
			continue
		}
		sent, received := pvp.CheerStatus(&f, id, day)
		resp.FriendUser = append(resp.FriendUser, &pb.FriendUser{
			PlayerId: u.PlayerId, UserName: u.UserName, LastLoginDatetime: u.LastLoginDatetime,
			MaxDeckPower: u.MaxDeckPower, FavoriteCostumeId: u.FavoriteCostumeId, Level: u.Level,
			CheerReceived: true, CheerSent: sent, StaminaReceived: received,
		})
	}
	resp.SendCheerCount += int32(pvp.SentToday(&f, day))
	resp.ReceivedCheerCount += int32(pvp.ReceivedToday(&f, day))
}

// appendBotRecommendations fills recommended users with bots near the
// player's Arena points who are not friends yet.
func (s *FriendServiceServer) appendBotRecommendations(users []*pb.User, userId int64) []*pb.User {
	w, ok := s.botWorld(userId)
	if !ok || len(users) >= recommendedUsersMax {
		return users
	}
	_, friends, _, err := s.botFriendState(userId)
	if err != nil {
		return users
	}
	var exclude []int64
	for _, id := range friends {
		if botId, ok := w.botId(id); ok {
			exclude = append(exclude, botId)
		}
	}
	point := pvp.FlatStartPoints
	if entry, found, err := w.arena.PvpEntry(w.seasonId, userId); err == nil && found {
		point = entry.PvpPoint
	}
	candidates, err := w.arena.PvpBotCandidates(w.seasonId, store.PvpPointRange{Lower: point - 1500, Upper: point + 1500}, exclude, recommendedUsersMax-len(users))
	if err != nil {
		return users
	}
	for _, c := range candidates {
		if len(users) >= recommendedUsersMax {
			break
		}
		if u, ok := w.user(c.BotId); ok {
			users = append(users, u)
		}
	}
	return users
}

// botFriendRequest makes a bot a friend at once.
func (s *FriendServiceServer) botFriendRequest(ctx context.Context, botId int64) {
	userId := CurrentUserId(ctx, s.users, s.sessions)
	w, ok := s.botWorld(userId)
	if !ok {
		return
	}
	id, ok := w.friendId(botId)
	if !ok {
		return
	}
	_, _, room, err := s.botFriendState(userId)
	if err != nil {
		return
	}
	added := false
	s.users.UpdateUser(userId, func(u *store.UserState) { added = pvp.AddBotFriend(&u.Ext.Friends, id, room) })
	log.Printf("[FriendService] SendFriendRequest: bot %d accepted=%v", botId, added)
}

func (s *FriendServiceServer) deleteBotFriend(ctx context.Context, botId int64) {
	userId := CurrentUserId(ctx, s.users, s.sessions)
	if w, ok := s.botWorld(userId); ok {
		if id, ok := w.friendId(botId); ok {
			s.users.UpdateUser(userId, func(u *store.UserState) { pvp.RemoveBotFriend(&u.Ext.Friends, id) })
		}
	}
}

// cheerBots sends (send) or takes support with the bot friends named, or all
// of them when botIds is nil; it answers the bots it did.
func (s *FriendServiceServer) cheerBots(userId int64, botIds []int64, send bool) []int64 {
	w, ok := s.botWorld(userId)
	if !ok {
		return nil
	}
	list, err := s.friends.FriendList(userId, gametime.StartOfDayMillis())
	if err != nil {
		return nil
	}
	_, friends, _, err := s.botFriendState(userId)
	if err != nil {
		return nil
	}
	ids := map[int64]int64{} // friend id -> bot id
	if botIds == nil {
		for _, id := range friends {
			if botId, ok := w.botId(id); ok {
				ids[id] = botId
			}
		}
	} else {
		for _, botId := range botIds {
			if id, ok := w.friendId(botId); ok {
				ids[id] = botId
			}
		}
	}
	limits := s.limits()
	day := gametime.StartOfDayMillis()
	var done []int64
	s.users.UpdateUser(userId, func(u *store.UserState) {
		f := &u.Ext.Friends
		for _, id := range friends {
			botId, ok := ids[id]
			if !ok {
				continue
			}
			if send {
				if pvp.CheerBot(f, id, day, friends, limits.MaxSendCheers-list.SentCheerCount-pvp.SentToday(f, day)) {
					done = append(done, botId)
				}
			} else if pvp.ReceiveBotCheer(f, id, day, friends, limits.MaxReceiveCheers-list.ReceivedCheerCount-pvp.ReceivedToday(f, day)) {
				done = append(done, botId)
			}
		}
	})
	if len(done) > 0 {
		if send {
			s.recordCheersSent(userId, len(done))
		}
		s.grantCheerStamina(userId, len(done))
	}
	return done
}
