package service

import (
	"context"
	"errors"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/store"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

type failedQuestSave struct{ store.UserRepository }

func (failedQuestSave) DefaultUserId() (int64, error) { return 1, nil }
func (failedQuestSave) UpdateUser(int64, func(*store.UserState)) (store.UserState, error) {
	return store.UserState{}, errors.New("quest transaction failed")
}

func TestMemoirSaleSettingsRequireSavedChoices(t *testing.T) {
	quests := &QuestServiceServer{users: failedQuestSave{}}
	got, err := quests.SetAutoSaleSetting(context.Background(), &pb.SetAutoSaleSettingRequest{})
	if got != nil || status.Code(err) != codes.Internal {
		t.Fatalf("disabling memoir auto-sale after a failed save returned %v, %v", got, err)
	}
}

func TestFinishQuestRequiresSavedResult(t *testing.T) {
	holder := loadMaster(t)
	quests := NewQuestServiceServer(failedQuestSave{}, nil, holder)
	hunts := NewBigHuntServiceServer(failedQuestSave{}, nil, holder)
	ctx := context.Background()
	main, err := quests.FinishMainQuest(ctx, &pb.FinishMainQuestRequest{QuestId: 105})
	if main != nil || status.Code(err) != codes.Internal {
		t.Errorf("main quest returned %v, %v", main, err)
	}
	event, err := quests.FinishEventQuest(ctx, &pb.FinishEventQuestRequest{EventQuestChapterId: 500011, QuestId: 130061})
	if event != nil || status.Code(err) != codes.Internal {
		t.Errorf("event quest returned %v, %v", event, err)
	}
	extra, err := quests.FinishExtraQuest(ctx, &pb.FinishExtraQuestRequest{})
	if extra != nil || status.Code(err) != codes.Internal {
		t.Errorf("extra quest returned %v, %v", extra, err)
	}
	hunt, err := hunts.FinishBigHuntQuest(ctx, &pb.FinishBigHuntQuestRequest{})
	if hunt != nil || status.Code(err) != codes.Internal {
		t.Errorf("subjugation returned %v, %v", hunt, err)
	}
}
