package interceptor

// A call that names no session, or one the server does not know, is refused
// (Lunar Tear 7ab1ac3, "Reject requests with an unresolved session"). Before,
// such a call quietly played the database's first player. Bunker refuses it
// with the game's own return to the title screen (titleTrailer), as it does
// for a sign-in that ended on another device (bunker_one_player.go), and Tap
// to Start signs in again.

import (
	"context"
	"log"
	"strings"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/service"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

// sessionExempt are the calls the game makes before it has a session.
var sessionExempt = map[string]bool{
	pb.ConfigService_GetReviewServerConfig_FullMethodName:    true,
	pb.UserService_RegisterUser_FullMethodName:               true,
	pb.UserService_Auth_FullMethodName:                       true,
	pb.UserService_GetAndroidArgs_FullMethodName:             true,
	pb.UserService_TransferUser_FullMethodName:               true,
	pb.UserService_TransferUserByFacebook_FullMethodName:     true,
	pb.UserService_TransferUserByApple_FullMethodName:        true,
	pb.UserService_CheckTransferSetting_FullMethodName:       true,
	pb.DataService_GetLatestMasterDataVersion_FullMethodName: true,
	pb.DataService_GetUserDataNameV2_FullMethodName:          true,
}

// RequireSession refuses a game call whose session key resolves to no player.
func RequireSession(sessions store.SessionRepository) grpc.UnaryServerInterceptor {
	return func(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
		if sessionExempt[info.FullMethod] || strings.HasPrefix(info.FullMethod, "/grpc.health.v1.Health/") {
			return handler(ctx, req)
		}
		if _, err := service.SessionUserId(ctx, sessions); err != nil {
			log.Printf("[Session] %s refused: %v; back to the title screen", info.FullMethod, err)
			grpc.SetTrailer(ctx, titleTrailer)
			return nil, status.Error(codes.FailedPrecondition, "no session")
		}
		return handler(ctx, req)
	}
}
