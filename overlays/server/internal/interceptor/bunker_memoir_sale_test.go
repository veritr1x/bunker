package interceptor

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/missions"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/runtime"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc"
)

// A timed-out Windows client retries after the sale has committed. The
// second response must remove the tiles and refresh gold just like the first.
func TestMemoirSaleRetry(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_MASTER")
	if path == "" {
		t.Skip("set BUNKER_TEST_MASTER to the original master data")
	}
	holder, err := runtime.NewHolder(path)
	if err != nil {
		t.Fatal(err)
	}
	missions.SetHolder(holder)
	t.Cleanup(func() { missions.SetHolder(nil) })
	u := store.SeedUserState(1, "sale-test", gametime.StartOfDayMillis()-1, model.DefaultPlatform)
	goldID := holder.Get().GameConfig.ConsumableItemIdForGold
	u.ConsumableItems[goldID] = 227287185
	for _, id := range []string{"sold", "second", "locked", "equipped"} {
		u.Parts[id] = store.PartsState{UserPartsUuid: id, PartsId: 15, Level: 1, IsProtected: id == "locked"}
		for i := int32(1); i <= 4; i++ {
			k := store.PartsStatusSubKey{UserPartsUuid: id, StatusIndex: i}
			u.PartsStatusSubs[k] = store.PartsStatusSubState{UserPartsUuid: id, StatusIndex: i, Level: 1}
		}
	}
	u.DeckParts["hero"] = []string{"equipped"}
	users := &badgeUsers{saved: *u}
	parts := service.NewPartsServiceServer(users, oneSession{}, holder)
	info := &grpc.UnaryServerInfo{FullMethod: pb.PartsService_Sell_FullMethodName}
	track := NewMissionInterceptor(users, oneSession{})
	diff := NewDiffInterceptor(users, oneSession{})
	handler := func(ctx context.Context, req any) (any, error) {
		return parts.Sell(ctx, req.(*pb.PartsSellRequest))
	}
	var loginCount int32
	for i, ids := range [][]string{{"sold", "sold", "locked", "equipped"}, {"sold", "sold", "locked", "equipped"}, {"sold", "second"}} {
		stream := &badgeStream{}
		ctx := grpc.NewContextWithServerTransportStream(signedIn(context.Background()), stream)
		resp, err := diff(ctx, &pb.PartsSellRequest{UserPartsUuid: ids}, info, func(ctx context.Context, req any) (any, error) {
			return track(ctx, req, info, handler)
		})
		if err != nil {
			t.Fatal(err)
		}
		if users.loads != 0 || users.updates != i+1 {
			t.Fatalf("sale %d: %d reads %d updates", i, users.loads, users.updates)
		}
		delta := resp.(*pb.PartsSellResponse).GetDiffUserData()
		names := strings.Join(stream.trailer.Get("x-apb-update-user-data-names"), ",")
		removed := 1
		if i == 2 {
			removed = 2
		}
		for table, want := range map[string]int{"IUserParts": removed, "IUserPartsStatusSub": 4 * removed} {
			var deletes []struct {
				UserPartsUuid string
				StatusIndex   int32
			}
			if !strings.Contains(names, table) || delta[table] == nil || json.Unmarshal([]byte(delta[table].DeleteKeysJson), &deletes) != nil || len(deletes) != want {
				t.Fatalf("sale %d: missing %s deletes (%v, %s)", i, table, delta[table], names)
			}
			for _, d := range deletes {
				if d.UserPartsUuid != "sold" && (i != 2 || d.UserPartsUuid != "second") {
					t.Fatalf("unexpected delete: %+v", d)
				}
			}
		}
		wantGold := int32(227287185 + removed*3000)
		var balances []struct{ ConsumableItemId, Count int32 }
		gold := delta["IUserConsumableItem"]
		if gold == nil || !strings.Contains(names, "IUserConsumableItem") || json.Unmarshal([]byte(gold.UpdateRecordsJson), &balances) != nil {
			t.Fatalf("sale %d: missing gold", i)
		}
		var sent int32
		for _, balance := range balances {
			if balance.ConsumableItemId == goldID {
				sent = balance.Count
			}
		}
		if sent != wantGold || users.saved.ConsumableItems[goldID] != wantGold || len(users.saved.Parts) != 4-removed || len(users.saved.PartsStatusSubs) != 4*(4-removed) {
			t.Fatalf("sale %d: gold %d saved %d, held %d with %d substats", i, sent, users.saved.ConsumableItems[goldID], len(users.saved.Parts), len(users.saved.PartsStatusSubs))
		}
		if i == 0 {
			loginCount = users.saved.Login.TotalLoginCount
			if delta["IUserLogin"] == nil || delta["IUserMission"] == nil {
				t.Fatal("sale lost the new day's login or missions")
			}
		} else if users.saved.Login.TotalLoginCount != loginCount || delta["IUserLogin"] != nil {
			t.Fatal("duplicate login")
		}
	}
}
