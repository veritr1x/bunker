package interceptor

import (
	"context"
	"errors"
	"os"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/proto"
)

func numberedCall(session, number string) (context.Context, *badgeStream) {
	stream := new(badgeStream)
	md := metadata.Pairs("x-apb-session-key", session, "x-apb-request-id", number)
	ctx := metadata.NewIncomingContext(context.Background(), md)
	return grpc.NewContextWithServerTransportStream(ctx, stream), stream
}

func TestRetriesBasket(t *testing.T) {
	guard := RetryChanges()
	info := &grpc.UnaryServerInfo{FullMethod: pb.ShopService_Buy_FullMethodName}
	balance := 100
	buy := func(context.Context, any) (any, error) {
		balance -= 10
		return &pb.BuyResponse{DiffUserData: map[string]*pb.DiffData{"IUserShopItem": {UpdateRecordsJson: "[{}]"}}}, nil
	}
	for i, tc := range []struct {
		session, number string
		item            int32
		left            int
	}{
		{"a", "1", 17, 90}, {"a", "1", 17, 90}, {"a", "2", 17, 80}, {"b", "1", 17, 70},
		{"b", "1", 18, 60}, {"b", "0", 17, 50}, {"b", "0", 17, 40}, {"b", "", 17, 30}, {"b", "", 17, 20},
	} {
		ctx, stream := numberedCall(tc.session, tc.number)
		items := map[int32]int32{tc.item: 1, 9: 2}
		if i == 1 {
			items = map[int32]int32{9: 2, tc.item: 1}
		}
		res, err := guard(ctx, &pb.BuyRequest{ShopItems: items}, info, buy)
		if err != nil || balance != tc.left {
			t.Fatalf("delivery %d: %v, balance %d", i, err, balance)
		}
		delta := res.(*pb.BuyResponse).DiffUserData["IUserShopItem"]
		if delta.UpdateRecordsJson != "[{}]" {
			t.Fatal("shared reply was mutated")
		}
		delta.UpdateRecordsJson = "changed"
		if i == 1 {
			names := stream.trailer.Get("x-apb-update-user-data-names")
			if len(names) != 1 || names[0] != "IUserShopItem" {
				t.Fatal(names)
			}
		}
	}
}

func TestRetriesConcurrent(t *testing.T) {
	guard := RetryChanges()
	for _, tc := range []struct {
		method     string
		req, reply proto.Message
	}{
		{pb.GachaService_Draw_FullMethodName, &pb.DrawRequest{ExecCount: 10}, &pb.DrawResponse{}},
		{pb.CostumeService_Awaken_FullMethodName, &pb.AwakenRequest{UserCostumeUuid: "a"}, &pb.AwakenResponse{}},
		{pb.PartsService_Sell_FullMethodName, &pb.PartsSellRequest{}, &pb.PartsSellResponse{DiffUserData: map[string]*pb.DiffData{"IUserParts": {}}}},
	} {
		info := &grpc.UnaryServerInfo{FullMethod: tc.method}
		var paid atomic.Int32
		began, release := make(chan struct{}), make(chan struct{})
		apply := func(context.Context, any) (any, error) {
			if paid.Add(1) == 1 {
				close(began)
			}
			<-release
			return proto.Clone(tc.reply), nil
		}
		var group sync.WaitGroup
		for i := 0; i < 12; i++ {
			group.Go(func() {
				ctx, _ := numberedCall("player", "7")
				got, err := guard(ctx, proto.Clone(tc.req), info, apply)
				if err != nil || !proto.Equal(got.(proto.Message), tc.reply) {
					t.Error(got, err)
				}
			})
		}
		<-began
		ctx, _ := numberedCall("player", "7")
		cancelled, cancel := context.WithCancel(ctx)
		cancel()
		_, err := guard(cancelled, tc.req, info, apply)
		if !errors.Is(err, context.Canceled) {
			t.Error(err)
		}
		close(release)
		group.Wait()
		if paid.Load() != 1 {
			t.Errorf("%s paid %d times", tc.method, paid.Load())
		}
	}
}

func TestRetriesRecoveryAndEviction(t *testing.T) {
	h := retryHistory{calls: make(map[requestKey]*delivery)}
	info := &grpc.UnaryServerInfo{FullMethod: pb.ShopService_Buy_FullMethodName}
	ctx, _ := numberedCall("a", "3")
	basket := &pb.BuyRequest{}
	_, err := Recover(ctx, basket, info, func(ctx context.Context, r any) (any, error) {
		return h.handle(ctx, r, info, func(context.Context, any) (any, error) { panic("test") })
	})
	if err == nil || len(h.calls) != 0 {
		t.Fatal("panic retained")
	}
	_, err = h.handle(ctx, basket, info, func(context.Context, any) (any, error) { return nil, context.Canceled })
	if err == nil || len(h.calls) != 0 {
		t.Fatal("failed request retained")
	}
	_, err = h.handle(ctx, &pb.GetGachaListRequest{}, &grpc.UnaryServerInfo{FullMethod: pb.GachaService_GetGachaList_FullMethodName}, func(context.Context, any) (any, error) { return &pb.GetGachaListResponse{}, nil })
	if err != nil || len(h.calls) != 0 {
		t.Fatal("menu read retained")
	}
	for i := range maxReplies + 1 {
		basket.ShopId = int32(i)
		_, err = h.handle(ctx, basket, info, func(context.Context, any) (any, error) { return &pb.BuyResponse{}, nil })
		if err != nil {
			t.Fatal(err)
		}
	}
	if len(h.calls) != maxReplies {
		t.Fatal(len(h.calls))
	}
	h.trim(time.Now().Add(retryWindow))
	if len(h.calls) != 0 || len(h.completed) != 0 || h.bytes != 0 {
		t.Fatal("expired replies retained")
	}
}

type retryPlayer struct{ badgeUsers }

func (p *retryPlayer) LoadUser(int64) (store.UserState, error) {
	return store.CloneUserState(p.saved), nil
}

func TestRetriesShopService(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original master data")
	}
	holder, err := runtime.NewHolder(path)
	if err != nil {
		t.Fatal(err)
	}
	player := new(retryPlayer)
	player.saved = *store.SeedUserState(1, "retry", 0, model.DefaultPlatform)
	catalog := holder.Get().Shop
	const id int32 = 17999001
	catalog.Items[id] = masterdata.EntityMShopItem{ShopItemId: id, PriceType: model.PriceTypeConsumableItem, PriceId: 3, Price: 10}
	catalog.Contents[id] = []masterdata.EntityMShopItemContentPossession{{PossessionType: int32(model.PossessionTypeMaterial), PossessionId: 75, Count: 1}}
	player.saved.ConsumableItems[3] = 100
	shop := service.NewShopServiceServer(player, oneSession{}, holder)
	info := &grpc.UnaryServerInfo{FullMethod: pb.ShopService_Buy_FullMethodName}
	var call grpc.UnaryHandler = func(ctx context.Context, r any) (any, error) { return shop.Buy(ctx, r.(*pb.BuyRequest)) }
	for _, middleware := range []grpc.UnaryServerInterceptor{
		NewMissionInterceptor(player, oneSession{}), NewDiffInterceptor(player, oneSession{}),
		RetryChanges(), TimeSync, RequireSession(oneSession{}),
	} {
		next := call
		call = func(ctx context.Context, r any) (any, error) { return middleware(ctx, r, info, next) }
	}
	var first *pb.BuyResponse
	for i, number := range []string{"1234", "1234", "1235"} {
		ctx, stream := numberedCall("test", number)
		reply, err := call(ctx, &pb.BuyRequest{ShopId: 1, ShopItems: map[int32]int32{id: 1}})
		if err != nil {
			t.Fatal(err)
		}
		got := reply.(*pb.BuyResponse)
		want := []int32{1, 1, 2}[i]
		if player.saved.ConsumableItems[3] != 100-10*want || player.saved.Materials[75] != want || player.saved.ShopItems[id].BoughtCount != want {
			t.Fatalf("delivery %d: balance=%d materials=%d purchases=%d", i, player.saved.ConsumableItems[3], player.saved.Materials[75], player.saved.ShopItems[id].BoughtCount)
		}
		if i == 0 {
			first = got
		}
		if i == 1 && (!proto.Equal(first, got) || len(stream.trailer.Get("x-apb-response-datetime")) != 1 || len(stream.trailer.Get("x-apb-update-user-data-names")) != 1) {
			t.Fatal("missing reply or trailers")
		}
	}
}
