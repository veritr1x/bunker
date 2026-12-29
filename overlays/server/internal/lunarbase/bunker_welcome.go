package lunarbase

import (
	"errors"
	"fmt"
	"slices"
	"time"

	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

type welcomeSpec struct {
	Action   string `json:"action"`
	Campaign int32  `json:"campaign"`
	Tier     int32  `json:"tier"`
	Since    int64  `json:"since"`
}

func runWelcome(req *request) (int, error) {
	w := req.Welcome
	if w == nil || req.UserID <= 0 {
		return 0, errors.New("missing Welcome Back player or action")
	}
	var g *store.PossessionGranter
	if w.Action == "claim" {
		var err error
		g, err = giftGranter(req)
		if err != nil {
			return 0, err
		}
	}
	db, st, err := openDB(req.DBPath)
	if err != nil {
		return 0, err
	}
	defer db.Close()
	var refused error
	if _, err := st.UpdateUser(req.UserID, func(u *store.UserState) {
		refused = applyWelcome(u, g, *w, req.Grants, giftNow())
	}); err != nil {
		return 0, err
	}
	if refused != nil {
		return 0, refused
	}
	return 1, nil
}

// Registration, login history and the historical gift packages are independent.
// Re-check the displayed registration inside the save update, including on stop.
func applyWelcome(u *store.UserState, g *store.PossessionGranter, w welcomeSpec, gifts []grantSpec, now int64) error {
	c := u.ComebackCampaign
	term := int64(7 * 24 * time.Hour / time.Millisecond)
	if c.ComebackCampaignId == 1 {
		term *= 2
	}
	active := c.ComebackCampaignId != 0 && c.ComebackDatetime > 0 && now < c.ComebackDatetime+term
	switch w.Action {
	case "start":
		if active || w.Since != c.ComebackDatetime {
			return errors.New("Welcome Back registration changed")
		}
		u.ComebackCampaign = store.ComebackCampaignState{ComebackCampaignId: 2, ComebackDatetime: now, LatestVersion: now}
		u.Ext.ManualWelcome = now
	case "stop":
		if !active || c.ComebackCampaignId != 2 || w.Since != c.ComebackDatetime || u.Ext.ManualWelcome != w.Since {
			return errors.New("no matching manual Welcome Back campaign")
		}
		u.ComebackCampaign = store.ComebackCampaignState{LatestVersion: now}
		u.Ext.ManualWelcome = 0
	case "claim":
		// The trusted editor supplies a fixed package from android_welcome.
		// No inventory fields or counts are accepted from the browser.
		id := w.Campaign
		if id < 3 || id > 8 || w.Tier <= 0 || len(gifts) == 0 || g == nil {
			return errors.New("invalid Welcome Back gift")
		}
		if u.Ext.WelcomeClaims[id] != 0 || (id == 7 && u.Ext.EventLoginBonuses[97].CurrentStampNumber > 0) {
			return errors.New("Welcome Back gift already sent")
		}
		// Stage all gifts, including inventory checks against previous entries,
		// before changing either the box or the one-time claim record.
		staged := *u
		staged.Gifts.NotReceived = slices.Clone(u.Gifts.NotReceived)
		for _, item := range gifts {
			if err := sendGift(&staged, g, model.PossessionType(item.PossessionType), item.PossessionID, item.Count, now); err != nil {
				return fmt.Errorf("Welcome Back gift #%d: %w", item.PossessionID, err)
			}
		}
		u.Gifts, u.Notifications = staged.Gifts, staged.Notifications
		if u.Ext.WelcomeClaims == nil {
			u.Ext.WelcomeClaims = make(map[int32]int32)
		}
		u.Ext.WelcomeClaims[id] = w.Tier
	default:
		return errors.New("unknown Welcome Back action")
	}
	return nil
}
