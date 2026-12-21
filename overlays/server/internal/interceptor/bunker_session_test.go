package interceptor

import (
	"context"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/types/known/emptypb"
)

// oneSession knows the session key "test", which plays player 1.
type oneSession struct{}

func (oneSession) CreateSession(string, time.Duration) (store.SessionState, error) {
	return store.SessionState{}, nil
}

func (oneSession) ResolveUserId(key string) (int64, error) {
	if key == "test" {
		return 1, nil
	}
	return 0, store.ErrNotFound
}

func (oneSession) DeleteOtherSessions(int64, string) error { return nil }

// signedIn is a call made with the session key "test".
func signedIn(ctx context.Context) context.Context {
	return metadata.NewIncomingContext(ctx, metadata.Pairs("x-apb-session-key", "test"))
}

func TestRequireSession(t *testing.T) {
	check := RequireSession(oneSession{})
	called := 0
	handler := func(context.Context, any) (any, error) { called++; return &emptypb.Empty{}, nil }
	call := func(ctx context.Context, method string) error {
		stream := &badgeStream{}
		_, err := check(grpc.NewContextWithServerTransportStream(ctx, stream), &emptypb.Empty{}, &grpc.UnaryServerInfo{FullMethod: method}, handler)
		if err != nil && stream.trailer.Get("x-apb-screen-transition-type")[0] != "3" {
			t.Fatalf("%s: refused without the title transition: %v", method, stream.trailer)
		}
		return err
	}
	home := pb.NotificationService_GetHeaderNotification_FullMethodName
	if err := call(signedIn(context.Background()), home); err != nil || called != 1 {
		t.Fatalf("signed-in call: err=%v called=%d", err, called)
	}
	if err := call(context.Background(), home); status.Code(err) != codes.FailedPrecondition || called != 1 {
		t.Fatalf("call without a session: err=%v called=%d", err, called)
	}
	stale := metadata.NewIncomingContext(context.Background(), metadata.Pairs("x-apb-session-key", "ended"))
	if err := call(stale, home); status.Code(err) != codes.FailedPrecondition || called != 1 {
		t.Fatalf("call with an unknown session: err=%v called=%d", err, called)
	}
	for _, method := range []string{pb.UserService_Auth_FullMethodName, pb.UserService_RegisterUser_FullMethodName, "/grpc.health.v1.Health/Check"} {
		if err := call(context.Background(), method); err != nil {
			t.Fatalf("%s needs no session: %v", method, err)
		}
	}
}
