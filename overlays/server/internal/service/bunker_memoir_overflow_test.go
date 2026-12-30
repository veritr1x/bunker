package service

import (
	"testing"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestMemoirOverflowClaim(t *testing.T) {
	u := store.SeedUserState(1, "u", 0, model.DefaultPlatform)
	g := &store.PossessionGranter{Limits: store.PossessionLimits{Parts: 1}}
	u.Parts["old"] = store.PartsState{UserPartsUuid: "old", PartsId: 15}
	g.GrantFull(u, model.PossessionTypeParts, 35, 1, 100)
	if len(u.Gifts.NotReceived) != 1 {
		t.Fatalf("gifts %d", len(u.Gifts.NotReceived))
	}
	ids := []string{u.Gifts.NotReceived[0].UserGiftUuid}
	got, _, full := receiveGifts(u, g, ids, 100, 200)
	if len(got) != 0 || len(full) != 1 || len(u.Gifts.NotReceived) != 1 || len(u.Parts) != 1 {
		t.Fatalf("claim without room: received %v overflow %v held %d", got, full, len(u.Parts))
	}
	delete(u.Parts, "old")
	got, _, full = receiveGifts(u, g, ids, 100, 300)
	if len(got) != 1 || len(full) != 0 || len(u.Gifts.NotReceived) != 0 || len(u.Parts) != 1 {
		t.Fatalf("claim with space: received %v overflow %v held %d", got, full, len(u.Parts))
	}
	for _, p := range u.Parts {
		if p.PartsId != 35 {
			t.Fatalf("received %d", p.PartsId)
		}
	}
}
