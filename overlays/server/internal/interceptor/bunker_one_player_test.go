package interceptor

import (
	"context"
	"path/filepath"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/database"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store/sqlite"
	"lunar-tear/server/migrations"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
)

// Two devices on one server play the save's one player; the newest sign-in
// plays and the other device goes back to its title screen. Pod Programs'
// New player still frees the ID for a new player.
func TestOnePlayerOnEveryDevice(t *testing.T) {
	db, err := database.Open(filepath.Join(t.TempDir(), "game.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := migrations.Up(context.Background(), db); err != nil {
		t.Fatal(err)
	}
	store := sqlite.New(db, time.Now)
	users := service.NewUserServiceServer(store, store, nil, store, store, "", false)
	one := OnePlayer(store)
	call := func(method, session string, req any, handler grpc.UnaryHandler) (any, error) {
		ctx := grpc.NewContextWithServerTransportStream(context.Background(), &trailers{})
		if session != "" {
			ctx = metadata.NewIncomingContext(ctx, metadata.Pairs("x-apb-session-key", session))
		}
		return one(ctx, req, &grpc.UnaryServerInfo{FullMethod: "/apb.api.user.UserService/" + method}, handler)
	}
	register := func(uuid string) int64 {
		resp, err := call("RegisterUser", "", &pb.RegisterUserRequest{Uuid: uuid}, func(ctx context.Context, req any) (any, error) {
			return users.RegisterUser(ctx, req.(*pb.RegisterUserRequest))
		})
		if err != nil {
			t.Fatal(err)
		}
		return resp.(*pb.RegisterUserResponse).UserId
	}
	auth := func(uuid string) *pb.AuthUserResponse {
		resp, err := call("Auth", "", &pb.AuthUserRequest{Uuid: uuid}, func(ctx context.Context, req any) (any, error) {
			return users.Auth(ctx, req.(*pb.AuthUserRequest))
		})
		if err != nil {
			t.Fatal(err)
		}
		return resp.(*pb.AuthUserResponse)
	}
	plays := func(session string) bool {
		ran := false
		_, err := call("GameStart", session, nil, func(context.Context, any) (any, error) { ran = true; return nil, nil })
		if !ran && status.Code(err) != codes.FailedPrecondition {
			t.Fatalf("refused with %v", err)
		}
		return ran
	}

	phone := register("phone")
	first := auth("phone")
	if tablet := register("tablet"); tablet != phone {
		t.Fatalf("the second device registered player %d, not %d", tablet, phone)
	}
	second := auth("tablet")
	if second.UserId != phone {
		t.Fatalf("the second device plays %d", second.UserId)
	}
	if plays(first.SessionKey) || !plays(second.SessionKey) {
		t.Fatal("the older sign-in still plays, or the newest does not")
	}
	// The older device signs in again from its title screen, and plays.
	if again := auth("phone"); again.UserId != phone || !plays(again.SessionKey) || plays(second.SessionKey) {
		t.Fatal("signing in again did not take over")
	}
	// Pod Programs › New player frees the save's ID: the next sign-in, from any device, starts a new player.
	if _, err := db.Exec(`UPDATE users SET uuid = 'spare' WHERE user_id = ?`, phone); err != nil {
		t.Fatal(err)
	}
	if fresh := auth("tablet"); fresh.UserId == phone {
		t.Fatal("New player was not started")
	}
}
