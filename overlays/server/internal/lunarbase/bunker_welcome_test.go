package lunarbase

import (
	"testing"

	"lunar-tear/server/internal/store"
)

func TestWelcomeRegistration(t *testing.T) {
	const now = int64(1800000000000)
	u := &store.UserState{}
	u.Login.LastLoginDatetime = now - 42
	start := welcomeSpec{Action: "start"}
	if err := applyWelcome(u, nil, start, nil, now); err != nil {
		t.Fatal(err)
	}
	if u.ComebackCampaign.ComebackCampaignId != 2 || u.ComebackCampaign.ComebackDatetime != now || u.Ext.ManualWelcome != now || u.Login.LastLoginDatetime != now-42 {
		t.Fatal("wrong registration or login changed")
	}
	if applyWelcome(u, nil, start, nil, now+1) == nil {
		t.Fatal("duplicate start")
	}
	stop := welcomeSpec{Action: "stop", Since: now}
	if err := applyWelcome(u, nil, stop, nil, now+2); err != nil {
		t.Fatal(err)
	}
	if u.ComebackCampaign.ComebackCampaignId != 0 || u.Ext.ManualWelcome != 0 {
		t.Fatal("still active")
	}
	u.ComebackCampaign = store.ComebackCampaignState{ComebackCampaignId: 2, ComebackDatetime: now}
	if applyWelcome(u, nil, stop, nil, now+3) == nil {
		t.Fatal("stopped automatic return")
	}
	start.Since = now
	if applyWelcome(u, nil, start, nil, now+4) == nil {
		t.Fatal("replaced automatic return")
	}
	if err := applyWelcome(u, nil, start, nil, now+7*86400000); err != nil {
		t.Fatal(err)
	}
}

func TestWelcomeClaimAtomic(t *testing.T) {
	u := &store.UserState{}
	g := &store.PossessionGranter{}
	w := welcomeSpec{Action: "claim", Campaign: 3, Tier: 30}
	gifts := []grantSpec{{PossessionType: 12, Count: 3000}, {PossessionType: 5, PossessionID: 100004, Count: 3000}}
	g.Limits.Material = 2000
	if applyWelcome(u, g, w, gifts, 1) == nil || len(u.Gifts.NotReceived) != 0 || len(u.Ext.WelcomeClaims) != 0 || u.Notifications.GiftNotReceiveCount != 0 {
		t.Fatal("partial gift")
	}
	g.Limits.Material = 5000
	if err := applyWelcome(u, g, w, gifts, 2); err != nil {
		t.Fatal(err)
	}
	w.Tier = 90
	if applyWelcome(u, g, w, gifts[:1], 3) == nil || u.Ext.WelcomeClaims[3] != 30 || len(u.Gifts.NotReceived) != 2 {
		t.Fatal("duplicate claim")
	}
	w.Campaign = 7
	u.Ext.EventLoginBonuses = map[int32]store.UserLoginBonusState{97: {CurrentStampNumber: 1}}
	if applyWelcome(u, g, w, gifts[:1], 4) == nil {
		t.Fatal("paid Gala again")
	}
}
