package service

import (
	"context"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"testing"
	"time"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/gametime"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/utils"
)

// Exercise the offers on the same three data paths used by the client.
// The Calendar fixture is shifted by 260 weeks, as in TestJPDailyShowcaseTickets.
func TestHistoricalJPOffers(t *testing.T) {
	for _, env := range []string{"BUNKER_TEST_JP_CALENDAR", "BUNKER_TEST_OPEN_JP", "BUNKER_TEST_GLOBAL_JP_CHOICE"} {
		t.Run(env, func(t *testing.T) {
			path := os.Getenv(env)
			if path == "" {
				t.Skip("requires " + env)
			}
			useServiceMods(t, "{}")
			dir := t.TempDir()
			masterdata.SetContentDir(dir)
			defer masterdata.SetContentDir("")
			if env == "BUNKER_TEST_GLOBAL_JP_CHOICE" {
				const selected = `{"summons":{"mode":"choose","open":[93,9100015,9100125,9100126,9100127,9604001],"japanese":[93,9100015,9100125,9100126,9100127,9604001]}}`
				if err := os.WriteFile(filepath.Join(dir, "content.json"), []byte(selected), 0600); err != nil {
					t.Fatal(err)
				}
			}
			const day = 86400000
			const launch = gametime.JapanLaunch + 260*7*day
			calendar := env == "BUNKER_TEST_JP_CALENDAR"
			clock := func(at int64) {
				if !calendar {
					gametime.SetCalendar(nil)
					return
				}
				gametime.SetCalendar(&gametime.Calendar{Loop: 1, LoopStart: launch, Speed: 1, LaunchMillis: gametime.JapanLaunch, LoopWeekCount: gametime.JapanLoopWeeks, JumpMillis: at - time.Now().UnixMilli()})
			}
			defer gametime.SetCalendar(nil)
			clock(launch + day)
			h := loadMasterFile(t, path)
			cat := h.Get()
			rows, err := utils.ReadTable[masterdata.EntityMWeapon]("m_weapon")
			if err != nil {
				t.Fatal(err)
			}
			kinds := map[int32]int32{}
			for _, w := range rows {
				kinds[w.WeaponId] = w.WeaponType
			}
			for _, id := range []int32{93, 9100015, 9100125, 9100126, 9100127, 9604001} {
				t.Run(fmt.Sprint(id), func(t *testing.T) {
					ctx := context.Background()
					e := findCatalogEntry(cat.GachaEntries, id)
					if calendar && id >= 9100125 && id <= 9100127 {
						if e != nil {
							t.Fatal("the calendar offers a Lucky Bag")
						}
						return // Everything Open only
					}
					pool := cat.GachaPool
					bp := pool.BannerPools[id]
					if e == nil || !e.JapaneseCampaign || bp == nil || len(bp.Featured) > 0 || len(e.PricePhases) == 0 {
						t.Fatal("missing offer or unexpected rate-up")
					}
					at := e.StartDatetime + 60000
					clock(at)
					u := newMemUsers()
					u.user.EnsureMaps()
					api := NewGachaServiceServer(u, u, h)
					u.user.Gem.PaidGem = 30000
					first := e.PricePhases[0]
					reject := func() {
						t.Helper()
						before := u.user.Gem
						medals := u.user.Gacha.BannerStates[id].MedalCount
						_, err := api.Draw(ctx, &pb.DrawRequest{GachaId: id, GachaPricePhaseId: first.PhaseId, ExecCount: 1})
						if err == nil || before != u.user.Gem || medals != u.user.Gacha.BannerStates[id].MedalCount {
							t.Fatal("accepted invalid draw or altered balance")
						}
					}
					if id == 9604001 {
						if len(e.PricePhases) != 3 || len(bp.CostumesByRarity[model.RaritySSRare]) != 8 {
							t.Fatal("wrong Jumpstart steps or selection")
						}
						if calendar {
							reject()
							tut := u.user.Tutorials[masterdata.LoadoutTutorial]
							tut.ProgressPhase = masterdata.LoadoutTutorialDone
							tut.LatestVersion = at
							u.user.Tutorials[masterdata.LoadoutTutorial] = tut
							if _, end, ok := masterdata.JumpstartWindow(*e, &u.user, at+2*day-1); !ok || end != at+2*day {
								t.Fatal("wrong expiry")
							}
							clock(at + 2*day)
							reject()
							clock(at)
						}
					} else if !masterdata.TotalLimit(first.PhaseId) || first.LimitExecCount != 1 || len(e.PricePhases) != 1 {
						t.Fatal("one use per offer")
					}
					if id == 9100127 {
						if e.GachaMedalId != 0 || e.MedalConsumableItemId != 0 {
							t.Fatal("unverified exchange linked")
						}
						u.user.Gem.PaidGem = 0
						reject()
						u.user.Gem.PaidGem = 30000
					}
					for i, p := range e.PricePhases {
						if id == 9604001 && (p.Price != []int32{500, 1500, 3000}[i] || p.DrawCount != []int32{3, 5, 10}[i]) {
							t.Fatal("wrong Jumpstart terms")
						}
						if id == 93 && (p.Price != 0 || p.DrawCount != 1) || id != 93 && p.PriceType != model.PriceTypePaidGem {
							t.Fatal("wrong currency")
						}
						if (id == 93 || id == 9100015 || id == 9100125 || id == 9100126 || id == 9604001 && i == 2) && (p.FixedCount != 1 || p.FixedRarityMin != model.RaritySSRare) {
							t.Fatal("missing guaranteed slot")
						}
						for _, fixed := range []bool{false, true} {
							if fixed && p.FixedCount == 0 || !fixed && p.FixedCount == p.DrawCount {
								continue
							}
							rates := japaneseRates(p, bp, pool, fixed)
							checkRegionalRates(t, id, p, rates, fixed, kinds, pool.CostumeWeaponMap)
							if id == 9100015 {
								// The in-game rate table: 4★ with a character is 2%, and 40% of the guaranteed slot.
								want, characters := 2.0, 0.0
								if fixed {
									want = 40
								}
								for _, r := range rates {
									if r.item.PossessionType == int32(model.PossessionTypeCostume) && r.item.RarityType == model.RaritySSRare {
										characters += r.percent
									}
								}
								if math.Abs(characters-want) > 1e-3 {
									t.Fatalf("4★ character share is %.4f%%, want %.4f%%", characters, want)
								}
							}
						}
						before := u.user.Gem.PaidGem
						got, err := api.Draw(ctx, &pb.DrawRequest{GachaId: stepUpGachaId(*e, p.StepNumber), GachaPricePhaseId: p.PhaseId, ExecCount: 1})
						if err != nil || len(got.GachaResult) != int(p.DrawCount) || before-u.user.Gem.PaidGem != p.Price {
							t.Fatalf("phase %d failed or charged incorrectly: %v", p.PhaseId, err)
						}
					}
					if id == 9604001 && (u.user.Materials[200004] < 400 || u.user.Materials[100004] < 300 || u.user.ConsumableItems[1] < 40000) {
						t.Fatal("missing Jumpstart bonus")
					}
					if (id == 9100125 || id == 9100126) && len(first.Bonuses) != 6 {
						t.Fatal("missing skill materials")
					}
					if id == 9100127 && u.user.Gacha.BannerStates[id].MedalCount != 10 {
						t.Fatal("missing Lucky Bag medals")
					}
					clock(at + day)
					reject()
					if id != 9604001 {
						// A pre-update optional draw had no whole-run marker.
						state := u.user.Ext.GachaExec[first.PhaseId]
						state.Total = false
						u.user.Ext.GachaExec[first.PhaseId] = state
						reject()
					}
				})
			}
		})
	}
}
