package mobile

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	pb "lunar-tear/server/gen/proto"
)

// A normal scene update cannot move a Lunar Tear head backwards. Never try
// to emulate rewind with start/finish calls or by editing this device's copy.
func remoteRewind(quest, route int32, ticket string, apply bool) string {
	if quest <= 0 || (route != 0 && route != 2 && route != 3) || (apply && ticket == "") {
		return opError(errors.New("Choose a chapter and review the rewind first."))
	}
	c, err := connectAs("", false)
	if err != nil {
		return opError(err)
	}
	defer c.close()
	ctx, cancel := context.WithTimeout(c.ctx, 30*time.Second)
	defer cancel()
	client := pb.NewStoryRewindClient(c.grpc)
	target := &pb.RewindTarget{Quest: quest, Route: route}
	if !apply {
		preview, err := client.Preview(ctx, target)
		if err != nil {
			return rewindError(err)
		}
		if preview.Ticket == "" {
			return opError(errors.New("This server did not confirm rewind support."))
		}
		b, _ := json.Marshal(map[string]any{"ok": true, "ticket": preview.Ticket, "reset": preview.ResetCount, "carried": preview.Carried})
		return string(b)
	}
	result, err := client.Apply(ctx, &pb.RewindConfirmation{Target: target, Ticket: ticket})
	if err != nil {
		return rewindError(err)
	}
	if result.Quest != quest || result.Scene == 0 {
		return opError(errors.New("Unexpected response. Reconnect and check your story progress."))
	}
	askTitle()
	b, _ := json.Marshal(map[string]any{"ok": true, "quest": result.Quest, "scene": result.Scene, "reset": result.ResetCount})
	return string(b)
}

func rewindError(err error) string {
	switch status.Code(err) {
	case codes.Unimplemented:
		return opError(errors.New("This Lunar Tear server needs the Rewind Story extension. Ask the server owner to install it."))
	case codes.FailedPrecondition, codes.InvalidArgument:
		return opError(errors.New(status.Convert(err).Message()))
	default:
		return opError(errors.New("The server could not confirm the rewind. Reconnect and check your story progress."))
	}
}
