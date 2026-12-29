package service

import (
	"testing"

	"lunar-tear/server/internal/store"
)

func TestWelcomeStamps(t *testing.T) {
	h, users := harness(t)
	catalog := h.Get().LoginBonus
	const day = int64(86400000)
	const now = int64(1800000000000)
	u := &users.user
	before := len(u.Gifts.NotReceived)
	stampEventLoginBonuses(catalog, u, now)
	if len(u.Gifts.NotReceived) != before {
		t.Fatal("stamped without a return")
	}
	u.ComebackCampaign = store.ComebackCampaignState{ComebackCampaignId: 2, ComebackDatetime: now}
	for i, amount := range []int32{50, 100, 150, 200, 500} {
		when := now + int64(i)*day
		stampEventLoginBonuses(catalog, u, when)
		stampEventLoginBonuses(catalog, u, when+1)
		if len(u.Gifts.NotReceived) != before+i+1 {
			t.Fatalf("day %d: wrong gift count", i)
		}
		item := u.Gifts.NotReceived[before+i].GiftCommon
		if item.Count != amount || item.PossessionType != 12 {
			t.Fatalf("day %d: %+v", i, item)
		}
	}
	u.ComebackCampaign.ComebackDatetime = now + 6*day
	stampEventLoginBonuses(catalog, u, now+6*day)
	if len(u.Gifts.NotReceived) != before+5 {
		t.Fatal("repeated stamp card")
	}
	delete(u.Ext.EventLoginBonuses, 24)
	stampEventLoginBonuses(catalog, u, now+13*day)
	if len(u.Gifts.NotReceived) != before+5 {
		t.Fatal("stamp after expiry")
	}
}
