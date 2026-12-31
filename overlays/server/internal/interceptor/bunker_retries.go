package interceptor

import (
	"context"
	"crypto/sha256"
	"strings"
	"sync"
	"time"

	pb "lunar-tear/server/gen/proto"

	"google.golang.org/grpc"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/proto"
)

// The client can time out after the save commits. A second delivery must
// return the original rewards AND the original inventory delta. Run inside
// session validation (including device handoff), outside diff and missions.
// The response clock is supplied afresh by the outer TimeSync interceptor.
func RetryChanges() grpc.UnaryServerInterceptor {
	history := &retryHistory{calls: make(map[requestKey]*delivery)}
	return history.handle
}

const (
	retryWindow = 2 * time.Minute
	maxReplies  = 128
	maxBytes    = 16 << 20
)

type requestKey struct {
	session, method, number string
	body                    [sha256.Size]byte
}

type delivery struct {
	ready   chan struct{}
	reply   proto.Message
	expires time.Time
	size    int
}

type retryHistory struct {
	sync.Mutex
	calls     map[requestKey]*delivery
	completed []requestKey
	bytes     int
}

func (h *retryHistory) trim(now time.Time) {
	for len(h.completed) > 0 {
		key := h.completed[0]
		d := h.calls[key]
		if len(h.completed) <= maxReplies && (h.bytes <= maxBytes || len(h.completed) == 1) && now.Before(d.expires) {
			break
		}
		h.bytes -= d.size
		delete(h.calls, key)
		h.completed[0] = requestKey{}
		h.completed = h.completed[1:]
	}
}

func (h *retryHistory) handle(ctx context.Context, req any, info *grpc.UnaryServerInfo, next grpc.UnaryHandler) (any, error) {
	ids := metadata.ValueFromIncomingContext(ctx, "x-apb-request-id")
	sessions := metadata.ValueFromIncomingContext(ctx, "x-apb-session-key")
	message, ok := req.(proto.Message)
	if !ok || len(ids) != 1 || ids[0] == "" || ids[0] == "0" || len(sessions) != 1 || sessions[0] == "" ||
		sessionExempt[info.FullMethod] || strings.HasPrefix(info.FullMethod, "/grpc.health.") {
		return next(ctx, req)
	}
	// Map iteration order is arbitrary, including the basket in Shop.Buy.
	body, err := (proto.MarshalOptions{Deterministic: true}).Marshal(message)
	if err != nil {
		return nil, err
	}
	key := requestKey{sessions[0], info.FullMethod, ids[0], sha256.Sum256(body)}
	for {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		h.Lock()
		h.trim(time.Now())
		prior := h.calls[key]
		if prior == nil {
			d := &delivery{ready: make(chan struct{})}
			h.calls[key] = d
			h.Unlock()
			return h.run(ctx, key, d, req, next)
		}
		h.Unlock()
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-prior.ready:
			if prior.reply != nil {
				reply := proto.Clone(prior.reply)
				if diff, ok := reply.(diffUserDataGetter); ok {
					setUpdateNamesTrailer(ctx, diff.GetDiffUserData())
				}
				return reply, nil
			}
		}
	}
}

func (h *retryHistory) run(ctx context.Context, key requestKey, d *delivery, req any, next grpc.UnaryHandler) (any, error) {
	// Always release waiters, including when the outer Recover catches a panic.
	defer func() {
		h.Lock()
		defer h.Unlock()
		if d.reply == nil {
			delete(h.calls, key)
		} else {
			now := time.Now()
			d.expires = now.Add(retryWindow)
			h.completed = append(h.completed, key)
			h.bytes += d.size
			h.trim(now)
		}
		close(d.ready)
	}()
	response, err := next(ctx, req)
	if msg, ok := response.(proto.Message); ok && err == nil && msg.ProtoReflect().IsValid() && keepReply(key.method, msg) {
		d.size = proto.Size(msg)
		d.reply = proto.Clone(msg)
	}
	return response, err
}

func keepReply(method string, response proto.Message) bool {
	// A failed post-commit diff read must not authorize another payment.
	switch method {
	case pb.ShopService_Buy_FullMethodName, pb.GachaService_Draw_FullMethodName,
		pb.GachaService_RewardDraw_FullMethodName, pb.CostumeService_Awaken_FullMethodName:
		return true
	}
	diff, ok := response.(diffUserDataGetter)
	return ok && len(diff.GetDiffUserData()) != 0
}
