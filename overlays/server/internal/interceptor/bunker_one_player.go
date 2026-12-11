package interceptor

// One player on every device, for a server that serves other devices
// (bunker-server -listen). Each device's game signs in with an ID it made
// itself, and Lunar Tear plays the player that holds that ID: two phones would
// play two players. Here every sign-in is made with the save's own device ID
// (the newest sign-in's), so Pod Programs' Players ("Use this player", "New
// player"), save import and the current player work as they do on one phone.
// The newest sign-in plays: the sign-ins before it end, and a device whose
// sign-in ended goes back to its title screen on its next call, where Tap to
// Start signs it in again.

import (
	"context"
	"fmt"
	"log"
	"strings"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
)

// OnePlayerStore is what OnePlayer reads and changes (sqlite/bunker_one_player.go).
type OnePlayerStore interface {
	GetUserByUUID(uuid string) (int64, error)
	ResolveUserId(sessionKey string) (int64, error)
	SharedDeviceID() (string, error)
	EndOtherSessions(sessionKey string) error
}

// OnePlayer makes every device sign in as the save's device.
func OnePlayer(s OnePlayerStore) grpc.UnaryServerInterceptor {
	shared := func(own string) string {
		id, err := s.SharedDeviceID()
		if err != nil {
			log.Printf("[OnePlayer] device ID: %v", err)
		}
		if id == "" {
			return own // the first device's ID becomes the save's
		}
		return id
	}
	return func(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
		switch r := req.(type) {
		case *pb.RegisterUserRequest:
			// A device's very first start: the save's player is already there.
			r.Uuid = shared(r.Uuid)
			if userId, err := s.GetUserByUUID(r.Uuid); err == nil {
				log.Printf("[OnePlayer] RegisterUser: this device plays userId=%d", userId)
				return &pb.RegisterUserResponse{UserId: userId, Signature: fmt.Sprintf("sig_%d_%d", userId, gametime.Now().Unix())}, nil
			}
			return handler(ctx, r)
		case *pb.AuthUserRequest:
			r.Uuid = shared(r.Uuid)
			resp, err := handler(ctx, r)
			if a, ok := resp.(*pb.AuthUserResponse); ok && err == nil {
				if e := s.EndOtherSessions(a.SessionKey); e != nil {
					log.Printf("[OnePlayer] end the other sign-ins: %v", e)
				}
			}
			return resp, err
		case *pb.TransferUserRequest:
			r.Uuid = shared(r.Uuid)
			return handler(ctx, r)
		}
		if _, signsIn := titleKeeps(info.FullMethod); signsIn || strings.HasPrefix(info.FullMethod, "/grpc.health.v1.Health/") {
			return handler(ctx, req)
		}
		md, _ := metadata.FromIncomingContext(ctx)
		if keys := md.Get("x-apb-session-key"); len(keys) > 0 && keys[0] != "" {
			if _, err := s.ResolveUserId(keys[0]); err != nil {
				grpc.SetTrailer(ctx, titleTrailer)
				log.Printf("[OnePlayer] %s: another device signed in since; back to the title screen", info.FullMethod)
				return nil, status.Error(codes.FailedPrecondition, "another device signed in")
			}
		}
		return handler(ctx, req)
	}
}
