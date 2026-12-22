package service

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/pvp"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"

	"google.golang.org/grpc/metadata"
)

// An older save has 100 friends on a 5,000-bot ladder. 70 are still valid
// and have already exchanged support today. Exercise the real SQLite store.
func TestLegacyBotFriendSupport(t *testing.T) {
	holder := loadMaster(t)
	var at int64
	for _, season := range holder.Get().Pvp.Seasons {
		if !season.IsInvalid && season.SeasonEndDatetime-season.SeasonStartDatetime > 2*86400000 {
			at = season.SeasonStartDatetime + 3600000
			break
		}
	}
	setClock(t, at)
	season, ok := pvp.SeasonAt(holder.Get().Pvp.Seasons, gametime.NowMillis())
	if !ok {
		t.Fatal("need a season")
	}
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	st := sqlite.New(db, time.Now)
	uid, err := st.CreateUser("friends-test", model.DefaultPlatform)
	if err != nil {
		t.Fatal(err)
	}
	session, err := st.CreateSession("friends-test", time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	ctx := metadata.NewIncomingContext(context.Background(), metadata.Pairs("x-apb-session-key", session.SessionKey))
	if err := st.OpenPvpSeason(season.PvpSeasonId, false, at); err != nil {
		t.Fatal(err)
	}
	bots := make([]store.PvpBot, pvp.LadderSize)
	for i := range bots {
		bots[i].Deck = []byte{1}
	}
	if err := st.CreatePvpBotLadder(season.PvpSeasonId, bots); err != nil {
		t.Fatal(err)
	}
	const initial = 250000
	_, err = st.UpdateUser(uid, func(u *store.UserState) {
		u.Status.StaminaMilliValue = initial
		f := &u.Ext.Friends
		f.Day, f.TotalSent = gametime.StartOfDayMillis(), 270
		for i := 0; i < 70; i++ {
			id := pvp.BotFriendId(3999 - i)
			f.Friends = append(f.Friends, id)
			f.Sent = append(f.Sent, id)
			f.Received = append(f.Received, id)
		}
		for i := 0; i < 30; i++ {
			f.Friends = append(f.Friends, pvp.BotFriendId(4999-i))
		}
	})
	if err != nil {
		t.Fatal(err)
	}
	srv := NewFriendServiceServer(st, st, holder, st)
	list := func() *pb.GetFriendListResponse {
		t.Helper()
		r, err := srv.GetFriendList(ctx, &pb.GetFriendListRequest{})
		if err != nil {
			t.Fatal(err)
		}
		return r
	}
	before := list()
	take, err := srv.BulkReceiveCheer(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(before.FriendUser) != 100 || before.ReceivedCheerCount != 70 || len(take.PlayerId) != 30 {
		t.Fatalf("visible=%d/100, already received=%d/100, Take All=%d (want 30)", len(before.FriendUser), before.ReceivedCheerCount, len(take.PlayerId))
	}
	seen := map[int64]bool{}
	for i, bot := range before.FriendUser {
		if seen[bot.PlayerId] || bot.StaminaReceived != (i < 70) || bot.CheerSent != (i < 70) {
			t.Fatalf("bad friend at %d: %+v", i, bot)
		}
		seen[bot.PlayerId] = true
	}
	again, err := srv.BulkReceiveCheer(ctx, nil)
	if err != nil || len(again.PlayerId) != 0 {
		t.Fatalf("repeat claim: %v, %v", again, err)
	}
	got, err := st.LoadUser(uid)
	if err != nil || got.Status.StaminaMilliValue != initial+30000 {
		t.Fatalf("stamina after taking: %d %v", got.Status.StaminaMilliValue, err)
	}
	sent, err := srv.BulkCheerFriend(ctx, nil)
	if err != nil || len(sent.PlayerId) != 30 {
		t.Fatalf("send: %v, %v", sent, err)
	}
	after := list()
	if after.ReceivedCheerCount != 100 || after.SendCheerCount != 100 {
		t.Fatal("wrong daily counters")
	}
	got, err = st.LoadUser(uid)
	if err != nil || got.Ext.Friends.TotalSent != 300 || got.Status.StaminaMilliValue != initial+60000 {
		t.Fatalf("after sending: total=%d stamina=%d %v", got.Ext.Friends.TotalSent, got.Status.StaminaMilliValue, err)
	}
	// A full list must not report successful additions that give no support.
	if _, err := srv.SendFriendRequest(ctx, &pb.SendFriendRequestRequest{PlayerId: store.PvpBotIdBase + 101}); err == nil {
		t.Fatal("full list accepted another friend")
	}
	// A removed bot does not get another cheer on the same day.
	target := after.FriendUser[80].PlayerId
	if _, err := srv.DeleteFriend(ctx, &pb.DeleteFriendRequest{PlayerId: target}); err != nil || len(list().FriendUser) != 99 {
		t.Fatalf("delete: %v", err)
	}
	if _, err := srv.SendFriendRequest(ctx, &pb.SendFriendRequestRequest{PlayerId: target}); err != nil || len(list().FriendUser) != 100 {
		t.Fatalf("add: %v", err)
	}
	if more, err := srv.BulkReceiveCheer(ctx, nil); err != nil || len(more.PlayerId) != 0 {
		t.Fatalf("re-add: %v %v", more, err)
	}
	setClock(t, at+86400000)
	if next, err := srv.BulkReceiveCheer(ctx, nil); err != nil || len(next.PlayerId) != 100 {
		t.Fatalf("reset: %v %v", next, err)
	}

	// A healthy 70-friend save must remain at 70 until a new request is made.
	_, err = st.UpdateUser(uid, func(u *store.UserState) {
		f := &u.Ext.Friends
		f.Friends = f.Friends[:70]
		f.Received = append([]int64(nil), f.Friends...)
	})
	if err != nil || len(list().FriendUser) != 70 {
		t.Fatalf("healthy list changed: %v", err)
	}
	newID := store.PvpBotIdBase + 101
	if _, err := srv.SendFriendRequest(ctx, &pb.SendFriendRequestRequest{PlayerId: newID}); err != nil || len(list().FriendUser) != 71 {
		t.Fatalf("adding friend 71: %v", err)
	}
	if added, err := srv.BulkReceiveCheer(ctx, nil); err != nil || len(added.PlayerId) != 1 || added.PlayerId[0] != newID {
		t.Fatalf("new friend's support: %v %v", added, err)
	}
}
