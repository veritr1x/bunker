package service

import (
	"context"
	"fmt"
	"html"
	"math"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	pb "lunar-tear/server/gen/proto"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
)

func TestOptionalJapaneseSummons(t *testing.T) {
	path := os.Getenv("BUNKER_TEST_OPTIONAL_MASTER")
	if path == "" {
		t.Skip("requires an Everything Open master")
	}
	ids := []int32{69, 81, 101, 102, 103, 104, 105, 518001, 54, 131, 508001, 520001, 521001}
	pairs := map[int32][3]int32{101: {33009, 330211, 350001}, 102: {33003, 330021, 340001}, 103: {31005, 310211, 310271}, 104: {31010, 310261, 320001}, 105: {31009, 310241, 330181}}
	saved := bunkerHolder
	defer func() { bunkerHolder = saved; masterdata.SetContentDir("") }()
	dir := t.TempDir()
	masterdata.SetContentDir(dir)
	ctx := context.Background()
	for _, test := range []struct {
		name, choice string
		want         []int32
	}{
		{"everything", `{"mode":"all","open":[69],"japanese":[69]}`, nil},
		{"without consent", `{"mode":"choose","open":[69,81,101,102,103,104,105,518001,54,131,508001,520001,521001]}`, nil},
		{"one", `{"mode":"choose","open":[69,81],"japanese":[69]}`, ids[:1]},
		{"selected", `{"mode":"choose","open":[69,81,101,102,103,104,105,518001,54,131,508001,520001,521001],"japanese":[69,81,101,102,103,104,105,518001,54,131,508001,520001,521001]}`, ids},
	} {
		t.Run(test.name, func(t *testing.T) {
			if err := os.WriteFile(filepath.Join(dir, "content.json"), []byte(`{"summons":`+test.choice+"}"), 0600); err != nil {
				t.Fatal(err)
			}
			h := loadMasterFile(t, path)
			bunkerHolder = h
			cat := h.Get()
			pool := cat.GachaPool
			u := newMemUsers()
			api := NewGachaServiceServer(u, u, h)
			list, err := api.GetGachaList(ctx, &pb.GetGachaListRequest{GachaLabelType: []int32{model.GachaLabelPremium}})
			if err != nil {
				t.Fatal(err)
			}
			seen := map[int32]int{}
			for _, v := range list.Gacha {
				seen[v.GachaId]++
			}
			for _, id := range ids {
				e := findCatalogEntry(cat.GachaEntries, id)
				if e == nil || !e.JapaneseCampaign {
					t.Fatalf("no picker entry %d", id)
				}
				if slices.Contains(test.want, id) != (seen[id] == 1) || seen[id] > 1 {
					t.Fatalf("wrong selection %d: %d", id, seen[id])
				}
			}
			if len(test.want) != len(ids) {
				return
			}
			if dst := os.Getenv("BUNKER_OPTIONAL_OUTPUT"); dst != "" {
				for _, fn := range []string{"summon-list.json", "summon-details.json"} {
					b, err := os.ReadFile(filepath.Join(dir, fn))
					if err != nil {
						t.Fatal(err)
					}
					if err = os.WriteFile(filepath.Join(dst, fn), b, 0600); err != nil {
						t.Fatal(err)
					}
				}
			}
			var csv strings.Builder
			csv.WriteString("ID,Phase,Step,Draws,Price,Currency,Limit,Fixed,Kind,Item,Rarity,Paired weapon,Percent\n")
			for _, id := range ids {
				e := findCatalogEntry(cat.GachaEntries, id)
				bp := pool.BannerPools[id]
				title, note, cycles := masterdata.JapaneseTerms(*e)
				if bp == nil || title == "" || strings.Contains(strings.ToLower(note), "estimat") || e.MedalConsumableItemId != 0 {
					t.Fatal("invalid banner", id)
				}
				page := httptest.NewRecorder()
				serveGachaDetailsPage(page, httptest.NewRequest("GET", fmt.Sprintf("/web/en/gacha-details?gachaId=%d", id), nil))
				if page.Code != 200 || !strings.Contains(html.UnescapeString(page.Body.String()), note) {
					t.Fatal("details page", id)
				}
				if e.GachaModeType == model.GachaModeBasic && len(e.PromotionItems) == 0 {
					t.Fatal("missing promotion", id)
				}
				first := e.PricePhases[0]
				draw := func(p store.GachaPricePhaseEntry) (*pb.DrawResponse, error) {
					return api.Draw(ctx, &pb.DrawRequest{GachaId: stepUpGachaId(*e, p.StepNumber), GachaPricePhaseId: p.PhaseId, ExecCount: 1})
				}
				reject := func(p store.GachaPricePhaseEntry) {
					before := u.user.Gem
					if _, err := draw(p); err == nil || before != u.user.Gem {
						t.Fatal("invalid draw accepted", id, p.PhaseId)
					}
				}
				u.user.Gem = store.UserGemState{FreeGem: 90000}
				tower := id == 518001 || id == 520001
				if tower {
					if cycles != 1 || len(e.PricePhases) != 5 {
						t.Fatal("wrong tower cycle")
					}
					reject(first)
					u.user.Gem.PaidGem = 15000
					reject(e.PricePhases[1])
				} else if id == 54 {
					if len(e.PricePhases) != 1 || first.Price != 0 || first.DrawCount != 5 || first.LimitExecCount != 1 || e.GachaAutoResetType != model.GachaAutoResetDaily {
						t.Fatal("wrong daily offer")
					}
				} else if id == 131 {
					if len(e.PricePhases) != 1 || first.Price != 3000 || first.DrawCount != 10 || first.LimitExecCount != 5 || first.PriceType != model.PriceTypePaidGem || first.FixedRarityMin != model.RaritySRare || e.GachaAutoResetType != model.GachaAutoResetNone ||
						len(first.Bonuses) != 2 || first.Bonuses[0].PossessionId != 402002 || first.Bonuses[0].Count != 100 || first.Bonuses[1].PossessionId != 402001 || first.Bonuses[1].Count != 250 {
						t.Fatal("wrong Luck of the Draw Vol. 2 terms")
					}
					reject(first) // free gems do not count
					u.user.Gem.PaidGem = 15000
				} else if id == 508001 {
					if cycles != 2 || len(e.PricePhases) != 5 {
						t.Fatal("wrong Subjugation cycle")
					}
					reject(e.PricePhases[1])
				} else if id == 521001 {
					if cycles != 4 || len(e.PricePhases) != 4 {
						t.Fatal("wrong Month-End cycle")
					}
					reject(e.PricePhases[1])
				} else if id == 69 || id == 81 {
					if len(e.PricePhases) != 1 || first.Price != 3000 || first.DrawCount != 10 || first.LimitExecCount != 1 || len(first.Bonuses) != 2 || first.Bonuses[0].PossessionId != 312003 || first.Bonuses[0].Count != 1 || first.Bonuses[1].PossessionId != 300024 || first.Bonuses[1].Count != 2 {
						t.Fatal("wrong bonus offer", id)
					}
				} else if len(e.PricePhases) != 4 || e.PricePhases[2].PriceId != 1002 || e.PricePhases[3].PriceId != 1003 ||
					first.PriceType == model.PriceTypeConsumableItem || first.Price != 300 || first.DrawCount != 1 || e.PricePhases[1].Price != 3000 || e.PricePhases[1].DrawCount != 10 {
					t.Fatal("wrong showcase", id)
				}
				for _, p := range e.PricePhases {
					if id == 508001 {
						if p.Price != []int32{2000, 2000, 3000, 3000, 3000}[p.StepNumber-1] || p.DrawCount != 10 || (p.FixedRarityMin == 40) != (p.StepNumber == 5) {
							t.Fatal("wrong Subjugation step", p)
						}
					}
					if id == 521001 && (p.PriceType == model.PriceTypePaidGem || p.Price != 3000 || p.DrawCount != 10 || p.FixedCount != 1 || (p.FixedRarityMin == 40) != (p.StepNumber == 1 || p.StepNumber == 4)) {
						t.Fatal("wrong Month-End step", p)
					}
					if tower && (p.PriceType != model.PriceTypePaidGem || p.Price != 3000 || p.DrawCount != 10 || p.FixedRarityMin != 40) {
						t.Fatal("invalid step", p)
					}
					slots := map[bool][]itemRate{}
					for _, fixed := range []bool{false, true} {
						if fixed && p.FixedCount == 0 {
							continue
						}
						rates := japaneseRates(p, bp, pool, fixed)
						slots[fixed] = rates
						total, four := 0., 0.
						high, characters, lineup := 0, 0., 0
						for _, v := range rates {
							i := v.item
							if v.percent < 0 || math.IsNaN(v.percent) || fixed && i.RarityType < p.FixedRarityMin {
								t.Fatal("invalid probability", id)
							}
							total += v.percent
							if v.percent == 0 {
								continue
							}
							paired := int32(0)
							if i.PossessionType == int32(model.PossessionTypeCostume) {
								paired = pool.CostumeWeaponMap[i.PossessionId]
							}
							if i.RarityType == 40 {
								four += v.percent
								high++
								if pair, ok := pairs[id]; ok && !((i.PossessionId == pair[0] && paired == pair[1]) || i.PossessionId == pair[2]) {
									t.Fatal("wrong pickup", id, i)
								}
								if id == 521001 {
									costume := i.PossessionType == int32(model.PossessionTypeCostume)
									if costume && !slices.Contains([]int32{31014, 32000, 32004, 32012, 33010, 34002, 34015, 34022, 34023, 35011}, i.PossessionId) {
										t.Fatal("character outside the Month-End selection", i)
									}
									if !costume && p.StepNumber == 4 {
										t.Fatal("step 4 has a weapon without a character", i)
									}
									if costume {
										characters += v.percent
										lineup++
									}
								}
								if fixed && tower {
									element, _ := masterdata.ElementByName([]string{"fire", "water", "wind", "light", "dark"}[p.StepNumber-1])
									if masterdata.ElementOf(i) != element {
										t.Fatal("wrong guarantee", p.StepNumber, i)
									}
								}
							}
							fmt.Fprintf(&csv, "%d,%d,%d,%d,%d,%d,%d,%t,%d,%d,%d,%d,%.12f\n", id, p.PhaseId, p.StepNumber, p.DrawCount, p.Price, p.PriceType, p.LimitExecCount, fixed, i.PossessionType, i.PossessionId, i.RarityType/10, paired, v.percent)
						}
						if math.Abs(total-100) > 1e-6 || four <= 0 || pairs[id][0] != 0 && high != 2 {
							t.Fatal("bad rates", id, total, four, high)
						}
						if id == 521001 {
							// The in-game rate table: 2% of 5%, and 40% of step 1's guaranteed slot.
							want := map[bool]float64{true: 40, false: 2}[fixed]
							if p.StepNumber == 4 {
								want = map[bool]float64{true: 100, false: four}[fixed]
							} else if fixed && p.StepNumber != 1 {
								want = characters
							}
							if lineup != 10 || math.Abs(characters-want) > 1e-3 {
								t.Fatal("wrong Month-End character share", p.StepNumber, fixed, characters, lineup)
							}
						}
						if id == 131 && !fixed && math.Abs(four-10) > 1e-3 { // integer draw weights
							t.Fatal("4-star rate is not doubled", four)
						}
						t.Logf("%d step %d, %dx, fixed=%v, 4-star %.4f%% across %d outcomes", id, p.StepNumber, p.DrawCount, fixed, four, high)
					}
					before := u.user.Gem
					if p.PriceType == model.PriceTypeConsumableItem {
						if p.Price != 1 || p.DrawCount != map[int32]int32{1002: 1, 1003: 10}[p.PriceId] {
							t.Fatal("wrong premium ticket terms", id, p)
						}
						u.user.ConsumableItems[p.PriceId] = 2
					} else if p.PriceType == model.PriceTypePaidGem {
						before.PaidGem -= p.Price
					} else {
						before.FreeGem -= p.Price
					}
					res, err := draw(p)
					if p.PriceType == model.PriceTypeConsumableItem && u.user.ConsumableItems[p.PriceId] != 1 {
						t.Fatal("first draw must use one ticket", id, err)
					}
					if err != nil || len(res.GachaResult) != int(p.DrawCount) || before != u.user.Gem {
						t.Fatal("charge", id, err)
					}
					for idx, x := range res.GachaResult {
						if !slices.ContainsFunc(slots[idx >= int(p.DrawCount-p.FixedCount)], func(v itemRate) bool {
							return v.percent > 0 && x.GachaItem.PossessionId == v.item.PossessionId && x.GachaItem.PossessionType == v.item.PossessionType
						}) {
							t.Fatal("result outside rates", id, x)
						}
					}
					for _, b := range p.Bonuses {
						if !slices.ContainsFunc(res.GachaBonus, func(x *pb.GachaBonus) bool {
							return b.PossessionType == x.PossessionType && b.PossessionId == x.PossessionId && b.Count == x.Count
						}) {
							t.Fatal("missing reward", id)
						}
					}
					if pairs[id][0] != 0 {
						if _, err := draw(p); err != nil {
							t.Fatal("unexpected cap", id, err)
						}
						if p.PriceType == model.PriceTypeConsumableItem && u.user.ConsumableItems[p.PriceId] != 0 {
							t.Fatal("second draw must use the remaining ticket", id)
						}
					}
				}
				if id == 131 {
					for n := 1; n < 5; n++ {
						if _, err := draw(first); err != nil {
							t.Fatal("bonus cap reached early", err)
						}
					}
					if u.user.Gem.PaidGem != 0 || u.user.Gem.FreeGem != 90000 {
						t.Fatal("wrong bonus spend")
					}
				}
				if id == 508001 {
					for _, p := range e.PricePhases {
						if _, err := draw(p); err != nil {
							t.Fatal("second cycle", err)
						}
					}
					if u.user.Gem.FreeGem != 64000 {
						t.Fatal("wrong two-cycle spend")
					}
				}
				if id == 521001 {
					for range 3 {
						for _, p := range e.PricePhases {
							if _, err := draw(p); err != nil {
								t.Fatal("later Month-End cycle", err)
							}
						}
					}
					if u.user.Gem.FreeGem != 42000 {
						t.Fatal("wrong four-cycle spend", u.user.Gem.FreeGem)
					}
				}
				if pairs[id][0] == 0 {
					reject(first)
				}
			}
			if dst := os.Getenv("BUNKER_OPTIONAL_OUTPUT"); dst != "" {
				if err := os.WriteFile(filepath.Join(dst, "rates.csv"), []byte(csv.String()), 0600); err != nil {
					t.Fatal(err)
				}
			}
		})
	}
}
